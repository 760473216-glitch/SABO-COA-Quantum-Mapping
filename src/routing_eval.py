"""Deterministic front-layer routing and a shared native-instruction ledger."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from heapq import heappop, heappush
from math import exp, isfinite
from operator import index

from .circuit_ir import CircuitIR
from .topologies import CouplingGraph


@dataclass(frozen=True, slots=True)
class Primitive:
    name: str
    qubits: tuple[int, ...]
    params: tuple[float, ...] = ()


@dataclass(frozen=True, slots=True)
class RouteEvent:
    kind: str
    gate_id: int | None
    qubits: tuple[int, ...]
    start: int
    stop: int


@dataclass(frozen=True, slots=True)
class Metrics:
    orig_gates: int
    orig_1q: int
    orig_cx: int
    orig_depth: int
    swaps: int
    dir_h_gates: int  # Only reversed *original* CX. SWAP-internal H are accounted separately.
    mapped_gates: int
    mapped_cx: int
    mapped_1q: int
    mapped_depth: int
    cost: int
    f_proxy: float


@dataclass(frozen=True, slots=True)
class MappingResult:
    initial_layout: tuple[int, ...]
    final_layout: tuple[int, ...]
    events: tuple[RouteEvent, ...]
    primitives: tuple[Primitive, ...]
    metrics: Metrics
    global_phase: float


def asap_depth(width, operations):
    levels = [0] * width
    for op in operations:
        level = 1 + max(levels[q] for q in op.qubits)
        for q in op.qubits:
            levels[q] = level
    return max(levels, default=0)


class RouteLedger:
    """Keep logical/physical locations and emit the identical basis for all mappers."""

    def __init__(self, ir: CircuitIR, graph: CouplingGraph, placement):
        self.ir = ir
        self.graph = graph
        self.initial = tuple(index(p) for p in placement)
        if (len(self.initial) != ir.n_qubits or len(set(self.initial)) != ir.n_qubits
                or any(p < 0 or p >= graph.n_qubits for p in self.initial)):
            raise ValueError("initial layout must inject all logical qubits into the target")
        self.layout = list(self.initial)
        self.occupant = [None] * graph.n_qubits
        for logical, physical in enumerate(self.layout):
            self.occupant[physical] = logical
        self.events = []
        self.primitives = []
        self.direction_h = 0
        self.swaps = 0

    def _reverse_cx(self, a, b):
        # H on both operands conjugates a native CX(b,a) into logical CX(a,b).
        lhs, rhs = Primitive("h", (a,)), Primitive("h", (b,))
        self.primitives.extend((lhs, rhs, Primitive("cx", (b, a)), lhs, rhs))

    def gate(self, gate_id):
        gate = self.ir.gates[gate_id]
        physical = tuple(self.layout[q] for q in gate.qubits)
        start = len(self.primitives)
        if len(physical) == 2:
            a, b = physical
            if gate.name != "cx" or b not in self.graph.adjacency[a]:
                raise ValueError(f"gate {gate_id} requires an adjacent CX")
            if self.graph.directed and physical not in self.graph.native_edges:
                self._reverse_cx(a, b)
                self.direction_h += 4
            else:
                self.primitives.append(Primitive("cx", physical))
        elif len(physical) == 1:
            self.primitives.append(Primitive(gate.name, physical, gate.params))
        else:
            raise ValueError(f"unsupported arity at gate {gate_id}")
        self.events.append(RouteEvent("gate", gate_id, physical, start, len(self.primitives)))

    def swap(self, u, v):
        if v not in self.graph.adjacency[u]:
            raise ValueError(f"invalid SWAP edge {(u,v)}")
        u, v = sorted((u, v))
        a, b = (v, u) if self.graph.directed and (u, v) not in self.graph.native_edges else (u, v)
        start = len(self.primitives)
        outer = Primitive("cx", (a, b))
        self.primitives.append(outer)
        if self.graph.directed:
            self._reverse_cx(b, a)
        else:
            self.primitives.append(Primitive("cx", (b, a)))
        self.primitives.append(outer)
        self.events.append(RouteEvent("swap", None, (u, v), start, len(self.primitives)))
        left, right = self.occupant[u], self.occupant[v]
        self.occupant[u], self.occupant[v] = right, left
        if left is not None:
            self.layout[left] = v
        if right is not None:
            self.layout[right] = u
        self.swaps += 1

    def finish(self):
        orig_cx = sum(g.name == "cx" for g in self.ir.gates)
        mapped_cx = sum(g.name == "cx" for g in self.primitives)
        gates, mapped = len(self.ir.gates), len(self.primitives)
        mapped_1q = mapped - mapped_cx
        depth = asap_depth(self.graph.n_qubits, self.primitives)
        cost = gates + (7 if self.graph.directed else 3) * self.swaps + self.direction_h
        if mapped != cost or mapped_cx != orig_cx + 3 * self.swaps:
            raise ValueError("native instruction ledger violates gate conservation")
        metrics = Metrics(
            gates, gates - orig_cx, orig_cx, asap_depth(self.ir.n_qubits, self.ir.gates),
            self.swaps, self.direction_h, mapped, mapped_cx, mapped_1q, depth, cost,
            0.999**mapped_1q * 0.99**mapped_cx * exp(-0.008 * depth),
        )
        return MappingResult(self.initial, tuple(self.layout), tuple(self.events),
                             tuple(self.primitives), metrics, self.ir.global_phase)


LOOKAHEAD_DECAY = (0.8, 0.6, 0.6, 0.6)
SWAP_RECENCY = (1.0, 0.5, 0.25, 0.125)


def _lookahead(ir, front, remaining):
    """Simulate four Kahn waves after the front, touching only local DAG nodes."""
    layer = front
    released = {}
    pairs = []
    for decay in LOOKAHEAD_DECAY:
        following = []
        for gate_id in layer:
            for child in ir.successors[gate_id]:
                released[child] = released.get(child, 0) + 1
                if released[child] == remaining[child]:
                    following.append(child)
                    operands = ir.gates[child].qubits
                    if len(operands) == 2:
                        pairs.append((*operands, decay))
        if not following:
            break
        layer = following
    return pairs


def _choose_edge(graph, layout, blocked, lookahead, tabu, recent_steps):
    front = [(layout[a], layout[b]) for a, b in blocked]
    future = [(layout[a], layout[b], weight) for a, b, weight in lookahead]
    active = {p for pair in front for p in pair}
    edges = {tuple(sorted((a, b))) for a in active for b in graph.adjacency[a]}
    available = edges.difference(tabu) or edges
    dist = graph.dist
    recency = {}
    for weight, swapped in zip(SWAP_RECENCY, reversed(recent_steps)):
        if swapped is not None:
            for site in swapped:
                recency.setdefault(site, weight)

    def score(edge):
        u, v = edge
        moved = {u: v, v: u}
        d_front = unresolved = reversed_cx = 0
        for a, b in front:
            next_a, next_b = moved.get(a, a), moved.get(b, b)
            excess = int(dist[next_a, next_b]) - 1
            d_front += excess
            unresolved += excess > 0
            if graph.directed and excess == 0 and (next_a, next_b) not in graph.native_edges:
                reversed_cx += 1
        d_look = sum(w * (int(dist[moved.get(a, a), moved.get(b, b)]) - 1)
                     for a, b, w in future)
        executable = len(front) - unresolved
        fitness = 1.5*d_front + 0.6*d_look + 3.5 + 4.0*unresolved - 6.0*executable
        # Add small resource biases to Eq. (13). Endpoint reuse contributes at
        # most 0.04. The fraction of newly executable CXs requiring reversal
        # contributes at most 0.08 and vanishes on undirected hardware.
        busy = max(recency.get(u, 0), recency.get(v, 0))
        reverse_fraction = reversed_cx / max(1, executable)
        return fitness + 0.04 * busy + 0.08 * reverse_fraction, edge

    return min(available, key=score)


def route(ir: CircuitIR, graph: CouplingGraph, placement, priorities=None) -> MappingResult:
    """Greedily drain ready 1Q gates; schedule ready 2Q gates by ascending key.

    Keys follow increasing two-qubit gate ID. For compatibility a full vector
    is accepted and its single-qubit entries are ignored. SWAP choices use
    Eq. (13) with bounded endpoint-recency and native-orientation biases.
    """
    ledger = RouteLedger(ir, graph, placement)
    count = len(ir.gates)
    two_ids = [g.gate_id for g in ir.gates if len(g.qubits) == 2]
    if priorities is None:
        priorities = two_ids
    elif len(priorities) == count:
        priorities = [priorities[i] for i in two_ids]
    if len(priorities) != len(two_ids) or not all(isfinite(p) for p in priorities):
        raise ValueError("expected one finite scheduling key per two-qubit gate")
    keys = dict(zip(two_ids, priorities))
    remaining = [len(parents) for parents in ir.predecessors]
    singles = []
    front = set()

    def release(gid):
        if gid in keys:
            front.add(gid)
        else:
            heappush(singles, gid)

    def execute(gid):
        ledger.gate(gid)
        for child in ir.successors[gid]:
            remaining[child] -= 1
            if not remaining[child]:
                release(child)

    for gid, degree in enumerate(remaining):
        if not degree:
            release(gid)
    tabu = deque(maxlen=3)
    # The hardware recency clock advances on every logical CX and inserted SWAP.
    recent_steps = deque(maxlen=len(SWAP_RECENCY))
    stalled = 0
    completed = 0
    while singles or front:
        while singles:
            execute(heappop(singles))
            completed += 1
        if not front:
            break
        ordered = sorted(front, key=lambda i: (keys[i], i))
        for gate_id in ordered:
            a, b = ir.gates[gate_id].qubits
            if graph.dist[ledger.layout[a], ledger.layout[b]] == 1:
                front.remove(gate_id)
                execute(gate_id)
                completed += 1
                stalled = 0
                recent_steps.append(None)
                break  # Drain newly ready 1Q gates before the next CX decision.
        else:
            blocked = [ir.gates[i].qubits for i in ordered]
            if stalled >= 2:
                # Stay in fallback until a gate fires. Each step strictly shortens
                # this highest-priority pair's distance, irrespective of the biases.
                a, b = blocked[0]
                edge = tuple(sorted(graph.shortest_path(ledger.layout[a], ledger.layout[b])[:2]))
            else:
                edge = _choose_edge(graph, ledger.layout, blocked, _lookahead(ir, ordered, remaining),
                                    tabu, recent_steps)
            ledger.swap(*edge)
            tabu.append(edge)
            recent_steps.append(edge)
            stalled += 1
    if completed != count:
        raise ValueError("circuit dependencies do not form a traversable DAG")
    return ledger.finish()
