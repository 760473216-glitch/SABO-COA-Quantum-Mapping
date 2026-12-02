"""Initialize a separate rerun and compare its external inputs before and after execution."""
import argparse
import hashlib
import json
import os
import platform
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

from src.benchmark_adapter import DEFAULT_ROOT, snapshot_checkout

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reruns/phase2"
FROZEN_PROTOCOL_SHA = "935f13f69134c9c357320529ea1982f60c457096a47a7226c1c6ae76bdb90e62"
SOURCE_INDEX = ROOT / "provenance/rerun-source-sha256.json"


def now():
    return datetime.now(timezone.utc).isoformat()


def atomic_json(path, data):
    path = Path(path)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_protocol():
    if sha256(ROOT / "results/protocol_summary.json") != FROZEN_PROTOCOL_SHA:
        raise ValueError("historical protocol digest differs")
    for member, expected in json.loads(SOURCE_INDEX.read_bytes()).items():
        if sha256(ROOT / member) != expected:
            raise ValueError(f"candidate source differs: {member}")


def checkout_signature():
    encoded = {path.as_posix(): [value.hex() if isinstance(value, bytes) else value for value in values]
               for path, values in snapshot_checkout(DEFAULT_ROOT).items()}
    data = json.dumps(encoded, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {"entries": len(encoded), "sha256": hashlib.sha256(data).hexdigest()}


def environment():
    packages = ("numpy", "scipy", "networkx", "qiskit", "matplotlib", "pandas", "pytest")
    thread_keys = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "RAYON_NUM_THREADS", "QISKIT_PARALLEL")
    return {"python": platform.python_version(), "platform": platform.platform(),
            "logical_cpus": os.cpu_count(), "packages": {p: version(p) for p in packages},
            "thread_settings": {k: os.environ.get(k) for k in thread_keys}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("start", "finish"))
    parser.add_argument("--synthetic-only", action="store_true",
                        help="start an Exp 1/3 run without an external QCB checkout")
    args = parser.parse_args()
    if args.stage == "finish" and args.synthetic_only:
        parser.error("finish reads the scope from the start record")
    check_protocol()
    start = OUT / "run_start.json"
    if args.stage == "start":
        scope = "synthetic" if args.synthetic_only else "full"
        checkout = None if args.synthetic_only else checkout_signature()
        record = {"scope": scope, "input_snapshot": checkout, "environment": environment(),
                  "candidate_sources_sha256": sha256(SOURCE_INDEX),
                  "historical_protocol_sha256": FROZEN_PROTOCOL_SHA}
        if start.exists():
            previous = json.loads(start.read_bytes())
            if any(previous.get(k) != v for k, v in record.items()):
                raise ValueError("changed source, environment, scope or checkout; use a fresh candidate extraction")
            return
        OUT.mkdir(exist_ok=True, parents=True)
        if any(OUT.iterdir()):
            raise RuntimeError("missing start record for an existing rerun")
        atomic_json(start, {**record, "utc": now()})
        return
    previous = json.loads(start.read_bytes())
    if previous["candidate_sources_sha256"] != sha256(SOURCE_INDEX):
        raise ValueError("candidate source list changed since start")
    current = None if previous["scope"] == "synthetic" else checkout_signature()
    same = current == previous["input_snapshot"]
    atomic_json(OUT / "readonly_final.json", {"utc": now(), "scope": previous["scope"],
                "input_snapshot": current, "matches_start": same})
    if not same:
        raise RuntimeError("external checkout differs from the initial snapshot")


if __name__ == "__main__":
    main()
