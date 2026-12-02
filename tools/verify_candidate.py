"""Read the archive checksums, job manifests and retained records without running the model."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = [(1500, 0, 0), (2280, 2280, 1440), (1800, 1800, 300),
            (1200, 1200, 720), (350, 350, 210)]


def check(condition, message):
    if not condition:
        raise ValueError(message)


def fingerprint(obj):
    encoded = json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True,
                         separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def check_files():
    count = 0
    checksums = (ROOT / "SHA256SUMS.txt").read_text(encoding="utf-8")
    for line in checksums.splitlines():
        expected, name = line.split("  ", 1)
        path = (ROOT / name).resolve(strict=True)
        check(ROOT in path.parents, f"Path outside bundle in manifest: {name}")
        check(hashlib.sha256(path.read_bytes()).hexdigest() == expected, f"Changed file: {name}")
        count += 1
    print(f"Matched {count} member hashes (SHA256SUMS.txt excludes itself).")


def check_suite(number):
    suite = f"exp{number}"
    folder = ROOT / "results" / "phase2" / suite
    manifest = json.loads((folder / "manifest.json").read_bytes())
    signature = manifest.pop("manifest_sha256")
    check(manifest["suite"] == suite and fingerprint(manifest) == signature, f"{suite} manifest")
    jobs = {job["job_id"]: job for job in manifest["jobs"]}
    check(len(jobs) == len(manifest["jobs"]) == manifest["expected"], f"{suite} design size")
    tier1 = tier2 = count = 0
    with (folder / "runs.jsonl").open("rb") as stream:
        for line in stream:
            row = json.loads(line)
            key = row["job_id"]
            historical = row.pop("record_sha256")
            check(row["manifest_sha256"] == signature and historical == fingerprint(row), key)
            job = jobs.pop(key)
            check(all(row[k] == v for k, v in job.items()), key)
            count += 1
            if number == 1:
                continue
            check(row["tier1_pass"] is True, key)
            tier1 += 1
            check(row["tier2_applicable"] == (row["n_qubits"] <= 10), key)
            if row["tier2_applicable"]:
                check(row["tier2_pass"] is True and 0 <= row["max_l2"] < 1e-12, key)
                tier2 += 1
    check(not jobs and (count, tier1, tier2) == EXPECTED[number - 1], f"{suite} recorded coverage")
    print(f"{suite}   {count:4} jobs   {tier1:4} structural passes   {tier2:4} numerical passes")


if __name__ == "__main__":
    check_files()
    for suite_number in range(1, 6):
        check_suite(suite_number)
