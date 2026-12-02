"""Verify the native instruction stream and its logical-to-physical boundary maps."""
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator, Statevector

from .circuit_ir import operation_for
from .routing_eval import Primitive


class EquivalenceError(ValueError):
    """The emitted instructions or a claimed mapping invariant failed verification."""


def _check(condition, message):
    if not condition:
        raise EquivalenceError(message)


def physical_circuit(ir, graph, mapped):
    """Materialize the selected hardware circuit, including every direction-fixing H."""
    circuit = QuantumCircuit(graph.n_qubits, global_phase=mapped.global_phase)
    for op in mapped.primitives:
        circuit.append(operation_for(op.name, op.params), op.qubits)
    return circuit


def _cx(graph, a, b):
    if (a, b) in graph.native_edges:
        return [Primitive("cx", (a, b))]
    h = [Primitive("h", (a,)), Primitive("h", (b,))]
    return h + [Primitive("cx", (b, a))] + h


def verify_tier1(ir, graph, mapped):
    """Prove each event implements its logical gate or permutation, in legal DAG order."""
    layout = list(mapped.initial_layout)
    _check(len(layout) == ir.n_qubits and len(set(layout)) == ir.n_qubits
           and all(0 <= p < graph.n_qubits for p in layout), "invalid input layout")
    _check(mapped.global_phase == ir.global_phase, "global phase changed")
    consumed = set()
    cursor = swaps = direction_h = 0
    for ev in mapped.events:
        _check(ev.start == cursor and ev.start < ev.stop <= len(mapped.primitives),
               "event does not partition native stream")
        block = mapped.primitives[ev.start:ev.stop]
        cursor = ev.stop
        if ev.kind == "swap":
            _check(ev.gate_id is None and len(ev.qubits) == 2, "invalid SWAP event")
            a, b = ev.qubits
            _check((a, b) in graph.native_edges or (b, a) in graph.native_edges,
                   "nonlocal SWAP")
            if (a, b) not in graph.native_edges:
                a, b = b, a
            outer = Primitive("cx", (a, b))
            if graph.directed:
                h = [Primitive("h", (b,)), Primitive("h", (a,))]
                expected = [outer] + h + [outer] + h + [outer]
            else:
                expected = [outer, Primitive("cx", (b, a)), outer]
            layout = [b if q == a else a if q == b else q for q in layout]
            swaps += 1
        else:
            gid = ev.gate_id
            _check(ev.kind == "gate" and isinstance(gid, int) and 0 <= gid < len(ir.gates)
                   and gid not in consumed, "unknown or repeated gate")
            _check(consumed.issuperset(ir.predecessors[gid]), f"DAG violation at gate {gid}")
            gate = ir.gates[gid]
            physical = tuple(layout[q] for q in gate.qubits)
            _check(physical == ev.qubits, f"changed logical operands at gate {gid}")
            if len(physical) == 2:
                a, b = physical
                _check(gate.name == "cx" and not gate.params and b in graph.adjacency[a],
                       "nonlocal or unsupported two-qubit gate")
                expected = _cx(graph, a, b)
                direction_h += len(expected) - 1
            else:
                _check(len(physical) == 1, "unsupported arity")
                expected = [Primitive(gate.name, physical, gate.params)]
            consumed.add(gid)
        _check(tuple(expected) == block, "native instruction, parameter or direction changed")
    _check(cursor == len(mapped.primitives) and len(consumed) == len(ir.gates),
           "incomplete native stream or missing logical gates")
    _check(tuple(layout) == mapped.final_layout, "wrong output permutation")
    m = mapped.metrics
    native = mapped.primitives
    orig_cx = sum(g.name == "cx" for g in ir.gates)
    cx = sum(op.name == "cx" for op in native)
    _check((swaps, direction_h) == (m.swaps, m.dir_h_gates), "wrong overhead accounting")
    _check((m.orig_gates, m.orig_cx, m.orig_1q, m.orig_depth) ==
           (len(ir.gates), orig_cx, len(ir.gates) - orig_cx, ir.depth), "wrong input metrics")
    _check(cx == m.mapped_cx == orig_cx + 3 * swaps, "CX conservation failed")
    _check(len(native) == m.mapped_gates == m.cost ==
           len(ir.gates) + (7 if graph.directed else 3) * swaps + direction_h,
           "total gate conservation failed")
    depth = [0] * graph.n_qubits
    for op in native:
        level = 1 + max(depth[q] for q in op.qubits)
        for q in op.qubits:
            depth[q] = level
    _check(m.mapped_depth == max(depth) and m.mapped_1q == len(native) - cx,
           "wrong physical depth or single-qubit count")
    return True


def verification_basis(n, seed=42):
    if not 1 <= n <= 10:
        raise ValueError("Tier 2 covers one through ten logical qubits")
    if n <= 8:
        return tuple(range(1 << n))
    return tuple(sorted(map(int, np.random.default_rng(seed).choice(1 << n, 32, replace=False))))


