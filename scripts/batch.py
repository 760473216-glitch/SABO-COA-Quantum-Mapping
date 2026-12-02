"""One shared process pool at a time, deterministic task manifests and durable per-job evidence."""
from __future__ import annotations

import hashlib
import json
import os
import random
import statistics
import time
import traceback
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from contextlib import contextmanager
from pathlib import Path

from scripts.phase2_guard import OUT, ROOT, FROZEN_PROTOCOL_SHA, atomic_json, check_protocol, now


def canonical(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def _append(stream, data):
    stream.write(canonical(data) + b"\n")
    stream.flush()
    os.fsync(stream.fileno())


@contextmanager
def _pool_lock():
    path = ROOT / ".cache/phase2_pool.lock"
    path.parent.mkdir(exist_ok=True)
    with path.open("a+b") as stream:
        if stream.tell() == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def _read_journal(folder, fingerprint, *, recover=False):
    path = folder / "runs.jsonl"
    if not path.exists():
        return []
    rows = []
    seen = set()
    with path.open("r+b" if recover else "rb") as stream:
        while True:
            pos = stream.tell()
            line = stream.readline()
            if not line:
                break
            if not line.endswith(b"\n"):
                if recover:
                    stream.seek(pos)
                    stream.truncate()
                    break
                raise ValueError(f"incomplete trailing checkpoint at {path}:{pos}")
            item = json.loads(line)
            checksum = item.pop("record_sha256")
            if digest(item) != checksum or item["manifest_sha256"] != fingerprint:
                raise ValueError(f"invalid evidence at {path}:{pos}")
            if item["job_id"] in seen:
                raise ValueError(f"duplicate result {item['job_id']}")
            seen.add(item["job_id"])
            rows.append(item)
    return rows


def read_rows(suite):
    folder = OUT / suite
    manifest = json.loads((folder / "manifest.json").read_bytes())
    return _read_journal(folder, manifest["manifest_sha256"])


def _measured(execute, job):
    wall, cpu = time.perf_counter(), time.process_time()
    result = execute(job)
    return {**result, "worker_wall_seconds": time.perf_counter()-wall,
            "worker_cpu_seconds": time.process_time()-cpu}


def _manifest(suite, jobs):
    files = ["scripts/batch.py", "scripts/phase2_guard.py"]
    if suite == "exp1":
        files += ["src/continuous_bench.py", "scripts/run_exp1_continuous.py"]
    else:
        files += ["scripts/mapping_jobs.py", "src/experiment_design.py", "src/synthetic_benchmarks.py"]
    paths = {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in files}
    if len({j["job_id"] for j in jobs}) != len(jobs):
        raise ValueError("task IDs must be unique")
    base = {"suite": suite, "jobs": jobs, "expected": len(jobs), "seed_order_shuffle": 20261127,
            "protocol_sha256": FROZEN_PROTOCOL_SHA, "execution_sources": paths,
            "candidate_sources_sha256": hashlib.sha256((ROOT / "provenance/rerun-source-sha256.json").read_bytes()).hexdigest(),
            "jitter_policy": "two consecutive windows of 32 jobs (>=0.10 CPU s) with wall/CPU p90:p10 >1.5 or median >1.6; reduce simultaneous jobs 16 to 12"}
    return {**base, "manifest_sha256": digest(base)}


def run_jobs(suite, jobs, execute, workers=16):
    if workers < 1 or workers > 16:
        raise ValueError("workers must be between 1 and 16")
    check_protocol()
    if not (OUT / "run_start.json").exists():
        raise ValueError("initialize the candidate rerun with scripts.phase2_guard start")
    start = json.loads((OUT / "run_start.json").read_bytes())
    if start["scope"] == "synthetic" and suite not in {"exp1", "exp3"}:
        raise ValueError("a full QCB start is required for this suite")
    folder = OUT / suite
    folder.mkdir(parents=True, exist_ok=True)
    jobs = sorted(list(jobs), key=lambda j: j["job_id"])
    manifest = _manifest(suite, jobs)
    with _pool_lock():
        path = folder / "manifest.json"
        if path.exists() and json.loads(path.read_bytes()) != manifest:
            raise RuntimeError(f"existing {suite} rows belong to another input/code manifest")
        if not path.exists():
            atomic_json(path, manifest)
        rows = _read_journal(folder, manifest["manifest_sha256"], recover=True)
        done_ids = {r["job_id"] for r in rows}
        if not done_ids.issubset({j["job_id"] for j in jobs}):
            raise ValueError("unexpected completed job")
        todo = [j for j in jobs if j["job_id"] not in done_ids]
        random.Random(20261127).shuffle(todo)
        # A long-tail order change affects scheduling only; seed generation uses job metadata.
        concurrency = OUT / "concurrency.json"
        limit = workers
        if workers == 16 and concurrency.exists():
            limit = min(workers, json.loads(concurrency.read_bytes())["workers"])
        prior_seconds = 0
        status = folder / "progress.json"
        if status.exists():
            prior_seconds = json.loads(status.read_bytes()).get("active_seconds", 0)
        begin = time.perf_counter()
        errors = 0
        def snapshot():
            return {"suite": suite, "expected": len(jobs), "completed": len(rows),
                    "failed_this_invocation": errors, "workers": limit, "utc": now(),
                    "active_seconds": prior_seconds + time.perf_counter()-begin,
                    "complete": len(rows) == len(jobs), "manifest_sha256": manifest["manifest_sha256"]}
        with (folder/"runs.jsonl").open("ab") as journal, (folder/"progress.jsonl").open("ab") as events:
            _append(events, {"event": "resume" if rows else "start", **snapshot()})
            atomic_json(status, snapshot())
            if not todo:
                return rows
            print(f"{suite}: {len(rows)}/{len(jobs)} complete; starting {limit} workers", flush=True)
            ratios, bad_windows = [], 0
            iterator = iter(todo)
            pool_options = {}
            if execute.__module__ == "scripts.mapping_jobs":
                from scripts.mapping_jobs import init_worker, prepare_inputs
                pool_options = {"initializer": init_worker, "initargs": (prepare_inputs(todo),)}
            with ProcessPoolExecutor(max_workers=limit, **pool_options) as pool:
                pending = {}
                def refill():
                    while len(pending) < limit:
                        job = next(iterator, None)
                        if job is None:
                            return
                        pending[pool.submit(_measured, execute, job)] = (job, limit)
                refill()
                while pending:
                    finished, _ = wait(pending, return_when=FIRST_COMPLETED)
                    for future in finished:
                        job, submitted_at = pending.pop(future)
                        try:
                            result = future.result()
                        except Exception as exc:
                            errors += 1
                            _append(events, {"event": "error", "job_id": job["job_id"], "utc": now(),
                                             "error": repr(exc), "traceback": traceback.format_exc()})
                            if errors >= 4:
                                raise RuntimeError(f"{suite}: four failed jobs; see {folder}/progress.jsonl") from exc
                            continue
                        if any(k in result and result[k] != v for k, v in job.items()):
                            raise ValueError("worker changed a task identifier or setting")
                        row = {**job, **result, "suite": suite, "workers_at_submit": submitted_at,
                               "completed_utc": now(), "manifest_sha256": manifest["manifest_sha256"]}
                        _append(journal, {**row, "record_sha256": digest(row)})
                        rows.append(row)
                        if limit == 16 and row["worker_cpu_seconds"] >= 0.10:
                            ratios.append(row["worker_wall_seconds"]/row["worker_cpu_seconds"])
                            if len(ratios) == 32:
                                ordered = sorted(ratios)
                                spread = ordered[28]/ordered[3]
                                median = statistics.median(ordered)
                                bad_windows = bad_windows+1 if spread > 1.5 or median > 1.6 else 0
                                _append(events, {"event": "timing_window", "utc": now(), "n": 32,
                                                 "p90_over_p10": spread, "median_wall_over_cpu": median,
                                                 "consecutive_high_jitter": bad_windows})
                                ratios.clear()
                                if bad_windows >= 2:
                                    limit = 12
                                    change = {"utc": now(), "workers": 12, "suite": suite,
                                              "reason": "two consecutive high-jitter windows",
                                              "median_wall_over_cpu": median, "p90_over_p10": spread}
                                    atomic_json(concurrency, change)
                                    _append(events, {"event":"workers_reduced", **change})
                        if len(rows) % 10 == 0 or len(rows) == len(jobs):
                            cur = snapshot()
                            _append(events, {"event":"progress", **cur})
                            atomic_json(status, cur)
                            if len(rows) % 100 == 0 or cur["complete"]:
                                print(f"{suite}: {len(rows)}/{len(jobs)}", flush=True)
                    refill()
            atomic_json(status, snapshot())
            _append(events, {"event": "end", **snapshot()})
        if errors or len(rows) != len(jobs):
            raise RuntimeError(f"{suite}: unfinished jobs; verified rows can be resumed")
        return rows
