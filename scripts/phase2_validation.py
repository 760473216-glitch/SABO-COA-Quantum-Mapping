"""Post-hoc QUEKO gaps, coverage and paired sensitivity summaries for completed suites."""
import csv
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import mean, stdev
from types import SimpleNamespace

from src.benchmark_adapter import BenchmarkAdapter
from src.experiment_design import (FLAGS, METHODS, QX5, SENSITIVITY_IDS, ablation_jobs, build_graph,
                                   primary_jobs, scalability_jobs, sensitivity_jobs)
from src.sabo_coa import _scalar_loss, ahp_weights


OUT = Path(__file__).resolve().parents[1] / "reruns/phase2"
FACTORIES = {"exp2": primary_jobs, "exp3": scalability_jobs,
             "exp4": ablation_jobs, "exp5": sensitivity_jobs}


def queko_gaps(rows, adapter):
    references = {}
    gaps = []
    for r in rows:
        cid = r["circuit_id"]
        if not cid.startswith("queko."):
            continue
        key = cid, r["topology"]
        if key not in references:
            context = adapter.reference_context(cid)
            target = build_graph(r["topology"])
            if (context["architecture"] != target.name or
                    set(target.edges) != {tuple(sorted(e)) for e in context["reference_edges"]}):
                raise ValueError(f"{cid}: independent target does not match reference graph")
            references[key] = context
        ref = references[key]
        sw_opt, d_opt = ref["additional_swaps_optimum"], ref["exact_optimal_depth"]
        fields = ("circuit_id", "topology", "method", "run_id", "seed", "swaps", "mapped_depth")
        gaps.append({**{k: r[k] for k in fields}, "reference_swaps": sw_opt,
                     "reference_depth": d_opt, "swap_gap": r["swaps"] - sw_opt,
                     "depth_gap": r["mapped_depth"] - d_opt,
                     "depth_gap_fraction": (r["mapped_depth"] - d_opt) / d_opt,
                     "reference_model": ref["reference_model_id"]})
    return gaps


def equivalence_summary(rows):
    eligible = [r for r in rows if r["n_qubits"] <= 10]
    passed = [r for r in eligible if r["tier2_applicable"] is True and r["tier2_pass"] is True
              and r["tier2_simulator"] in ("physical_register", "clean_wire_factorization")
              and r["basis_count"] == (2 ** r["n_qubits"] if r["n_qubits"] <= 8 else 32)
              and isinstance(r["max_l2"], (int, float)) and 0 <= r["max_l2"] < 1e-12]
    excluded_ok = all(r["tier2_applicable"] is False and r["tier2_pass"] is None
                      and r["tier2_simulator"] is None and r["basis_count"] == 0 and r["max_l2"] is None
                      for r in rows if r["n_qubits"] > 10)
    tier1 = sum(r["tier1_pass"] is True for r in rows)
    numeric = [r["max_l2"] for r in eligible if isinstance(r["max_l2"], (int, float))
               and math.isfinite(r["max_l2"])]
    return {"tier1_required": len(rows), "tier1_passed": tier1,
            "tier2_required": len(eligible), "tier2_passed": len(passed),
            "basis_count": sum(r["basis_count"] for r in eligible),
            "max_l2": max(numeric, default=None), "ineligible_metadata_consistent": excluded_ok,
            "ok": tier1 == len(rows) and len(passed) == len(eligible) and excluded_ok}


def _sensitivity_metrics(row):
    metrics = ("swaps", "mapped_cx", "mapped_gates", "mapped_depth", "mapping_seconds")
    loss = _scalar_loss(SimpleNamespace(**row), (0.6, 0.4, 0.0))
    return {"loss": loss, **{m: row[m] for m in metrics}}


