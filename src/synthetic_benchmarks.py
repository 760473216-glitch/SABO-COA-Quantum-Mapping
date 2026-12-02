"""Deterministic input generators. Circuit seeds are independent of mapping run IDs."""
import math

import networkx as nx
import numpy as np
from qiskit import QuantumCircuit


LAYERS = 12
DENSITIES = (20, 35, 50, 65, 80)
WIDTHS = (8, 12, 16, 20, 24, 30)
# Rounded target at each layer boundary apportions disjoint CX pairs evenly.
def cumulative_pairs(layers, width, pct):
    return (layers * (width // 2) * pct + 50) // 100


def scalability_circuit(n_qubits, density_percent, seed):
    """12 full-width parallel layers; density is the fraction of wire slots in CX."""
    if n_qubits not in WIDTHS or density_percent not in DENSITIES:
        raise ValueError("unknown scalability width or density")
    rng = np.random.default_rng(seed)
    qc = QuantumCircuit(n_qubits, name=f"layers12_q{n_qubits}_d{density_percent}")
    rotations = (qc.rx, qc.ry, qc.rz)
    for layer in range(LAYERS):
        order = rng.permutation(n_qubits)
        pairs = (cumulative_pairs(layer + 1, n_qubits, density_percent)
                 - cumulative_pairs(layer, n_qubits, density_percent))
        for j in range(0, 2 * pairs, 2):
            qc.cx(int(order[j]), int(order[j + 1]))
        for q in order[2 * pairs:]:
            rotations[int(rng.integers(3))](float(rng.uniform(0.1, 2 * math.pi - 0.1)), int(q))
    return qc


GAMMAS = (0.41, 0.73)
BETAS = (0.29, 0.52)


def cubic_edges(n_qubits, graph_seed):
    """Select the first connected cubic graph in a deterministic seed sequence."""
    if n_qubits < 4 or n_qubits % 2:
        raise ValueError("a simple cubic graph needs even order of at least four")
    while True:
        graph = nx.random_regular_graph(3, n_qubits, seed=graph_seed)
        if nx.is_connected(graph):
            return tuple(sorted(tuple(sorted(edge)) for edge in graph.edges))
        graph_seed += 1


def maxcut_qaoa(n_qubits, p, graph_seed):
    """Prepare |+>^n and apply exp(-i gamma C) and exp(-i beta sum X).

    C = sum((I-ZuZv)/2). The global phase from the identity term is retained.
    For a given width p=1 and p=2 use the same graph and first-layer angles.
    """
    if p not in (1, 2):
        raise ValueError("the QAOA design supports p=1 or p=2")
    edges = cubic_edges(n_qubits, graph_seed)
    qc = QuantumCircuit(n_qubits, name=f"maxcut_q{n_qubits}_p{p}")
    qc.h(range(n_qubits))
    for gamma, beta in zip(GAMMAS[:p], BETAS[:p]):
        for u, v in edges:
            qc.cx(u, v)
            qc.rz(-gamma, v)
            qc.cx(u, v)
        qc.global_phase -= len(edges) * gamma / 2
        qc.rx(2 * beta, range(n_qubits))
    return qc
