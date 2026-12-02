"""Schedule and summarize the 1,500 paired Exp 1 minimizations."""
from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

import numpy as np

from src.continuous_bench import FUNCTIONS, METHODS, minimize


OUTPUT = Path(__file__).resolve().parents[1] / "reruns" / "phase2" / "exp1"


def jobs():
    return [
        dict(job_id=f"{fid}_{method}_r{run:02d}", function_id=fid, function_name=fn.name,
             method=method, run_id=run, seed=42 + run, dimension=30, population_size=30, iterations=500)
        for fid, fn in FUNCTIONS.items() for run in range(30) for method in METHODS
    ]


def execute(job):
    start = perf_counter()
    outcome = minimize(job["function_id"], job["method"], job["seed"], dimension=job["dimension"],
                       population_size=job["population_size"], iterations=job["iterations"])
    return {**outcome, "runtime_seconds": perf_counter()-start}


def _tables(rows):
    import pandas as pd
    from scipy.stats import friedmanchisquare
    from src.stats_analysis import holm_adjust, paired_summary

    raw = pd.DataFrame(rows)
    expected = {j["job_id"]: j for j in jobs()}
    if len(raw) != len(expected) or set(raw.job_id) != expected.keys():
        raise ValueError("Exp 1 requires exactly 1,500 distinct planned tasks")
    for row in raw.to_dict("records"):
        if any(row.get(k) != v for k, v in expected[row["job_id"]].items()):
            raise ValueError(f"Exp 1 task metadata mismatch: {row['job_id']}")
    if (not np.isfinite(raw[["best_fitness", "initial_best", "runtime_seconds"]]).all().all()
            or (raw.best_fitness > raw.initial_best).any() or (raw.runtime_seconds < 0).any()
            or not (raw.objective_evaluations == 15_030).all()):
        raise ValueError("invalid continuous endpoint, runtime or evaluation count")
    data = raw.pivot(index=["function_id", "seed"], columns="method", values="best_fitness")
    means = data.groupby(level="function_id").mean().reindex(index=list(FUNCTIONS), columns=METHODS)
    ranks = means.rank(axis=1, method="average")
    run_stats = raw.groupby(["function_id", "function_name", "method"])["best_fitness"].agg(
        n="count", mean="mean", std="std").reset_index()
    run_stats["rank"] = [ranks.loc[r.function_id, r.method] for r in run_stats.itertuples()]
    run_stats["mean_plus_minus_std"] = [f"{r.mean:.8g} ± {r.std:.8g}" for r in run_stats.itertuples()]
    avg = ranks.mean().rename("average_rank").reset_index()
    if np.all(ranks.to_numpy() == ranks.iloc[0, 0]):
        stat, p = 0.0, 1.0
    else:
        stat, p = friedmanchisquare(*(means[m] for m in METHODS))
    contrasts = []
    for idx, method in enumerate(METHODS[:-1]):
        # Rank differences have a shared unit across heterogeneous function scales.
        effect = paired_summary((ranks[method] - ranks["SABO-COA"]).to_numpy(), seed=2718+idx)
        contrasts.append(dict(scope="all_functions", function_id="all", comparator=method,
                              family="four_function_rank_comparisons", **effect))
        for fidx, fid in enumerate(FUNCTIONS):
            block = data.loc[fid].sort_index()
            effect = paired_summary((block[method] - block["SABO-COA"]).to_numpy(),
                                    seed=2718 + (fidx+1)*10 + idx)
            contrasts.append(dict(scope="paired_seeds", function_id=fid, comparator=method,
                                  family="forty_within_function_comparisons", **effect))
    posthoc = pd.DataFrame(contrasts)
    posthoc["p_holm"] = posthoc.groupby("family")["p_raw"].transform(holm_adjust)
    omnibus = dict(test="Friedman", blocks="10 functions; mean best observed fitness over 30 seeds",
                   n_blocks=10, methods=list(METHODS), statistic=float(stat), df=4, p=float(p))
    return raw, run_stats, avg, posthoc, omnibus


def summarize():
    from scripts.batch import read_rows

    raw, summary, ranks, posthoc, omnibus = _tables(read_rows("exp1"))
    OUTPUT.mkdir(exist_ok=True, parents=True)
    raw.sort_values(["function_id", "run_id", "method"]).to_csv(OUTPUT / "raw.csv", index=False)
    summary.to_csv(OUTPUT / "function_summary.csv", index=False)
    wide = summary.pivot(index="function_id", columns="method", values="mean_plus_minus_std")
    wide.reindex(index=list(FUNCTIONS), columns=METHODS).to_csv(OUTPUT / "mean_std.csv")
    ranks.sort_values("average_rank").to_csv(OUTPUT / "average_ranks.csv", index=False)
    posthoc.to_csv(OUTPUT / "posthoc.csv", index=False)
    record = {
        "omnibus": omnibus,
        "posthoc": posthoc.to_dict("records"),
        "endpoint": "minimum observed objective over all 15,030 evaluations; SD uses ddof=1",
        "rank_definition": "within-function ranks of method means, ascending, midranks for ties",
        "posthoc_design": ("Two-sided paired Wilcoxon signed-rank. Across functions, pair the 10 "
                           "within-function ranks for each comparator versus SABO-COA (Holm family 4). "
                           "Within each function pair 30 fitness values by seed (Holm family 40). "
                           "Positive paired differences favor SABO-COA."),
        "function_source": "Yao, Liu & Lin (1999), Table I and appendix, https://doi.org/10.1109/4235.771163",
        "functions": {fid: asdict(function) for fid, function in FUNCTIONS.items()},
        "common_design": ("D=30; N=30; 500 generations. Uniform initialization on [0,1]^30; "
                          "clip proposals in normalized coordinates then affine-decode to each box. "
                          "SeedSequence(42+run_id).spawn(3) supplies independent initialization, "
                          "search and observation noise streams. F7 draws fresh U[0,1) by FE index."),
        "variants": {
            "PSO": "global-best, c1=c2=2, linear inertia 0.9 to 0.4; initial velocity U(-0.1,0.1), cap 0.2; zero velocity on clipped axes",
            "DE": "generational rand/1/bin; 3 distinct donors excluding target, F=0.5, CR=0.9, one forced donor coordinate, accept ties",
            "SABO": "Eq. 4 in spec, synchronous sign-weighted subtraction with coordinatewise U(0,1) and v in {1,2}; strict greedy replacement",
            "COA": "continuous Eq. 5 contraction x + 2*(1-t/(2*T))*U*(best-x); strict greedy replacement",
            "SABO-COA": "same continuous operators, starts with SABO, absolute gain <1e-6 for 8/5 generations switches/restarts; worst-half uniform restarts charged within the next generation",
        },
    }
    (OUTPUT / "statistics.json").write_text(json.dumps(record, indent=2, allow_nan=False) + "\n",
                                            encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", default=16, type=int)
    parser.add_argument("--summarize-only", action="store_true")
    args = parser.parse_args()
    if not args.summarize_only:
        from scripts.batch import run_jobs
        run_jobs("exp1", jobs(), execute, workers=args.workers)
    summarize()


if __name__ == "__main__":
    main()
