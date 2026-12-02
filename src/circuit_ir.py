"""Immutable circuit IR. Normalization and deterministic binding happen once per input."""

from __future__ import annotations

import copy
import math
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

import numpy as np
from qiskit import QuantumCircuit, qasm2
from qiskit.circuit import Gate as QiskitGate
from qiskit.circuit import library as lib


_ONE_QUBIT = {
    "id": lib.IGate, "x": lib.XGate, "y": lib.YGate, "z": lib.ZGate, "h": lib.HGate,
    "s": lib.SGate, "sdg": lib.SdgGate, "t": lib.TGate, "tdg": lib.TdgGate,
    "sx": lib.SXGate, "sxdg": lib.SXdgGate, "rx": lib.RXGate, "ry": lib.RYGate,
    "rz": lib.RZGate, "p": lib.PhaseGate, "r": lib.RGate, "u": lib.UGate,
    "u1": lib.U1Gate, "u2": lib.U2Gate, "u3": lib.U3Gate,
}
_PRIMITIVES = {**_ONE_QUBIT, "cx": lib.CXGate}


def operation_for(name: str, params: tuple[float, ...] = ()) -> QiskitGate:
    """Build a Qiskit primitive from its frozen IR description, outside routing."""
    return _PRIMITIVES[name](*params)


def bind_parameters(circuit: QuantumCircuit, param_seed: int = 42) -> QuantumCircuit:
    bound = copy.deepcopy(circuit)
    if bound.parameters:
        # Qiskit's ParameterView orders parameters deterministically, including vectors.
        parameters = tuple(bound.parameters)
        rng = np.random.default_rng(param_seed)
        angles = rng.uniform(np.nextafter(0.0, 1.0), 2 * np.pi, size=len(parameters))
        bound.assign_parameters(dict(zip(parameters, angles)), inplace=True)
    return bound


@dataclass(frozen=True, slots=True)
class Gate:
    gate_id: int
    name: str
    qubits: tuple[int, ...]
    params: tuple[float, ...] = ()


@dataclass(frozen=True, slots=True)
class SourceGate:
    """Bound source instruction and its half-open interval in the normalized IR."""

    gate_id: int
    name: str
    qubits: tuple[int, ...]
    params: tuple
    start: int
    stop: int
    phase: float


def _source_params(operation):
    # V1 has real-valued angles. Preserve generic Qiskit matrix parameters as
    # immutable values too, so user-supplied unitary gates can still decompose.
    frozen = []
    for value in operation.params:
        if isinstance(value, np.ndarray):
            frozen.append((value.dtype.str, value.shape, value.tobytes()))
        elif isinstance(value, complex):
            frozen.append(complex(value))
        else:
            frozen.append(float(value))
    return tuple(frozen)


def _dependencies(width, operands):
    last = [-1] * width
    predecessors, levels = [], []
    successors = [[] for _ in operands]
    for gate_id, qubits in enumerate(operands):
        parents = tuple(sorted({last[q] for q in qubits if last[q] >= 0}))
        predecessors.append(parents)
        levels.append(1 + max((levels[p] for p in parents), default=0))
        for p in parents:
            successors[p].append(gate_id)
        for q in qubits:
            last[q] = gate_id
    return tuple(predecessors), tuple(tuple(s) for s in successors), tuple(levels)


def _source_features(width, operands):
    counts = [[0, 0, 0] for _ in range(width)]
    pairs = [[0] * width for _ in range(width)]
    _, _, levels = _dependencies(width, operands)
    first = [math.inf] * width
    for qubits, level in zip(operands, levels):
        for qubit in qubits:
            counts[qubit][min(len(qubits), 3) - 1] += 1
        if len(qubits) == 2:
            a, b = qubits
            pairs[a][b] += 1
            pairs[b][a] += 1
            first[a], first[b] = min(first[a], level), min(first[b], level)
    # Sort integer tenths so ties at the same mathematical importance are exact.
    scores = [one + 3 * two + 6 * multi for one, two, multi in counts]
    neighbors = tuple(tuple(j for j, count in enumerate(row) if count) for row in pairs)
    order = sorted(range(width), key=lambda q: (-scores[q], -len(neighbors[q]), first[q], q))
    return (tuple(tuple(c) for c in counts), tuple(s / 10 for s in scores), tuple(order),
            neighbors, tuple(tuple(row) for row in pairs), tuple(first))


def _literal_leaf(operation):
    """Unwrap single-instruction definitions without changing operand order."""
    phases = []
    while operation.base_class not in (lib.UGate, lib.CXGate):
        definition = operation.definition
        if definition is None or len(definition.data) != 1:
            return None
        child = definition.data[0]
        if child.qubits != tuple(definition.qubits) or child.clbits:
            return None
        phases.append(float(definition.global_phase))
        operation = child.operation
    identity = (operation.base_class, getattr(operation, "ctrl_state", None),
                tuple(float(p) for p in operation.params))
    return identity, math.fsum(phases)


def _primitive_phase(operation, canonical) -> float | None:
    """Prove a literal named gate matches a primitive up to a known phase."""
    if operation.base_class is canonical.base_class:
        # Qiskit Gate.__eq__ may accept near-equal angles. Check exact frozen
        # values and the control state, including open-control variants.
        same_params = tuple(operation.params) == tuple(canonical.params)
        same_control = getattr(operation, "ctrl_state", None) == getattr(canonical, "ctrl_state", None)
        return 0.0 if same_params and same_control else None
    actual = _literal_leaf(operation)
    standard = _literal_leaf(canonical)
    if actual is not None and standard is not None and actual[0] == standard[0]:
        return math.remainder(actual[1] - standard[1], math.tau)
    return None