def sensitivity_summary(rows):
    groups = defaultdict(dict)
    centers = {}
    for r in rows:
        group = (r["circuit_id"], r["sweep"], r["switch_after"], r["restart_after"])
        if r["seed"] in groups[group]:
            raise ValueError(f"duplicate paired sensitivity observation: {group}, {r['seed']}")
        observation = _sensitivity_metrics(r)
        groups[group][r["seed"]] = observation
        if r["sweep"] == "shared_center":
            centers[(r["circuit_id"], r["seed"])] = observation
    result = []
    for (cid, axis, s, t), seeds in sorted(groups.items()):
        summary = dict(circuit_id=cid, topology=QX5, axis=axis, switch_after=s, restart_after=t, n=len(seeds))
        for metric in next(iter(seeds.values())):
            values = [ob[metric] for ob in seeds.values()]
            summary["mean_" + metric] = mean(values)
            summary["sd_" + metric] = stdev(values) if len(values) > 1 else None
            summary["paired_delta_" + metric] = mean(
                ob[metric] - centers[(cid, seed)][metric] for seed, ob in seeds.items())
        result.append(summary)
    return result


def _require_complete(suite, rows):
    expected = {job["job_id"]: job for job in FACTORIES[suite]()}
    if suite == "exp2":
        extras = {r["circuit_id"]: r for r in rows if r.get("source") == "revlib"}
        for cid, sample in extras.items():
            for method in METHODS:
                for run in range(10):
                    key = "|".join((suite, cid, QX5, method, str(run)))
                    expected[key] = dict(circuit_id=cid, topology=QX5, method=method, run_id=run,
                                         seed=42+run, param_seed=42, suite=suite, source="revlib",
                                         qasm_path=sample["qasm_path"], n_qubits=sample["n_qubits"],
                                         asset_sha256=sample["asset_sha256"])
    actual = {r["job_id"] for r in rows}
    wanted = set(expected)
    if len(actual) != len(rows) or actual != wanted:
        raise ValueError(f"{suite} incomplete or duplicated: {len(rows)} rows, "
                         f"{len(wanted - actual)} missing, {len(actual - wanted)} unexpected")
    for row in rows:
        job = expected[row["job_id"]]
        changed = [k for k, v in job.items() if row.get(k) != v]
        if changed:
            raise ValueError(f"{row['job_id']} disagrees with its design for {changed}")


def resource_accounting(row):
    """Independent arithmetic checks on published columns; Tier 1 proves trace ASAP depth."""
    fields = ("orig_gates", "orig_1q", "orig_cx", "orig_depth", "mapped_gates", "mapped_1q",
              "mapped_cx", "mapped_depth", "swaps", "dir_h_gates")
    if any(type(row[k]) is not int or row[k] < 0 for k in fields):
        return False
    directed = row["topology"] == QX5
    m, x, d, s, h = (row[k] for k in ("mapped_gates", "mapped_cx", "mapped_depth", "swaps", "dir_h_gates"))
    g0, x0, d0 = row["orig_gates"], row["orig_cx"], row["orig_depth"]
    return (m == row["cost"] == g0 + (7 if directed else 3)*s + h
            and row["orig_1q"] + x0 == g0 and row["mapped_1q"] + x == m
            and x == x0 + 3*s and h % 4 == 0 and h <= 4*x0 and (directed or h == 0)
            and d0 <= g0 and d0 <= d <= m and (s + h > 0 or d == d0)
            and (m == 0) == (d == 0) and (g0 == 0) == (d0 == 0)
            and math.isclose(row["f_proxy"], .999**row["mapped_1q"] * .99**x * math.exp(-.008*d),
                             rel_tol=1e-13, abs_tol=0))


