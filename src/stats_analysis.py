"""Paired analysis of frozen circuit-mapping checkpoints."""
from __future__ import annotations

import hashlib

import numpy as np
import pandas as pd
from scipy.stats import rankdata, wilcoxon


PAIR = ["circuit_id", "topology", "run_id", "seed"]
STRUCTURE = ("swaps", "mapped_cx", "mapped_gates", "mapped_depth", "dir_h_gates", "f_proxy")
METRICS = (*STRUCTURE, "mapping_seconds")
METHODS = {
    "exp2": ("SABO-COA", "Ref-Greedy", "A*", "SABRE"),
    "exp3": ("SABO-COA", "A*", "SABRE"),
    "exp4": ("Full SABO-COA", "Perm-only", "Perm+Schedule", "SABO-COA w/o key"),
}


def validate_pairs(rows, methods, run_count, base_seed=42):
    """Require every method and planned seed exactly once at each circuit/topology."""
    data = pd.DataFrame(rows).copy()
    required = ["method", *PAIR, *METRICS]
    if data.empty or not set(required).issubset(data.columns):
        raise ValueError("empty data or missing paired measurement columns")
    if data[required].isna().any().any() or not np.isfinite(data[list(METRICS)]).all().all():
        raise ValueError("non-finite or missing paired observation")
    if set(data.method) != set(methods) or data.duplicated(["method", *PAIR]).any():
        raise ValueError("unexpected method roster or duplicate paired observation")
    if (data.seed != base_seed + data.run_id).any() or set(data.run_id) != set(range(run_count)):
        raise ValueError("invalid seed or run roster")
    groups = data.groupby(["circuit_id", "topology", "method"]).size()
    cells = len(data[["circuit_id", "topology"]].drop_duplicates())
    if len(groups) != cells * len(methods) or not (groups == run_count).all():
        raise ValueError("incomplete method or run pairs")
    return data.sort_values([*PAIR, "method"]).reset_index(drop=True)


def holm_adjust(pvalues):
    p = np.asarray(pvalues, dtype=float)
    if p.ndim != 1 or not np.isfinite(p).all() or np.any((p < 0) | (p > 1)):
        raise ValueError("p-values must be finite probabilities")
    order = np.argsort(p, kind="stable")
    adjusted = np.empty_like(p)
    adjusted[order] = np.minimum(1, np.maximum.accumulate((len(p) - np.arange(len(p))) * p[order]))
    return adjusted


def _bootstrap_mean(values, rng, repeats):
    # Resampling paired differences equals resampling matched pairs jointly.
    # A chunk bounds temporary allocations for large run-level comparison sets.
    n = len(values)
    result = np.empty(repeats)
    chunk = max(1, min(512, 500_000 // n))
    for start in range(0, repeats, chunk):
        size = min(chunk, repeats - start)
        result[start:start + size] = values[rng.integers(n, size=(size, n))].mean(axis=1)
    return np.quantile(result, [0.025, 0.975])


def paired_summary(differences, *, seed, repeats=5000):
    """Positive differences favor the focal method. Ties contribute zero to W/T/L effects."""
    d = np.asarray(differences, dtype=float)
    if d.ndim != 1 or not len(d) or not np.isfinite(d).all() or repeats < 1:
        raise ValueError("expected finite paired differences and positive bootstrap size")
    nonzero = d[d != 0]
    # For all-zero differences the null distribution is degenerate. The chosen
    # convention gives a two-sided p of 1 and signed-rank effect of 0.
    if len(nonzero):
        ranks = rankdata(np.abs(nonzero), method="average")
        effect = np.sum(np.sign(nonzero) * ranks) / ranks.sum()
        p = wilcoxon(d, zero_method="wilcox", alternative="two-sided", method="auto").pvalue
    else:
        effect, p = 0.0, 1.0
    if np.all(d == d[0]):
        lo = hi = d[0]
    else:
        lo, hi = _bootstrap_mean(d, np.random.default_rng(seed), repeats)
    return dict(n=len(d), wins=int(np.sum(d > 0)), ties=int(np.sum(d == 0)), losses=int(np.sum(d < 0)),
                mean_benefit=float(d.mean()), median_benefit=float(np.median(d)), ci95_low=float(lo),
                ci95_high=float(hi), rank_biserial=float(effect), p_raw=float(p), bootstrap_repeats=repeats,
                bootstrap_seed=seed)


def paired_analysis(data, suite, repeats=5000):
    """Compute matched circuit-mean and run contrasts; add per-circuit Exp4 tests."""
    focal, *comparators = METHODS[suite]
    results = []
    for comparator in comparators:
        target = data[data.method == focal].set_index(PAIR)[list(METRICS)].sort_index()
        ref = data[data.method == comparator].set_index(PAIR)[list(METRICS)].sort_index()
        if len(target) == 0 or not target.index.equals(ref.index) or not target.index.is_unique:
            raise ValueError(f"pair mismatch: {focal}, {comparator}")
        diff = ref - target
        diff["f_proxy"] *= -1
        panels = [("run", "all", diff), ("circuit", "all", diff.groupby(level="circuit_id").mean())]
        if suite == "exp4":
            panels += [("within_circuit", cid, group) for cid, group in diff.groupby(level="circuit_id")]
        for level, scope, panel in panels:
            for metric in METRICS:
                family = "|".join((suite, level, metric))
                token = "|".join((family, str(scope), focal, comparator))
                seed = int.from_bytes(hashlib.sha256(token.encode()).digest()[:4], "big")
                stats = paired_summary(panel[metric].to_numpy(), seed=seed, repeats=repeats)
                results.append(dict(suite=suite, level=level, circuit_id=scope, metric=metric,
                                    focal=focal, comparator=comparator, holm_family=family, **stats))
    table = pd.DataFrame(results)
    groups = table.groupby("holm_family", sort=False)["p_raw"]
    table["family_size"] = groups.transform("size")
    table["p_holm"] = groups.transform(holm_adjust)
    return table


def circuit_summary(data, columns):
    """One circuit/topology/method per row, with seed-level mean and sample SD."""
    groups = data.groupby(["circuit_id", "topology", "method"], sort=True)
    result = groups[list(columns)].agg(["mean", "std"])
    result.columns = [f"{metric}_{stat}" for metric, stat in result.columns]
    result.insert(0, "n_runs", groups.size())
    return result.reset_index()
