"""Rebuild numerical tables from saved run records without launching experiments."""
import argparse
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.run_exp1_continuous import _tables
from src.continuous_bench import FUNCTIONS, METHODS as OPTIMIZERS
from src.stats_analysis import METHODS, STRUCTURE, validate_pairs
from table_functions import (
    equivalence_summary, latex_table, mapping_tables, method_means, sensitivity_summary,
)

DATA = ROOT / "results" / "phase2"


def load_rows(suite):
    folder = DATA / suite
    manifest = json.loads((folder / "manifest.json").read_bytes())
    planned = {j["job_id"]: j for j in manifest["jobs"]}
    rows = []
    with (folder / "runs.jsonl").open("rb") as handle:
        for line in handle:
            row = json.loads(line)
            job = planned.pop(row["job_id"])
            if any(row[k] != v for k, v in job.items()) or row["manifest_sha256"] != manifest["manifest_sha256"]:
                raise ValueError(f"Job metadata mismatch: {row['job_id']}")
            row.pop("record_sha256")  # As in scripts.batch.read_rows, omit the envelope digest.
            rows.append(row)
    if planned or len(rows) != manifest["expected"]:
        raise ValueError(f"Incomplete or duplicate records for {suite}")
    return rows


def continuous_tables(rows, folder):
    raw, summary, ranks, posthoc, omnibus = _tables(rows)
    exp1 = folder / "exp1"
    exp1.mkdir()
    raw.sort_values(["function_id", "run_id", "method"]).to_csv(exp1/"raw.csv", index=False)
    summary.to_csv(exp1/"function_summary.csv", index=False)
    ranks = ranks.sort_values("average_rank")
    ranks.to_csv(exp1/"average_ranks.csv", index=False)
    posthoc.to_csv(exp1/"posthoc.csv", index=False)
    (exp1/"omnibus.json").write_text(json.dumps(omnibus, indent=2) + "\n", encoding="utf-8")
    wide = summary.pivot(index="function_id", columns="method", values="mean_plus_minus_std")
    wide = wide.reindex(index=list(FUNCTIONS), columns=OPTIMIZERS)
    wide.to_csv(exp1/"mean_std.csv")
    latex_table(folder/"exp1_mean_sd.tex", wide.reset_index())
    latex_table(folder/"exp1_ranks.tex", ranks)
    latex_table(folder/"exp1_posthoc.tex", posthoc[["scope", "function_id", "comparator", "p_raw", "p_holm", "rank_biserial"]])


def queko_tables(rows, folder):
    keys = ["circuit_id", "topology"]
    fields = ["reference_swaps", "reference_depth", "reference_model"]
    refs = pd.read_csv(DATA/"exp2/queko_gaps.csv")[keys + fields].drop_duplicates()
    frame = pd.DataFrame([r for r in rows if r["circuit_id"].startswith("queko.")])
    gaps = frame.merge(refs, on=keys, how="left", validate="many_to_one")
    if gaps[fields].isna().any().any() or len(refs) != 6:
        raise ValueError("Incomplete QUEKO reference metadata")
    gaps["swap_gap"] = gaps.swaps - gaps.reference_swaps
    gaps["depth_gap"] = gaps.mapped_depth - gaps.reference_depth
    summary = gaps.groupby(["circuit_id", "method"])[["swap_gap", "depth_gap"]].mean().reset_index()
    summary.to_csv(folder/"exp2_queko_by_circuit.csv", index=False)
    summary.groupby("method")[["swap_gap","depth_gap"]].mean().to_csv(folder/"exp2_queko_means.csv")
    latex_table(folder/"exp2_queko.tex", summary)


