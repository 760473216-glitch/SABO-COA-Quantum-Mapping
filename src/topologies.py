"""Static hardware graphs. Routing distance ignores CX direction."""
from collections import deque
from math import ceil, sqrt
from numbers import Integral

import numpy as np


class CouplingGraph:
    def __init__(self, n_qubits, edges, *, directed=False, name="custom"):
        if not isinstance(n_qubits, Integral) or n_qubits < 1:
            raise ValueError("expected positive physical width")
        arcs = set()
        for u, v in edges:
            if not all(isinstance(q, Integral) and 0 <= q < n_qubits for q in (u, v)) or u == v:
                raise ValueError(f"invalid coupling edge {(u, v)}")
            arcs.add((int(u), int(v)))
        self.name = name
        self.n_qubits = n_qubits
        self.directed = directed
        self.edges = tuple(sorted({(min(u, v), max(u, v)) for u, v in arcs}))
        self.native_edges = frozenset(arcs if directed else arcs | {(v, u) for u, v in arcs})
        neighbors = [[] for _ in range(n_qubits)]
        for u, v in self.edges:
            neighbors[u].append(v)
            neighbors[v].append(u)
        self.adjacency = tuple(tuple(sorted(row)) for row in neighbors)
        dist = np.full((n_qubits, n_qubits), -1, dtype=int)
        for source in range(n_qubits):
            dist[source, source] = 0
            queue = deque([source])
            while queue:
                u = queue.popleft()
                for v in self.adjacency[u]:
                    if dist[source, v] < 0:
                        dist[source, v] = dist[source, u] + 1
                        queue.append(v)
            if np.any(dist[source] < 0):
                raise ValueError("disconnected coupling graph")
        dist.flags.writeable = False
        self.dist = dist

    def shortest_path(self, u, v):
        path = [u]
        while u != v:
            u = next(w for w in self.adjacency[u] if self.dist[w, v] == self.dist[u, v] - 1)
            path.append(u)
        return tuple(path)


def qx5(directed=True):
    # IBM QX5 (Rueschlikon), control -> target.
    arcs = [(1, 0), (1, 2), (2, 3), (3, 4), (3, 14), (5, 4),
            (6, 5), (6, 7), (6, 11), (7, 10), (8, 7), (9, 8), (9, 10),
            (11, 10), (12, 5), (12, 11), (12, 13), (13, 4), (13, 14),
            (15, 0), (15, 2), (15, 14)]
    return CouplingGraph(16, arcs, directed=directed, name="IBM-QX5-" + ("directed" if directed else "undirected"))


def grid(n_qubits):
    if n_qubits < 1:
        raise ValueError("expected positive grid size")
    columns = ceil(sqrt(n_qubits))
    edges = [(i, i + 1) for i in range(n_qubits - 1) if (i + 1) % columns]
    edges.extend((i, i + columns) for i in range(n_qubits - columns))
    return CouplingGraph(n_qubits, edges, name=f"grid-{n_qubits}")


def aspen4():
    edges = [(i, i + 1) for i in range(15) if i != 7]
    edges.extend((i, i + 8) for i in (0, 3, 4, 7))
    return CouplingGraph(16, edges, name="Aspen-4")


def sycamore():
    # QUEKO hardware numbering: nine staggered rows of six physical qubits.
    edges = [(i, i + 6) for i in range(48)]
    for row in range(8):
        for column in range(6):
            other = column + (1 if row % 2 else -1)
            if 0 <= other < 6:
                edges.append((6 * row + column, 6 * (row + 1) + other))
    return CouplingGraph(54, edges, name="Sycamore")


def heavy_hex(n_qubits):
    """IBM Montreal (27) and Manhattan (65), or a connected induced subgraph."""
    if not 1 <= n_qubits <= 65:
        raise ValueError("heavy-hex width must be between 1 and 65")
    if n_qubits <= 27:
        width = 27
        edges = [(0,1),(1,2),(1,4),(2,3),(3,5),(4,7),(5,8),(6,7),
                 (7,10),(8,9),(8,11),(10,12),(11,14),(12,13),(12,15),
                 (13,14),(14,16),(15,18),(16,19),(17,18),(18,21),
                 (19,20),(19,22),(21,23),(22,25),(23,24),(24,25),(25,26)]
    else:
        width = 65
        rows = [(0,9),(13,23),(27,37),(41,51),(55,64)]
        edges = [(i, i + 1) for first, last in rows for i in range(first, last)]
        bridges = [(0,10,13),(4,11,17),(8,12,21),(15,24,29),(19,25,33),
                   (23,26,37),(27,38,41),(31,39,45),(35,40,49),(43,52,56),
                   (47,53,60),(51,54,64)]
        for u, v, w in bridges:
            edges.extend(((u, v), (v, w)))
    full = CouplingGraph(width, edges, name=f"heavy-hex-{width}")
    if n_qubits == width:
        return full
    center = min(range(width), key=lambda q: (sum(full.dist[q]), q))
    chosen = sorted(range(width), key=lambda q: (full.dist[center, q], q))[:n_qubits]
    index = {q: i for i, q in enumerate(chosen)}
    induced = [(index[u], index[v]) for u, v in full.edges if u in index and v in index]
    return CouplingGraph(n_qubits, induced, name=f"heavy-hex-{width}-subgraph-{n_qubits}")
