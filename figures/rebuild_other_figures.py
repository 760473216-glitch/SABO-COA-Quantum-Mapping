"""Rebuild the five carried-forward main-text figures from saved observations."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import make_figures_and_tables as plots


class MainTextFigures(plots.Figures):
    names = {"fig01_two_layer_mapper", "fig02_continuous_ranks",
             "fig03_primary_sources_devices", "fig05_scalability_structure",
             "fig08_representative_structure"}

    def save(self, fig, name, caption, source):
        if name in self.names:
            super().save(fig, name, caption, source)
        else:
            plots.plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for generated PDF and PNG files")
    output = parser.parse_args().output
    output.mkdir(parents=True, exist_ok=False)
    art = MainTextFigures(output)
    phase2 = ROOT / "results/phase2"

    def runs(suite):
        with (phase2 / suite / "runs.jsonl").open(encoding="utf-8") as rows:
            return plots.pd.DataFrame(json.loads(row) for row in rows if row.strip())

    plots.style()
    plots.workflow(art)
    plots.continuous(art, plots.pd.read_csv(phase2 / "exp1/function_summary.csv"))
    plots.primary(art, runs("exp2"))
    exp3 = runs("exp3")
    plots.scalability(art, exp3)
    plots.representative(art, exp3)
    assert {r["figure"] for r in art.records} == art.names


if __name__ == "__main__":
    main()
