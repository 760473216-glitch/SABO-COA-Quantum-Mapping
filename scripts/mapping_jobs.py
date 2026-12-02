"""Mapping and verification harness for the frozen suite; no mapping policy lives here."""
from dataclasses import asdict, dataclass
from functools import lru_cache
from time import perf_counter, process_time

from scripts.batch import digest
from src import baselines
from src.benchmark_adapter import BenchmarkAdapter
from src.circuit_ir import bind_parameters, to_ir
from src.equivalence import verify_tier1, verify_tier2
from src.experiment_design import FLAGS, build_graph, load_circuit
from src.sabo_coa import optimize


@dataclass
class Input:
    ir: object
    reference: object
    input_sha: str
    ir_sha: str
    source_ops: int
    parameter_count: int


_inputs = {}
_graph = lru_cache(maxsize=32)(build_graph)


def prepare_inputs(jobs):
    """Normalize each unique source once in the coordinator; broadcast only in memory."""
    adapter = None
    out = {}
    for job in jobs:
        cid = job["circuit_id"]
        if cid in out:
            continue
        if job["source"] == "v1" and adapter is None:
            adapter = BenchmarkAdapter()
        raw = load_circuit(job, adapter)
        bound = bind_parameters(raw, job["param_seed"])
        ir = to_ir(bound)
        if ir.n_qubits != job["n_qubits"] or bound.parameters:
            raise ValueError(f"unexpected width or unresolved parameter for {cid}")
        ir_sha = digest([ir.n_qubits, ir.global_phase,
                         [(g.name, g.qubits, g.params) for g in ir.gates]])
        raw_sha = adapter.asset_hash(cid) if job["source"] == "v1" else job.get("asset_sha256", ir_sha)
        out[cid] = Input(ir, bound if ir.n_qubits <= 10 else None, raw_sha, ir_sha,
                         len(raw.data), raw.num_parameters)
    return out


def init_worker(inputs):
    global _inputs
    _inputs = inputs


def execute(job):
    cid = job["circuit_id"]
    sample = _inputs[cid] if cid in _inputs else prepare_inputs([job])[cid]
    ir, graph = sample.ir, _graph(job["topology"])
    method = job["method"]
    opts = method == "SABO-COA" or method in FLAGS
    if opts:
        hyper = {k: job[k] for k in ("population_size", "iterations", "switch_after", "restart_after",
                                     "use_schedule", "use_key_qubit", "use_coa", "use_ahp")}
    else:
        fn = {"Ref-Greedy": baselines.ref_greedy, "A*": baselines.astar, "SABRE": baselines.sabre}[method]
    begin_cpu, begin = process_time(), perf_counter()
    if opts:
        search = optimize(ir, graph, seed=job["seed"], **hyper)
        mapped = search.route
    else:
        mapped = fn(ir, graph, seed=job["seed"])
    elapsed, cpu = perf_counter()-begin, process_time()-begin_cpu
    checks_begin = perf_counter()
    eligible = ir.n_qubits <= 10
    if eligible:
        check = verify_tier2(ir, graph, mapped, reference_circuit=sample.reference, seed=42, tolerance=1e-12)
    else:
        verify_tier1(ir, graph, mapped)
    m = mapped.metrics
    row = {**asdict(m), "mapping_seconds": elapsed, "mapping_cpu_seconds": cpu,
           "verification_seconds": perf_counter()-checks_begin,
           "asset_sha256": sample.input_sha, "logical_ir_sha256": sample.ir_sha,
           "source_instruction_count": sample.source_ops, "source_parameter_count": sample.parameter_count,
           "tier1_pass": True, "tier2_applicable": eligible, "tier2_pass": True if eligible else None,
           "basis_count": check.basis_count if eligible else 0, "max_l2": check.max_l2 if eligible else None,
           "tier2_simulator": check.simulator if eligible else None,
           "initial_layout": list(mapped.initial_layout), "final_layout": list(mapped.final_layout),
           "objective_evaluations": None}
    if opts:
        n, t = hyper["population_size"], hyper["iterations"]
        expected = 656 if job["suite"] == "exp4" else 820
        if search.evaluations != expected or [g.evaluations for g in search.history] != [n*(i+2) for i in range(t)]:
            raise ValueError("optimizer budget mismatch")
        if hyper["use_ahp"] and not 0 <= search.ahp_consistency_ratio < 0.1:
            raise ValueError("AHP consistency check failed")
        if search.selection_score != max(search.archive_scores):
            raise ValueError("archive selected a nonmaximal utility")
        row.update(objective_evaluations=search.evaluations, selection_score=search.selection_score,
                   weights=search.weights, ahp_cr=search.ahp_consistency_ratio, pareto_size=len(search.archive),
                   structured_seeds=search.seeded_count, polish_evaluations=sum(g.polish_evaluations for g in search.history),
                   restart_evaluations=sum(g.restarted_evaluations for g in search.history),
                   coa_generations=sum(g.phase == "COA" for g in search.history))
    if (job["suite"] == "exp3" and job["n_qubits"] == 8 and job["density_percent"] == 50 and
            job["topology"] == "grid-8" and job["run_id"] == 0 and method == "SABO-COA"):
        def diagram(ops):
            return [{"name": p.name, "qubits": p.qubits} for p in ops]
        row["figure_example"] = {"original": diagram(ir.gates), "mapped": diagram(mapped.primitives),
                                 "initial_layout": mapped.initial_layout, "final_layout": mapped.final_layout,
                                 "edges": graph.edges}
    return row