@lru_cache(maxsize=1024)
def _indices(width, qubits):
    """Rows grouped by spectator bits, little-endian on the operand subset."""
    mask = sum(1 << q for q in qubits)
    starts = np.array([i for i in range(1 << width) if not i & mask])
    offsets = [sum(((s >> j) & 1) << q for j, q in enumerate(qubits))
               for s in range(1 << len(qubits))]
    return starts[:, None] + np.array(offsets)


@lru_cache(maxsize=1024)
def _block_matrix(arity, block):
    local = QuantumCircuit(arity)
    for op in block:
        local.append(operation_for(op.name, op.params), op.qubits)
    return Operator(local).data


def _evolve_native(ir, mapped, basis):
    # A clean idle wire factors out at every certified event boundary. Simulate each
    # entire native block (including H and CX on idle wires) before tracing it out.
    n = ir.n_qubits
    states = np.zeros((1 << n, len(basis)), dtype=complex)
    states[basis, np.arange(len(basis))] = np.exp(1j * mapped.global_phase)
    occupants = {p: q for q, p in enumerate(mapped.initial_layout)}
    for ev in mapped.events:
        wires = ev.qubits
        block = tuple(Primitive(op.name, tuple(wires.index(p) for p in op.qubits), op.params)
                      for op in mapped.primitives[ev.start:ev.stop])
        matrix = _block_matrix(len(wires), block)
        if ev.kind == "swap":
            # Relabel the *output* axes after evolving all physical primitives.
            matrix = matrix[[0, 2, 1, 3]]
        active = tuple(j for j, p in enumerate(wires) if p in occupants)
        slots = tuple(occupants[wires[j]] for j in active)
        clean = [sum(((s >> k) & 1) << j for k, j in enumerate(active))
                 for s in range(1 << len(active))]
        dirty = sorted(set(range(len(matrix))) - set(clean))
        if dirty:
            _check(np.max(np.abs(matrix[np.ix_(dirty, clean)])) < 1e-14,
                   "native block leaks amplitude to an idle wire")
        rows = _indices(n, slots)
        states[rows] = matrix[np.ix_(clean, clean)] @ states[rows]
        if ev.kind == "swap":
            a, b = wires
            qa, qb = occupants.pop(a, None), occupants.pop(b, None)
            if qa is not None:
                occupants[b] = qa
            if qb is not None:
                occupants[a] = qb
    _check(all(occupants.get(p) == q for q, p in enumerate(mapped.final_layout)),
           "inconsistent output basis permutation")
    return states


def _physical_error(mapped, physical_sites, basis, expected):
    """Evolve the physical register directly and include all output leakage in L2."""
    site_index = {p: i for i, p in enumerate(physical_sites)}
    width = len(physical_sites)

    def embed(layout, indices):
        return [sum(((s >> q) & 1) << site_index[p] for q, p in enumerate(layout))
                for s in indices]

    states = np.zeros((1 << width, len(basis)), dtype=complex)
    states[embed(mapped.initial_layout, basis), np.arange(len(basis))] = np.exp(1j * mapped.global_phase)
    for op in mapped.primitives:
        slots = tuple(site_index[p] for p in op.qubits)
        local = Primitive(op.name, tuple(range(len(slots))), op.params)
        rows = _indices(width, slots)
        states[rows] = _block_matrix(len(slots), (local,)) @ states[rows]
    states[embed(mapped.final_layout, range(expected.shape[0]))] -= expected
    return float(np.linalg.norm(states, axis=0).max())


@dataclass(frozen=True)
class NumericalCheck:
    basis_count: int
    max_l2: float
    simulator: str


def verify_tier2(ir, graph, mapped, *, reference_circuit=None, seed=42, tolerance=1e-12):
    """Compare complex statevectors directly, retaining a shared global phase.

    Pass a bound source circuit to include IR conversion in the numerical check.
    Enforce Tier 1 first so compact simulation can rely on clean idle wires.
    """
    verify_tier1(ir, graph, mapped)
    basis = verification_basis(ir.n_qubits, seed)
    logical = ir.to_qiskit() if reference_circuit is None else reference_circuit
    _check(logical.num_qubits == ir.n_qubits and not logical.parameters,
           "reference circuit width or parameter binding differs")
    if ir.n_qubits <= 8:
        expected = Operator(logical).data[:, basis]
    else:
        expected = np.column_stack([
            Statevector.from_int(i, 1 << ir.n_qubits).evolve(logical).data for i in basis
        ])
    sites = sorted(set(mapped.initial_layout).union(*(op.qubits for op in mapped.primitives)))
    if len(sites) <= 12:
        max_l2 = _physical_error(mapped, sites, basis, expected)
        simulator = "physical_register"
    else:
        obtained = _evolve_native(ir, mapped, basis)
        max_l2 = float(np.max(np.linalg.norm(expected - obtained, axis=0)))
        simulator = "clean_wire_factorization"
    _check(max_l2 < tolerance, f"statevector L2 {max_l2:.4g} exceeds tolerance {tolerance:g}")
    return NumericalCheck(len(basis), max_l2, simulator)