def search_accounting(row, ahp):
    if row["method"] not in {*FLAGS, "SABO-COA"}:
        return row["objective_evaluations"] is None
    n, t = row["population_size"], row["iterations"]
    weights, cr = ahp if row["use_ahp"] else ((0.6, 0.4, 0.0), None)
    actual_cr = row["ahp_cr"]
    ratio_ok = (actual_cr is None if cr is None else
                actual_cr is not None and math.isclose(actual_cr, cr, abs_tol=1e-13))
    actual_weights = row["weights"]
    loss = _scalar_loss(SimpleNamespace(**row), weights)
    p, r, c = row["polish_evaluations"], row["restart_evaluations"], row["coa_generations"]
    return (row["objective_evaluations"] == n*(t+1) == (656 if row["suite"] == "exp4" else 820)
            and n >= 2 and t >= 0 and p + r <= n*t and 0 <= p <= 2*t and 0 <= c <= t
            and r >= 0 and r % (n//2) == 0 and (row["use_coa"] or p == r == c == 0)
            and 1 <= row["pareto_size"] <= n*(t+1)
            and row["structured_seeds"] == (max(1, int(.4*n+.5)) if row["use_key_qubit"] else 0)
            and len(actual_weights) == 3 and all(math.isclose(a, b, abs_tol=1e-13)
                                                for a, b in zip(actual_weights, weights))
            and ratio_ok and math.isclose(row["selection_score"], -loss, rel_tol=1e-13, abs_tol=1e-14))


def audit_resources(rows):
    weights = ahp_weights()
    gate_ok = sum(resource_accounting(r) for r in rows)
    fe_ok = sum(search_accounting(r, weights) for r in rows)
    return {"resource_rows": len(rows), "gate_depth_proxy_rows_passed": gate_ok,
            "method_budget_rows_passed": fe_ok, "ok": gate_ok == fe_ok == len(rows)}


def _check_frozen_inputs(rows, adapter):
    # The same ID occurs with different methods, layouts, seeds, and experiments.
    # Its byte hash, bound gate stream, source counts and IR depth must stay fixed.
    signatures = {}
    keys = ("asset_sha256", "logical_ir_sha256", "n_qubits", "param_seed", "source",
            "source_instruction_count", "source_parameter_count", "orig_gates", "orig_1q",
            "orig_cx", "orig_depth")
    for row in rows:
        cid = row["circuit_id"]
        signature = tuple(row[k] for k in keys)
        if cid in signatures:
            if signatures[cid] != signature:
                raise ValueError(f"input or parameter binding drift for {cid} at {row['job_id']}")
        else:
            signatures[cid] = signature
            for key in ("asset_sha256", "logical_ir_sha256"):
                sha = row[key]
                if len(sha) != 64 or len(bytes.fromhex(sha)) != 32:
                    raise ValueError(f"invalid {key} for {cid}")
            if row["source"] == "v1" and row["asset_sha256"] != adapter.asset_hash(cid):
                raise ValueError(f"V1 input hash mismatch for {cid}")
            if row["source"] in {"maxcut", "layers12"} and row["asset_sha256"] != row["logical_ir_sha256"]:
                raise ValueError(f"synthetic circuit identity mismatch for {cid}")
    return len(signatures)


def _csv(path, rows):
    tmp = path.with_suffix(".csv.tmp")
    with tmp.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


def main():
    from scripts.batch import read_rows

    data = {suite: read_rows(suite) for suite in FACTORIES}
    for suite, rows in data.items():
        _require_complete(suite, rows)
    adapter = BenchmarkAdapter()
    frozen_inputs = _check_frozen_inputs([r for rows in data.values() for r in rows], adapter)
    per_suite = {suite: equivalence_summary(rows) for suite, rows in data.items()}
    resources = {suite: audit_resources(rows) for suite, rows in data.items()}
    pool = [r for suite in ("exp2", "exp3", "exp4") for r in data[suite]]
    totals = equivalence_summary(pool)
    results = {"suites": per_suite, "total": totals, "total_scope": ["exp2", "exp3", "exp4"],
               "threshold_strict": 1e-12, "sensitivity_circuits": SENSITIVITY_IDS,
               "resource_checks": resources, "distinct_verified_inputs": frozen_inputs}
    out = OUT / "exp5"
    temp = out / "equivalence_summary.json.tmp"
    temp.write_text(json.dumps(results, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temp.replace(out / "equivalence_summary.json")
    _csv(out / "equivalence_by_suite.csv", [dict(suite=k, **v) for k, v in per_suite.items()])
    if not all(v["ok"] for v in (*per_suite.values(), *resources.values())):
        raise ValueError("equivalence coverage or published resource metrics violated the frozen protocol")
    _csv(OUT / "exp2/queko_gaps.csv", queko_gaps(data["exp2"], adapter))
    _csv(out / "sensitivity_summary.csv", sensitivity_summary(data["exp5"]))
    print(f"{totals['tier1_passed']} Tier 1 and {totals['tier2_passed']} Tier 2 cases verified in Exp 2–4")


if __name__ == "__main__":
    main()
