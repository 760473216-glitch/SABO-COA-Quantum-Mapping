"""Read-only statistical and formatting functions selected from the original analysis code."""
import math
import re
from collections import defaultdict
from math import log1p
from statistics import mean, stdev
from types import SimpleNamespace

import numpy as np
import pandas as pd
from src.stats_analysis import METHODS, METRICS, STRUCTURE, paired_analysis, circuit_summary

QX5 = "IBM-QX5-directed"
CX_WEIGHT = log1p(-0.01) / log1p(-0.001)


def _tex(s):
    escaped = {"\\": r"\textbackslash{}", "_": r"\_", "%": r"\%", "&": r"\&",
               "#": r"\#", "$": r"\$", "{": r"\{", "}": r"\}", "^": r"\textasciicircum{}"}
    text = str(s)
    identifier = " " not in text and any(c.isalpha() for c in text)
    wtl = bool(re.fullmatch(r"\d+/\d+/\d+", text))
    return "".join(escaped.get(c, c) + (r"\allowbreak{}" if (identifier and c in "._/+-") or (wtl and c=="/") else "")
                   for c in text)

def latex_table(path, data, *, keep_method_spelling=False):
    """Portable longtable fragment. Keeps identifiers and scientific notation intact."""
    def cell(value):
        if isinstance(value, (float, np.floating)):
            return f"{value:.5g}" if np.isfinite(value) else "NA"
        if keep_method_spelling and value == "Perm+Schedule":
            return "Perm+Schedule"
        return _tex(value)
    row_end = " " + chr(92) * 2
    headers = " & ".join(map(_tex, data.columns)) + row_end
    width = [min(35,max(len(str(c)),int(data[c].astype(str).str.len().quantile(.90)),
                        9 if c=="Method" else 4)) for c in data.columns]
    spec = "".join(r">{\raggedright\arraybackslash}p{" + f"{0.87*w/sum(width):.4f}" +
                   r"\linewidth}" for w in width)
    lines = [r"% Requires longtable, booktabs, array, and either lscape or pdflscape.", r"\begingroup",
             r"\setlength{\tabcolsep}{2pt}", r"\small"]
    if len(width)>7:
        lines.append(r"\begin{landscape}")
    lines.extend([r"\begin{longtable}{" + spec + "}",
             r"\toprule", headers, r"\midrule", r"\endfirsthead", r"\toprule",
             headers, r"\midrule", r"\endhead"])
    lines.extend(" & ".join(cell(v) for v in row) + row_end for row in data.itertuples(index=False, name=None))
    lines.extend([r"\bottomrule", r"\end{longtable}"])
    if len(width)>7:
        lines.append(r"\end{landscape}")
    lines.append(r"\endgroup")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

def _mean_sd(mean, sd):
    return f"{mean:.5g} ± {sd:.4g}"

def mapping_tables(data, suite, folder, repeats=5000):
    folder.mkdir(parents=True, exist_ok=True)
    id_cols = ["circuit_id", "topology", "method", "run_id", "seed"]
    for category, metrics in [("structure", STRUCTURE), ("timing", ("mapping_seconds",))]:
        data[[*id_cols, *metrics]].to_csv(folder / f"{suite}_{category}_raw.csv", index=False)
        summary = circuit_summary(data, metrics)
        summary.to_csv(folder / f"{suite}_{category}_by_circuit.csv", index=False)
        tex = summary[["circuit_id", "topology", "method", "n_runs"]].copy()
        names = dict(swaps="SWAP", mapped_cx="CX", mapped_gates="Gates", mapped_depth="Depth",
                     dir_h_gates="Dir H", f_proxy="Proxy", mapping_seconds="Time (s)")
        for metric in metrics:
            tex[names[metric]] = [_mean_sd(m, s) for m, s in
                                  zip(summary[metric + "_mean"], summary[metric + "_std"])]
        # The two S7 panels print the method name without a discretionary break.
        latex_table(folder / f"{suite}_{category}_by_circuit.tex", tex,
                    keep_method_spelling=(suite == "exp4"))
    stats = paired_analysis(data, suite, repeats=repeats)
    stats.to_csv(folder / f"{suite}_paired_statistics.csv", index=False)
    statistics_tex(suite,folder,stats)
    return stats

def statistics_tex(suite,folder,stats):
    for level, sub in stats.groupby("level"):
        tex = sub[["circuit_id", "metric", "comparator", "n"]].rename(columns={"comparator":"Method"})
        tex["W/T/L"] = sub.apply(lambda r: f"{r.wins}/{r.ties}/{r.losses}", axis=1)
        tex["Mean [95% CI]"] = sub.apply(
            lambda r: f"{r.mean_benefit:.4g} [{r.ci95_low:.4g}, {r.ci95_high:.4g}]", axis=1)
        for key, heading in (("rank_biserial", "Rank biserial"), ("p_raw", "p"), ("p_holm", "Holm p")):
            tex[heading] = sub[key]
        latex_table(folder / f"{suite}_{level}_statistics.tex", tex)

def method_means(all_data):
    """Equal circuit weight; within each circuit average seeds and available topologies."""
    tables=[]
    for suite in METHODS:
        d=all_data[suite]
        cells=d.groupby(["circuit_id","topology","method"])[list(METRICS)].mean()
        circuits=cells.groupby(["circuit_id","method"]).mean()
        means=circuits.groupby("method").mean()
        means.insert(0,"n_circuits",circuits.groupby("method").size())
        means.insert(0,"suite",suite)
        tables.append(means.reset_index())
    return pd.concat(tables,ignore_index=True)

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

def _scalar_loss(metrics, weights):
    """Same cost, scale and weights throughout search and final archive selection."""
    extra = CX_WEIGHT - 1.0
    native_cost = metrics.cost + extra * metrics.mapped_cx
    original_cost = metrics.orig_gates + extra * metrics.orig_cx
    return (weights[0] * native_cost / max(1.0, original_cost)
            + weights[1] * metrics.mapped_depth / max(1, metrics.orig_depth)
            + weights[2] * (1.0 - metrics.f_proxy))
