"""Two-layer SABO–COA placement and DAG scheduling search (specification §3).

Vectors contain one random key per physical site followed by one priority per
two-qubit IR gate. The router owns gate execution and orientation handling. No gate
objects or angles participate in the search space.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import log1p
from numbers import Integral
from typing import NamedTuple

import numpy as np

from .circuit_ir import CircuitIR
from .routing_eval import MappingResult, Metrics, route
from .topologies import CouplingGraph


class Objectives(NamedTuple):
    cost: int
    depth: int
    proxy: float
    cx: int = 0


@dataclass(frozen=True)
class Generation:
    generation: int
    phase: str
    best_loss: float
    stagnation: int
    next_phase: str
    restart_slots: tuple[int, ...]
    restarted_evaluations: int
    evaluations: int
    polish_evaluations: int


@dataclass(frozen=True)
class SearchResult:
    route: MappingResult
    placement: tuple[int, ...]
    priorities: tuple[float, ...]
    evaluations: int
    history: tuple[Generation, ...]
    archive: tuple[Objectives, ...]
    weights: tuple[float, float, float]
    selection_score: float
    seeded_count: int
    ahp_consistency_ratio: float | None
    archive_metrics: tuple[Metrics, ...]
    archive_scores: tuple[float, ...]


def ahp_weights() -> tuple[tuple[float, float, float], float]:
    """Principal-eigenvector weights in C, D, F order and consistency ratio.

    RI(3) = 0.5247 is the 500,000-matrix estimate in Alonso & Lamata
    (2006), Table 2, https://doi.org/10.1142/S0218488506004114.
    """
    matrix = np.array([[1, 2, 3], [1 / 2, 1, 2], [1 / 3, 1 / 2, 1]])
    values, vectors = np.linalg.eig(matrix)
    index = int(np.argmax(values.real))
    weights = vectors[:, index].real
    weights = weights / weights.sum()
    ratio = (float(values[index].real) - 3) / (2 * 0.5247)
    if ratio >= 0.1:
        raise ValueError("inconsistent AHP comparison matrix")
    return tuple(map(float, weights)), ratio


def decode_candidate(vector, ir: CircuitIR, graph: CouplingGraph, use_schedule=True):
    """Clip coordinates and decode with an index-stable ordering for tied keys."""
    if ir.n_qubits > graph.n_qubits:
        raise ValueError("logical circuit exceeds coupling graph size")
    return _decode(vector, ir.n_qubits, graph.n_qubits,
                   sum(len(g.qubits) == 2 for g in ir.gates), use_schedule)


def _decode(vector, logical, sites, gates, use_schedule):
    coordinates = np.asarray(vector, dtype=float)
    if coordinates.shape != (sites + gates,) or not np.isfinite(coordinates).all():
        raise ValueError("expected finite placement and schedule coordinates")
    clipped = np.clip(coordinates, 0.0, 1.0)
    ordering = np.argsort(clipped[:sites], kind="stable")[:logical]
    schedule = clipped[sites:] if use_schedule else np.arange(gates) / max(1, gates)
    return tuple(map(int, ordering)), tuple(map(float, schedule))


def repair_placement(placement, ir: CircuitIR, graph: CouplingGraph) -> tuple[int, ...]:
    """Resolve invalid sites in static logical importance order (§3.1)."""
    if len(placement) != ir.n_qubits or graph.n_qubits < ir.n_qubits:
        raise ValueError("cannot fit the proposed placement")
    repaired = [-1] * ir.n_qubits
    free = set(range(graph.n_qubits))
    for logical in ir.importance_order:
        site = placement[logical]
        if not isinstance(site, Integral) or isinstance(site, bool) or site not in free:
            placed_partners = [repaired[p] for p in ir.partners[logical] if repaired[p] >= 0]
            # The denominator for mean distance is constant across alternatives.
            site = min(free, key=lambda p: (sum(int(graph.dist[p, j]) for j in placed_partners), p))
        repaired[logical] = int(site)
        free.remove(site)
    return tuple(repaired)


def _write_placement(keys, ordering):
    """Encode a full permutation, including idle sites, even after key clipping."""
    values = np.sort(keys)
    if np.any(values[1:] == values[:-1]):
        values = (np.arange(len(keys)) + 0.5) / len(keys)
    keys[ordering] = values


def _cx_counts(ir):
    """Count oriented, frozen logical interactions once per search."""
    counts = np.zeros((ir.n_qubits, ir.n_qubits), dtype=int)
    for gate in ir.gates:
        if gate.name == "cx":
            counts[gate.qubits] += 1
    return counts


def _direction_shortfall(graph, logical, site, pending, free_neighbors, counts):
    """Count incident native directions lacking capacity for unplaced partners."""
    if not graph.directed:
        return 0
    need_out = sum(counts[logical, q] > 0 for q in pending)
    need_in = sum(counts[q, logical] > 0 for q in pending)
    have_out = sum((site, p) in graph.native_edges for p in free_neighbors)
    have_in = sum((p, site) in graph.native_edges for p in free_neighbors)
    return max(0, need_out - have_out) + max(0, need_in - have_in)


def _seed_centers(ir, graph, cx_counts):
    first = ir.importance_order[0]
    pending = set(range(ir.n_qubits)) - {first}
    return sorted(range(graph.n_qubits), key=lambda p: (
        -len(graph.adjacency[p]),
        _direction_shortfall(graph, first, p, pending, graph.adjacency[p], cx_counts), p))


def _seed_layout(ir, graph, rng, *, center=None, cx_counts=None):
    """Grow an injective interaction-weighted layout on a connected physical frontier."""
    if not ir.n_qubits:
        return ()
    counts = _cx_counts(ir) if cx_counts is None else cx_counts
    first = ir.importance_order[0]
    if center is None:
        center = _seed_centers(ir, graph, counts)[0]
    placed = {first: center}
    occupied = {center}
    frontier = set(graph.adjacency[center])
    remaining = list(ir.importance_order[1:])
    ties = rng.random(graph.n_qubits)
    while remaining:
        # Stable logical importance breaks ties, including disconnected interactions.
        q = max(remaining, key=lambda k: sum(ir.partner_counts[k][j] for j in placed))
        remaining.remove(q)

        def rank(site):
            distances = [int(graph.dist[site, p]) for p in placed.values()]
            interaction_distance = sum(ir.partner_counts[q][j] * d for j, d in zip(placed, distances))
            reversals = 0
            if graph.directed:
                for (j, p), d in zip(placed.items(), distances):
                    if d == 1:
                        reversals += counts[q, j] * ((site, p) not in graph.native_edges)
                        reversals += counts[j, q] * ((p, site) not in graph.native_edges)
            free_neighbors = set(graph.adjacency[site]) - occupied
            shortfall = _direction_shortfall(graph, q, site, remaining, free_neighbors, counts)
            return (interaction_distance, reversals, shortfall, sum(distances),
                    -len(free_neighbors), ties[site])

        site = min(frontier, key=rank)
        placed[q] = site
        occupied.add(site)
        frontier.update(graph.adjacency[site])
        frontier.difference_update(occupied)
    return tuple(placed[q] for q in range(ir.n_qubits))


def _structured_layouts(ir, graph, count, rng, cx_counts):
    """Slot zero anchors the identity. Subsequent seeds cycle through distinct centers."""
    if not count:
        return ()
    identity = tuple(range(ir.n_qubits))
    if not ir.n_qubits:
        return (identity,) * count
    centers = _seed_centers(ir, graph, cx_counts)
    return (identity, *(_seed_layout(ir, graph, rng, center=centers[i % len(centers)],
                                    cx_counts=cx_counts) for i in range(count - 1)))


def _swap_sites(vector, sites, left, right):
    keys = vector[:sites]
    order = np.argsort(keys, kind="stable")
    order[order == left] = -1
    order[order == right] = left
    order[order == -1] = right
    _write_placement(keys, order)


def _component_count(support, graph):
    remaining = set(support)
    components = 0
    while remaining:
        stack = [remaining.pop()]
        components += 1
        while stack:
            neighbors = remaining.intersection(graph.adjacency[stack.pop()])
            remaining.difference_update(neighbors)
            stack.extend(neighbors)
    return components


def _ranked_swaps(vector, ir, graph, cx_counts, *, use_key=True):
    """Propose 2-opt moves without calling the router or consuming a fitness evaluation.

    For each key, try neighbors of its most frequent partner(s) and highest-degree
    idle neighbors of its current site. The occupied footprint may shrink, but may
    not fragment or expand in diameter. At fixed connectivity the cheap ranking
    favors shorter weighted interactions, fewer reverse CX and tighter footprints.
    """
    layout = np.argsort(vector[:graph.n_qubits], kind="stable")[:ir.n_qubits]
    if not len(layout):
        return ()
    owner = {int(p): q for q, p in enumerate(layout)}
    support = set(owner)
    preferred = set()
    local = set()
    for q in (ir.key_qubits if use_key else range(ir.n_qubits)):
        site = int(layout[q])
        targets = set()
        if use_key:
            partners = ir.partners[q]
            if partners:
                top = max(ir.partner_counts[q][j] for j in partners)
                for j in partners:
                    if ir.partner_counts[q][j] == top:
                        targets.update(graph.adjacency[layout[j]])
            idle = set(graph.adjacency[site]) - support
            if idle:
                degree = max(len(graph.adjacency[p]) for p in idle)
                targets.update(p for p in idle if len(graph.adjacency[p]) == degree)
        targets.discard(site)
        preferred.update(tuple(sorted((site, dest))) for dest in targets)
        local.update(tuple(sorted((site, dest))) for dest in graph.adjacency[site])

    components = _component_count(support, graph)
    diameter = int(graph.dist[np.ix_(layout, layout)].max())
    weights = np.asarray(ir.partner_counts)
    qa, qb = np.nonzero(np.triu(weights, 1))
    arcs_a, arcs_b = np.nonzero(cx_counts)
    reversed_edge = np.zeros((graph.n_qubits, graph.n_qubits), dtype=bool)
    if graph.directed:
        for u, v in graph.native_edges:
            if (v, u) not in graph.native_edges:
                reversed_edge[v, u] = True
    ranked = []
    for u, v in preferred | local:
        after = layout.copy()
        if u in owner:
            after[owner[u]] = v
        if v in owner:
            after[owner[v]] = u
        new_components = components
        if u not in owner or v not in owner:
            new_components = _component_count(after, graph)
        distances = graph.dist[np.ix_(after, after)]
        if new_components > components or distances.max() > diameter:
            continue
        span = weights[qa, qb] @ distances[qa, qb]
        reversals = cx_counts[arcs_a, arcs_b] @ reversed_edge[after[arcs_a], after[arcs_b]]
        ranked.append(((u, v) not in preferred, new_components, span, reversals,
                       distances.sum(), u, v))
    return tuple((r[-2], r[-1]) for r in sorted(ranked))


def _sabo_proposals(population, losses, sites, placement_rng, schedule_rng):
    """Eq. (4) on separate blocks and RNG streams, with a shared parent ranking."""
    signs = np.sign(losses[:, None] - losses[None, :])
    proposals = population.copy()
    for block, rng, step in ((slice(None, sites), placement_rng, 1.0),
                             (slice(sites, None), schedule_rng, 0.5)):
        x = population[:, block]
        v = rng.integers(1, 3, size=x.shape)
        difference = signs.sum(axis=1)[:, None] * x - v * (signs @ x)
        proposals[:, block] = x + step * rng.random(x.shape) * difference / len(x)
    return np.clip(proposals, 0, 1)


def _coa_proposal(vector, elite, ir, graph, generation, iterations, use_key,
                  use_schedule, cx_counts, placement_rng, schedule_rng):
    coefficient = 2.0 * (1.0 - generation / (2 * iterations))
    sites = graph.n_qubits
    proposal = vector.copy()
    moves = ()
    if placement_rng.random() < 0.7:
        moves = _ranked_swaps(vector, ir, graph, cx_counts, use_key=use_key)
    if moves:
        edge = moves[placement_rng.integers(min(3, len(moves)))]
        _swap_sites(proposal, sites, *edge)
    else:
        proposal[:sites] += coefficient * placement_rng.random(sites) * (elite[:sites] - vector[:sites])
    schedule = proposal[sites:]
    if use_schedule and len(schedule):
        sched_step = 0.5 * coefficient
        schedule += sched_step * schedule_rng.random(len(schedule)) * (elite[sites:] - vector[sites:])
        chosen = schedule_rng.choice(len(schedule), size=min(2, len(schedule)), replace=False)
        schedule[chosen] += 0.05 * sched_step * schedule_rng.uniform(-1, 1, size=len(chosen))
    return np.clip(proposal, 0, 1)


def _restart_proposal(vector, ir, graph, use_key, rng):
    proposal = vector.copy()
    if graph.n_qubits < 2 or not ir.n_qubits:
        return proposal
    order = np.argsort(vector[:graph.n_qubits], kind="stable")
    logical_pool = ir.key_qubits if use_key else tuple(range(ir.n_qubits))
    if len(logical_pool) >= 2:
        i, j = rng.choice(logical_pool, size=2, replace=False)
    else:
        i, j = 0, int(rng.integers(1, graph.n_qubits))
    _swap_sites(proposal, graph.n_qubits, order[i], order[j])
    return proposal


def _dominates(left: Objectives, right: Objectives):
    return (left.cost <= right.cost and left.depth <= right.depth and
            left.proxy >= right.proxy and left.cx <= right.cx and left != right)


# The existing resource proxy assumes e_CX=.01 and e_1Q=.001. Taking negative
# logs gives a fixed, dimensionless CX/1Q exchange rate, independent of results.
CX_WEIGHT = log1p(-0.01) / log1p(-0.001)


def _scalar_loss(metrics, weights):
    """Same cost, scale and weights throughout search and final archive selection."""
    extra = CX_WEIGHT - 1.0
    native_cost = metrics.cost + extra * metrics.mapped_cx
    original_cost = metrics.orig_gates + extra * metrics.orig_cx
    return (weights[0] * native_cost / max(1.0, original_cost)
            + weights[1] * metrics.mapped_depth / max(1, metrics.orig_depth)
            + weights[2] * (1.0 - metrics.f_proxy))


@dataclass
class _Evaluation:
    mapped: MappingResult
    placement: tuple
    schedule: tuple
    objectives: Objectives
    loss: float

    def rank(self):
        p = self.objectives
        return (self.loss, p.cx, p.cost, p.depth, -p.proxy)


def optimize(
    ir: CircuitIR,
    graph: CouplingGraph,
    seed: int = 42,
    *,
    population_size: int = 20,
    iterations: int = 40,
    switch_after: int = 8,
    restart_after: int = 5,
    use_schedule: bool = True,
    use_key_qubit: bool = True,
    use_coa: bool = True,
    use_ahp: bool = False,
) -> SearchResult:
    """Use exactly N*(T+1) router calls, charging restarts and elite polish in-band.

    The identity anchor is an ordinary feasible incumbent. Search and final
    selection both minimize the same CX-sensitive, circuit-normalized loss.
    """
    if population_size < 2 or iterations < 0 or min(switch_after, restart_after) < 1:
        raise ValueError("invalid population, iteration or stagnation limit")
    if graph.n_qubits < ir.n_qubits:
        raise ValueError("logical circuit exceeds coupling graph size")
    placement_rng, schedule_rng = map(np.random.default_rng, np.random.SeedSequence(seed).spawn(2))
    weights, ratio = ahp_weights() if use_ahp else ((0.6, 0.4, 0.0), None)
    sites = graph.n_qubits
    cx_counts = _cx_counts(ir)
    gates = sum(len(g.qubits) == 2 for g in ir.gates)
    fixed = np.arange(gates) / max(1, gates)
    population = np.column_stack((placement_rng.random((population_size, sites)),
                                  schedule_rng.random((population_size, gates))))
    if not use_schedule:
        population[:, sites:] = fixed
    seeded_count = max(1, int(0.4 * population_size + 0.5)) if use_key_qubit else 0
    for i, layout in enumerate(_structured_layouts(ir, graph, seeded_count, placement_rng, cx_counts)):
        idle = sorted(set(range(sites)) - set(layout))
        _write_placement(population[i, :sites], [*layout, *idle])
    if seeded_count:
        population[0, sites:] = fixed

    archive = {}
    evaluations = 0

    def evaluate(vector):
        nonlocal evaluations
        layout, schedule = _decode(vector, ir.n_qubits, sites, gates, use_schedule)
        mapped = route(ir, graph, layout, schedule)
        evaluations += 1
        m = mapped.metrics
        point = Objectives(m.cost, m.mapped_depth, m.f_proxy, m.mapped_cx)
        trial = _Evaluation(mapped, layout, schedule, point, _scalar_loss(m, weights))
        if point not in archive and not any(_dominates(p, point) for p in archive):
            for p in [p for p in archive if _dominates(point, p)]:
                del archive[p]
            archive[point] = trial
        return trial

    members = [evaluate(vector) for vector in population]
    slots = range(population_size)

    def best_slot():
        return min(slots, key=lambda i: members[i].rank())

    def accept(i, vector, trial):
        if trial.rank() < members[i].rank():
            members[i], population[i] = trial, vector

    history = []
    phase = "SABO"
    stagnation = 0
    restart = {}
    last_polished, offset = None, 0
    for generation in range(1, iterations + 1):
        previous_best = members[best_slot()].loss
        for slot, vector in restart.items():
            members[slot] = evaluate(vector)
            population[slot] = vector
        elite = best_slot()
        # One greedy pass over a bounded neighborhood of the current elite.
        # Keep the probe center fixed within the pass. Rotate through the
        # ranked moves on successive visits to the same layout and schedule.
        moves = (_ranked_swaps(population[elite], ir, graph, cx_counts, use_key=use_key_qubit)
                 if use_coa else ())
        # At small population sizes, leave a phase-specific proposal whenever
        # two or more non-restart slots are available.
        polish = min(2, max(1, population_size - len(restart) - 1), len(moves))
        if polish:
            state = (members[elite].placement, members[elite].schedule)
            if state != last_polished:
                offset = 0
            last_polished = state
            center = population[elite].copy()
            for j in range(polish):
                vector = center.copy()
                _swap_sites(vector, sites, *moves[(offset + j) % len(moves)])
                accept(elite, vector, evaluate(vector))
            offset = (offset + polish) % len(moves)

        # Polish takes normal update slots, rotating the omitted slots for fairness.
        active = [i % population_size for i in range(generation, generation + population_size)
                  if i % population_size not in restart]
        if polish:
            active = active[:-polish]
        elite = best_slot()
        if phase == "SABO":
            losses = np.array([m.loss for m in members])
            proposals = _sabo_proposals(population, losses, sites, placement_rng, schedule_rng)
        else:
            center = population[elite].copy()
            proposals = {i: _coa_proposal(population[i], center, ir, graph, generation, iterations,
                                          use_key_qubit, use_schedule, cx_counts,
                                          placement_rng, schedule_rng) for i in active}
        for i in active:
            vector = proposals[i]
            if not use_schedule:
                vector[sites:] = fixed
            accept(i, vector, evaluate(vector))

        restarted = len(restart)
        restart = {}
        best = members[best_slot()].loss
        stagnation = stagnation + 1 if previous_best - best < 1e-6 else 0
        next_phase = phase
        if phase == "SABO" and use_coa and stagnation >= switch_after:
            next_phase = "COA"
        elif phase == "COA" and stagnation >= restart_after:
            next_phase = "SABO"
            worst = sorted(slots, key=lambda i: members[i].rank())[-(population_size // 2):]
            for slot in worst:
                restart[slot] = _restart_proposal(population[slot], ir, graph, use_key_qubit, placement_rng)
        history.append(Generation(generation, phase, best, stagnation, next_phase,
                                  tuple(restart), restarted, evaluations, polish))
        if next_phase != phase:
            stagnation = 0
        phase = next_phase

    points = tuple(sorted(archive, key=lambda p: (p.cost, p.depth, -p.proxy, p.cx)))
    entries = [archive[p] for p in points]
    selected = min(entries, key=_Evaluation.rank)
    return SearchResult(selected.mapped, selected.placement, selected.schedule, evaluations,
                        tuple(history), points, weights, -selected.loss, seeded_count, ratio,
                        tuple(e.mapped.metrics for e in entries), tuple(-e.loss for e in entries))
