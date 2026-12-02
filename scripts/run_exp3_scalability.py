"""Mapping experiment 3. Use --workers to set the process pool size."""
if __package__ in (None, ""):
    from pathlib import Path
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.experiment_design import mapping_cli, scalability_jobs as jobs


if __name__ == "__main__":
    mapping_cli("exp3", jobs)
