"""Fixed jobs and circuit suppliers for mapping experiments 2 through 5."""
import hashlib
import re
from pathlib import Path

from qiskit import qasm2

from .benchmark_adapter import BenchmarkAdapter, CORE, KNOWN_OPTIMUM
from .synthetic_benchmarks import (DENSITIES, LAYERS, WIDTHS, cumulative_pairs, maxcut_qaoa,
                                   scalability_circuit)
from .topologies import aspen4, grid, heavy_hex, qx5, sycamore


METHODS = ("Ref-Greedy", "A*", "SABRE", "SABO-COA")
QX5 = "IBM-QX5-directed"
QX5_UNDIRECTED = "IBM-QX5-undirected"
HH27 = "heavy-hex-27"
QAOA_V1 = "qasmbench.qasm2.qaoa.q06"
SENSITIVITY_IDS = (QAOA_V1, "mqt.alg.graphstate.q08.d03.s17", "qasmbench.qasm2.ising.q10",
                   "controlled.efficient_su2_ryrz.q12.r02", "mqt.alg.graphstate.q16.d03.s17")
# Ordered by schedule, COA, key qubits, AHP. The four ablations use identical AHP weights.
FLAGS = {
    "Perm-only": (False, False, False, True),
    "Perm+Schedule": (True, False, False, True),
    "SABO-COA w/o key": (True, True, False, True),
    "Full SABO-COA": (True, True, True, True),
}
FLAG_NAMES = ("use_schedule", "use_coa", "use_key_qubit", "use_ahp")


def _v1(circuit_id):
    width = int(re.search(r"\.q(\d+)(?:\.|$)", circuit_id)[1])
    return {"circuit_id": circuit_id, "source": "v1", "n_qubits": width}


def build_graph(topology):
    if topology in (QX5, QX5_UNDIRECTED):
        return qx5(directed=topology == QX5)
    if topology == HH27:
        return heavy_hex(27)
    if topology == "Aspen-4":
        return aspen4()
    if topology == "Sycamore":
        return sycamore()
    if match := re.fullmatch(r"grid-(\d+)", topology):
        return grid(int(match[1]))
    if match := re.fullmatch(r"heavy-hex-(27|65)-subgraph-(\d+)", topology):
        graph = heavy_hex(int(match[2]))
        if graph.name == topology:
            return graph
    raise ValueError(f"unsupported experiment topology {topology!r}")