def pre_routing_inventory(rows, folder):
    """Reconstruct Supplementary Table S9 from the repeated Exp 2 input measurements."""
    fields = ("n_qubits", "source_instruction_count", "source_parameter_count",
              "orig_1q", "orig_cx", "orig_gates", "orig_depth")
    circuits = {}
    for row in rows:
        circuit_id = row["circuit_id"]
        values = tuple(row[field] for field in fields)
        if circuits.setdefault(circuit_id, values) != values:
            raise ValueError(f"Inconsistent input measurements for {circuit_id}")
    if len(circuits) != 32:
        raise ValueError(f"Expected 32 primary circuits, found {len(circuits)}")

    header = (r"\textbf{Circuit ID} & \textbf{Qubits} & "
              r"\shortstack{\textbf{Source}\\\textbf{Instr.}} & "
              r"\shortstack{\textbf{Free}\\\textbf{Params.}} & "
              r"\textbf{1Q} & \textbf{CX} & $\boldsymbol{G_0}$ & $\boldsymbol{D_0}$\\")
    lines = [r"\begin{longtable}{@{}p{10.9cm}rrrrrrr@{}}", r"\toprule", header,
             r"\midrule", r"\endfirsthead", r"\toprule", header, r"\midrule",
             r"\endhead", r"\bottomrule", r"\endfoot"]
    for circuit_id, values in sorted(circuits.items()):
        label = r"\texttt{" + circuit_id.replace("_", r"\_") + "}"
        lines.append(" & ".join([label, *map(str, values)]) + r"\\")
    lines.append(r"\end{longtable}")
    (folder / "exp2_pre_routing_inventory.tex").write_text(
        "\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def sensitivity_and_coverage(rows, folder):
    sweep = pd.DataFrame(sensitivity_summary(rows["exp5"]))
    sweep.to_csv(folder/"sensitivity_summary.csv", index=False)
    selected = ["circuit_id", "switch_after", "restart_after"]
    latex_table(folder/"exp5_sensitivity.tex", sweep[selected+["mean_swaps", "mean_mapped_cx", "mean_mapped_depth"]])
    latex_table(folder/"exp5_sensitivity_timing.tex", sweep[selected+["mean_mapping_seconds", "sd_mapping_seconds", "paired_delta_mapping_seconds"]])
    sweep.groupby(["switch_after", "restart_after"])[["paired_delta_mapped_cx", "paired_delta_mapped_depth",
                                                      "paired_delta_mapping_seconds"]].mean().to_csv(folder/"exp5_sensitivity_means.csv")
    coverage = {k: equivalence_summary(v) for k, v in rows.items() if k != "exp1"}
    table = pd.DataFrame(coverage).T.reset_index(names="suite")
    latex_table(folder/"exp5_equivalence.tex", table[["suite", "tier1_required", "tier1_passed",
                                                     "tier2_required", "tier2_passed", "max_l2"]])
    comparison = rows["exp2"] + rows["exp3"] + rows["exp4"]
    coverage["exp2_to_4"] = equivalence_summary(comparison)
    coverage["exp2_to_5"] = equivalence_summary(comparison + rows["exp5"])
    pd.DataFrame(coverage).T.rename_axis("suite").to_csv(folder/"equivalence_coverage.csv")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT/"rebuilt/tables",
                        help="New output directory. Existing paths are refused.")
    folder = parser.parse_args().out.resolve()
    if folder == DATA or DATA in folder.parents:
        parser.error("Choose an output directory outside the stored records.")
    folder.mkdir(parents=True, exist_ok=False)
    rows = {f"exp{i}": load_rows(f"exp{i}") for i in range(1, 6)}
    continuous_tables(rows["exp1"], folder)
    mapping = {}
    for suite, methods in METHODS.items():
        mapping[suite] = validate_pairs(rows[suite], methods, 30 if suite == "exp4" else 10)
        mapping_tables(mapping[suite], suite, folder)
    means = method_means(mapping)
    means.to_csv(folder/"method_means.csv", index=False)
    latex_table(folder/"method_structure_means.tex", means[["suite", "method", "n_circuits", *STRUCTURE]])
    latex_table(folder/"method_timing_means.tex", means[["suite", "method", "n_circuits", "mapping_seconds"]])
    queko_tables(rows["exp2"], folder)
    pre_routing_inventory(rows["exp2"], folder)
    sensitivity_and_coverage(rows, folder)
    print(f"Tables written to {folder}")


if __name__ == "__main__":
    main()
