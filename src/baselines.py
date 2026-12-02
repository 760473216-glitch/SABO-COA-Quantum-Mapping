"""Independent mapping baselines using the common native-instruction ledger."""

from __future__ import annotations

from collections import deque
from heapq import heappop, heappush
from itertools import count, islice
from math import isclose, remainder, tau

from .circuit_ir import CircuitIR
from .routing_eval import MappingResult, RouteLedger
from .topologies import CouplingGraph


def _approach(ledger, a, b):
    """Walk the first endpoint until the pair is adjacent."""
    path = ledger.graph.shortest_path(ledger.layout[a], ledger.layout[b])
    return list(zip(path[:-2], path[1:-1]))


def ref_greedy(ir: CircuitIR, graph: CouplingGraph, seed=42) -> MappingResult:
    """Identity layout, original gate order and deterministic shortest-path routing."""
    ledger = RouteLedger(ir, graph, range(ir.n_qubits))
    for gate in ir.gates:
        if len(gate.qubits) == 2:
            for edge in _approach(ledger, *gate.qubits):
                ledger.swap(*edge)
        ledger.gate(gate.gate_id)
    return ledger.finish()


def _astar_prefix(graph, layout, window, budget):
    """Search minimum SWAP count across a short ordered window of two-qubit gates.

    States contain just the physical locations of logical tokens in the window and
    the next unsatisfied gate. Adjacent gates execute at zero cost. The maximum
    current distance deficit of any outstanding pair is admissible: one edge SWAP
    can shorten a particular pair's distance by at most one. We retain the prefix
    up to the first executable gate and plan again at the next stall.
    """
    logical = sorted({q for pair in window for q in pair})
    slot = {q: i for i, q in enumerate(logical)}
    pairs = [(slot[a], slot[b]) for a, b in window]
    start = (tuple(layout[q] for q in logical), 0)
    parent = {start: None}
    best = {start: 0}
    serial = count()
    dist = graph.dist

    def bound(positions, at):
        return max((int(dist[positions[a], positions[b]]) - 1 for a, b in pairs[at:]), default=0)

    queue = [(bound(*start), 0, 0, next(serial), start)]
    expanded = 0
    while queue:
        _, _, distance, _, state = heappop(queue)
        if distance != best[state]:
            continue
        positions, at = state
        if at == len(pairs):
            prefix = []
            while state != start:
                previous, edge = parent[state]
                if previous[1] == 0:
                    prefix.append(edge)
                state = previous
            return prefix[::-1]
        if expanded >= budget:
            break
        expanded += 1
        # Swaps touching no token in this window cannot change its projected state.
        edges = sorted({tuple(sorted((u, v))) for u in positions for v in graph.adjacency[u]})
        for u, v in edges:
            moved = {u: v, v: u}
            after = tuple(moved.get(p, p) for p in positions)
            advance = at
            while advance < len(pairs):
                a, b = pairs[advance]
                if dist[after[a], after[b]] != 1:
                    break
                advance += 1
            child = (after, advance)
            cost = distance + 1
            if cost >= best.get(child, float("inf")):
                continue
            parent[child] = (state, (u, v))
            best[child] = cost
            heappush(queue, (cost + bound(after, advance), -advance, cost, next(serial), child))
    return None


def astar(ir: CircuitIR, graph: CouplingGraph, seed=42, *, node_budget=None,
          lookahead=4) -> MappingResult:
    """Bounded, deterministic rolling-window A*. Fallback is shortest path.

    Each blocked gate gets at most 512 expansions (64 on targets of 20+ qubits).
    The bound controls memory as well: a node generates at most |E| successors.
    A zero budget explicitly selects the deterministic fallback.
    """
    ledger = RouteLedger(ir, graph, range(ir.n_qubits))
    if node_budget is None:
        node_budget = 64 if graph.n_qubits >= 20 else 512
    if node_budget < 0 or lookahead < 1:
        raise ValueError("A* needs a nonnegative expansion budget and positive lookahead")
    pending = deque(g.qubits for g in ir.gates if len(g.qubits) == 2)
    for gate in ir.gates:
        if len(gate.qubits) == 2:
            a, b = gate.qubits
            if graph.dist[ledger.layout[a], ledger.layout[b]] > 1:
                path = _astar_prefix(graph, ledger.layout, list(islice(pending, lookahead)), node_budget)
                for edge in path if path is not None else _approach(ledger, a, b):
                    ledger.swap(*edge)
            pending.popleft()
        ledger.gate(gate.gate_id)
    return ledger.finish()


def sabre(ir: CircuitIR, graph: CouplingGraph, seed=42) -> MappingResult:
    """SabreLayout (5 layout x 5 swap trials, 4 iterations), then SabreSwap.

    The layout pass skips applying its internal routing result. Ancilla allocation,
    embedding and the single explicit decay routing pass operate on the undirected
    movement graph. Direction correction and native SWAP expansion use the same
    ledger as the internal methods. Trials and both pass seeds are explicit.
    """
    from qiskit.transpiler import CouplingMap, PassManager
    from qiskit.transpiler.passes import (
        ApplyLayout, EnlargeWithAncilla, FullAncillaAllocation, SabreLayout, SabreSwap,
    )

    cm = CouplingMap()
    for p in range(graph.n_qubits):
        cm.add_physical_qubit(p)
    for a, b in graph.edges:
        cm.add_edge(a, b)
        cm.add_edge(b, a)
    logical = ir.to_qiskit()
    pm = PassManager([
        SabreLayout(cm, seed=seed, layout_trials=5, swap_trials=5, max_iterations=4,
                    skip_routing=True),
        FullAncillaAllocation(cm), EnlargeWithAncilla(), ApplyLayout(),
        SabreSwap(cm, heuristic="decay", seed=seed, trials=5),
    ])
    physical = pm.run(logical)
    if not isclose(remainder(float(physical.global_phase) - ir.global_phase, tau), 0, abs_tol=1e-14):
        raise ValueError("SABRE changed global phase")
    ledger = RouteLedger(ir, graph, physical.layout.initial_index_layout(filter_ancillas=True))
    # Recover source IDs from the next original operation on each logical wire.
    # This detects dropped, added or modified gates even when Qiskit reorders DAG nodes.
    wires = [deque() for _ in range(ir.n_qubits)]
    for gate in ir.gates:
        for q in gate.qubits:
            wires[q].append(gate.gate_id)
    for inst in physical.data:
        operands = tuple(physical.find_bit(bit).index for bit in inst.qubits)
        if inst.operation.name == "swap":
            ledger.swap(*operands)
            continue
        qubits = tuple(ledger.occupant[p] for p in operands)
        if any(q is None or not wires[q] for q in qubits):
            raise ValueError("SABRE emitted a gate on an unexpected wire")
        gate = ir.gates[wires[qubits[0]][0]]
        if (gate.qubits != qubits or inst.operation.name != gate.name
                or tuple(float(x) for x in inst.operation.params) != gate.params
                or any(wires[q][0] != gate.gate_id for q in qubits)):
            raise ValueError(f"SABRE provenance mismatch at gate {gate.gate_id}")
        for q in qubits:
            wires[q].popleft()
        ledger.gate(gate.gate_id)
    if any(wires) or tuple(ledger.layout) != tuple(physical.layout.final_index_layout()):
        raise ValueError("SABRE output does not match logical wires or final layout")
    return ledger.finish()