def load_circuit(job, adapter):
    source = job["source"]
    if source == "v1":
        return adapter.load(job["circuit_id"])
    if source == "layers12":
        return scalability_circuit(job["n_qubits"], job["density_percent"], job["circuit_seed"])
    if source == "maxcut":
        return maxcut_qaoa(job["n_qubits"], job["p"], job["circuit_seed"])
    if source == "revlib":
        data = Path(job["qasm_path"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != job["asset_sha256"]:
            raise ValueError(f"RevLib bytes changed since job construction: {job['qasm_path']}")
        return qasm2.loads(data.decode("utf-8-sig"), custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS)
    raise ValueError(f"unsupported circuit source {source!r}")


def _jobs(suite, sample, topology, methods, runs, **settings):
    for method in methods:
        for run in range(runs):
            job = dict(sample, suite=suite, topology=topology, method=method, run_id=run,
                       seed=42 + run, param_seed=42)
            if method == "SABO-COA" or method in FLAGS:
                flags = FLAGS.get(method, (True, True, True, False))
                job.update(population_size=16 if suite == "exp4" else 20, iterations=40,
                           switch_after=8, restart_after=5, **dict(zip(FLAG_NAMES, flags)))
            job.update(settings)
            parts = [suite, sample["circuit_id"], topology, method, str(run)]
            if suite == "exp5":
                parts.extend([str(job["switch_after"]), str(job["restart_after"])])
            job["job_id"] = "|".join(parts)
            yield job


def _extra_qasm(directory):
    directory = Path(directory).resolve(strict=True)
    if not directory.is_dir():
        raise ValueError(f"expected QASM directory: {directory}")
    files = sorted(p for p in directory.iterdir() if p.is_file() and p.suffix.lower() == ".qasm")
    if not files:
        raise ValueError(f"directory contains no .qasm circuits: {directory}")
    for path in files:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        sample = dict(source="revlib", circuit_id=f"revlib.{path.stem}.{digest[:16]}",
                      qasm_path=str(path), asset_sha256=digest)
        circuit = load_circuit(sample, None)
        if not 1 <= circuit.num_qubits <= 16:
            raise ValueError(f"{path.name} does not fit IBM QX5")
        yield dict(sample, n_qubits=circuit.num_qubits)


def primary_jobs(extra_qasm_dir=None):
    adapter = BenchmarkAdapter()
    jobs = []
    core, known = adapter.ids(CORE), adapter.ids(KNOWN_OPTIMUM)
    if (len(core), len(known), len(set(core + known))) != (26, 6, 32):
        raise ValueError("unexpected V1 membership")
    for circuit_id in core:
        sample = _v1(circuit_id)
        topologies = (QX5, HH27) if sample["n_qubits"] <= 16 else (HH27,)
        for topology in topologies:
            jobs.extend(_jobs("exp2", sample, topology, METHODS, 10))
    for circuit_id in known:
        sample = _v1(circuit_id)
        # Target architecture is predeclared by width, independent of reference_context.
        topology = {16: "Aspen-4", 54: "Sycamore"}[sample["n_qubits"]]
        jobs.extend(_jobs("exp2", sample, topology, METHODS, 10))
    if extra_qasm_dir is not None:
        for sample in _extra_qasm(extra_qasm_dir):
            jobs.extend(_jobs("exp2", sample, QX5, METHODS, 10))
    return jobs


def scalability_jobs():
    jobs = []
    for width in WIDTHS:
        for pct in DENSITIES:
            sample = dict(source="layers12", circuit_id=f"synthetic.layers12.q{width:02d}.d{pct:02d}",
                          circuit_seed=30_000 + 100 * width + pct, n_qubits=width,
                          density_percent=pct, two_qubit_density=pct / 100, layers=LAYERS,
                          realized_two_qubit_density=2 * cumulative_pairs(LAYERS, width, pct) / (LAYERS * width))
            hh = f"heavy-hex-{27 if width <= 27 else 65}-subgraph-{width}"
            for family, topology in (("grid", f"grid-{width}"), ("heavy-hex", hh)):
                jobs.extend(_jobs("exp3", sample, topology, METHODS[1:], 10, topology_family=family))
    return jobs


def ablation_jobs():
    samples = [_v1(QAOA_V1)]
    for width in (6, 8, 10, 12, 14):
        for p in ((1,) if width == 6 else (1, 2)):
            samples.append(dict(source="maxcut", circuit_id=f"synthetic.maxcut3.q{width:02d}.p{p}",
                                circuit_seed=40_000 + width, n_qubits=width, p=p))
    return [job for sample in samples for job in _jobs("exp4", sample, QX5_UNDIRECTED, FLAGS, 30)]


def sensitivity_jobs():
    # One factor at a time. The shared default is compiled only once per circuit/seed.
    settings = [(s, 5, "switch") for s in (4, 6, 10, 12)]
    settings += [(8, t, "restart") for t in (3, 8)] + [(8, 5, "shared_center")]
    return [job for cid in SENSITIVITY_IDS for switch, restart, axis in settings
            for job in _jobs("exp5", _v1(cid), QX5, ("SABO-COA",), 10,
                             switch_after=switch, restart_after=restart, sweep=axis)]


def mapping_cli(suite, factory, *, allow_extra_qasm=False):
    import argparse
    from scripts.batch import run_jobs
    from scripts.mapping_jobs import execute

    parser = argparse.ArgumentParser(description=f"Run the frozen {suite} mapping protocol")
    parser.add_argument("--workers", type=int, default=16)
    if allow_extra_qasm:
        parser.add_argument("--extra-qasm-dir", type=Path)
    args = parser.parse_args()
    jobs = factory(args.extra_qasm_dir) if allow_extra_qasm else factory()
    return run_jobs(suite, jobs, execute, workers=args.workers)
