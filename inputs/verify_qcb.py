"""Check the bytes of a separately supplied QCB tree without loading its code or circuits."""

import argparse
import csv
import hashlib
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Root of an authorized QCB V1 tree")
    parser.add_argument("--all", action="store_true", help="Also check preprocessing and notice files")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    required = {"selected QPY", "selection reader input", "post-hoc reference", "reader module"}
    failed = 0
    checked = 0
    with Path(__file__).with_name("qcb-files.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if not args.all and row["role"] not in required:
                continue
            checked += 1
            locator = row["qcb_relative_path"]
            path = (root / locator).resolve()
            if not path.is_relative_to(root) or not path.is_file():
                print(f"Missing or outside tree: {locator}")
                failed += 1
                continue
            with path.open("rb") as asset:
                digest = hashlib.file_digest(asset, "sha256").hexdigest()
            if path.stat().st_size != int(row["bytes"]) or digest != row["sha256"]:
                print(f"Byte mismatch: {locator}")
                failed += 1
    print(f"{checked} files checked, {failed} mismatches")
    return int(failed != 0)


if __name__ == "__main__":
    raise SystemExit(main())
