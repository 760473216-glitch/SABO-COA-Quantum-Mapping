"""Run the archived R2 plotting script with a new, protected output directory."""

import argparse
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for the five regenerated R2 PDFs")
    output = parser.parse_args().output.resolve()
    protected = (ROOT / "results", ROOT / "figures/reference", ROOT / "figures/reference-supplementary")
    if any(output == path.resolve() or path.resolve() in output.parents for path in protected):
        parser.error("Choose an output directory outside the preserved observations and reference figures.")
    output.mkdir(parents=True, exist_ok=False)
    archived_script = ROOT / "figures/redraw_figures.py"
    previous_argv = sys.argv
    try:
        sys.argv = [str(archived_script), str(ROOT), str(output)]
        runpy.run_path(str(archived_script), run_name="__main__")
    finally:
        sys.argv = previous_argv


if __name__ == "__main__":
    main()