def _basis_image(operation, wires, start):
    """Derive a source gate's native block using algebraic identities only."""
    gates = []
    phases = []

    def emit(name, wires, parameters=()):
        gates.append(Gate(start + len(gates), name, wires, parameters))

    def expand(operation, wires):
        if not isinstance(operation, QiskitGate):
            raise ValueError(f"Expected unitary gate input, got {operation.name!r}")
        name = operation.name
        basis = _PRIMITIVES.get(name)
        if name == "cz":
            basis = lib.CZGate
        if basis is not None:
            values = tuple(float(value) for value in operation.params)
            if not all(math.isfinite(value) for value in values):
                raise ValueError(f"Non-finite gate parameter in {name}")
            phase = _primitive_phase(operation, basis(*values))
            if phase is not None:
                phases.append(phase)
                if name == "cz":
                    emit("h", wires[1:])
                    emit("cx", wires)
                    emit("h", wires[1:])
                else:
                    emit(name, wires, values)
                return
        definition = operation.definition
        if definition is None:
            raise ValueError(f"Gate {name!r} has no decomposition into the routing basis")
        phases.append(float(definition.global_phase))
        for item in definition.data:
            mapped = tuple(wires[definition.find_bit(q).index] for q in item.qubits)
            expand(item.operation, mapped)

    expand(operation, wires)
    return tuple(gates), math.fsum(phases)


@dataclass(frozen=True, slots=True)
class CircuitIR:
    """Gate counts/depth use the shared 1Q+CX basis. Importance uses source gate arities."""

    schema_version: ClassVar[int] = 1
    n_qubits: int
    gates: tuple[Gate, ...]
    predecessors: tuple[tuple[int, ...], ...]
    successors: tuple[tuple[int, ...], ...]
    levels: tuple[int, ...]
    global_phase: float
    source_counts: tuple[tuple[int, int, int], ...]
    importance: tuple[float, ...]
    importance_order: tuple[int, ...]
    partners: tuple[tuple[int, ...], ...]
    partner_counts: tuple[tuple[int, ...], ...]
    first_two_qubit_layer: tuple[float, ...]
    source_gates: tuple[SourceGate, ...]
    source_global_phase: float

    @property
    def source_histogram(self) -> dict[str, int]:
        return dict(Counter(g.name for g in self.source_gates))

    @property
    def key_qubits(self) -> tuple[int, ...]:
        return self.importance_order[:max(2, math.ceil(0.3 * self.n_qubits))]

    @property
    def depth(self) -> int:
        return max(self.levels, default=0)

    @classmethod
    def from_qiskit(cls, circuit: QuantumCircuit, param_seed: int = 42) -> CircuitIR:
        bound = bind_parameters(circuit, param_seed)
        gates, sources = [], []
        for source_id, item in enumerate(bound.data):
            wires = tuple(bound.find_bit(q).index for q in item.qubits)
            start = len(gates)
            block, phase = _basis_image(item.operation, wires, start)
            gates.extend(block)
            sources.append(SourceGate(source_id, item.operation.name, wires, _source_params(item.operation),
                                      start, len(gates), phase))
        raw_phase = float(bound.global_phase)
        phase = math.fsum([raw_phase, *(s.phase for s in sources)]) % math.tau
        pred, succ, levels = _dependencies(bound.num_qubits, [g.qubits for g in gates])
        features = _source_features(bound.num_qubits, [s.qubits for s in sources])
        ir = cls(bound.num_qubits, tuple(gates), pred, succ, levels, phase, *features,
                 tuple(sources), raw_phase)
        ir.verify_source(bound)
        return ir

    def verify_source(self, bound: QuantumCircuit) -> bool:
        """Replay every basis identity against the bound source and check its partition."""
        if (bound.parameters or bound.num_qubits != self.n_qubits
                or len(bound.data) != len(self.source_gates)
                or float(bound.global_phase) != self.source_global_phase):
            raise ValueError("Bound circuit differs from IR source")
        cursor = 0
        counts = [[0, 0, 0] for _ in range(self.n_qubits)]
        for source_id, (item, record) in enumerate(zip(bound.data, self.source_gates)):
            wires = tuple(bound.find_bit(q).index for q in item.qubits)
            actual = source_id, item.operation.name, wires, _source_params(item.operation)
            if actual != (record.gate_id, record.name, record.qubits, record.params):
                raise ValueError(f"Source instruction changed at gate {source_id}")
            for wire in wires:
                counts[wire][min(len(wires), 3) - 1] += 1
            expected, phase = _basis_image(item.operation, wires, cursor)
            end = cursor + len(expected)
            if ((record.start, record.stop, record.phase) != (cursor, end, phase)
                    or self.gates[cursor:end] != expected):
                raise ValueError(f"Invalid basis block or phase for source gate {source_id}")
            cursor = end
        overall = math.fsum([self.source_global_phase, *(s.phase for s in self.source_gates)])
        if cursor != len(self.gates) or overall % math.tau != self.global_phase:
            raise ValueError("Incomplete source partition or changed total phase")
        if tuple(tuple(row) for row in counts) != self.source_counts:
            raise ValueError("Incorrect source arity counts")
        return True

    @classmethod
    def from_qasm(cls, path: str | Path, param_seed: int = 42) -> CircuitIR:
        return cls.from_qiskit(qasm2.load(str(path)), param_seed)

    def to_qiskit(self) -> QuantumCircuit:
        circuit = QuantumCircuit(self.n_qubits, global_phase=self.global_phase)
        for gate in self.gates:
            circuit.append(operation_for(gate.name, gate.params), gate.qubits)
        return circuit

    to_circuit = to_qiskit


def to_ir(circuit: QuantumCircuit, param_seed: int = 42) -> CircuitIR:
    return CircuitIR.from_qiskit(circuit, param_seed)
