"""Rebuild Supplementary Figures S1--S8 from preserved Exp 2 observations."""

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import make_figures_and_tables as plots


class SupplementaryFigures(plots.Figures):
    names = {
        "fig04_circuit_aspen_4_1",
        "fig04_circuit_ibm_qx5_directed_1",
        "fig04_circuit_ibm_qx5_directed_2",
        "fig04_circuit_ibm_qx5_directed_3",
        "fig04_circuit_sycamore_1",
        "fig04_circuit_heavy_hex_27_1",
        "fig04_circuit_heavy_hex_27_2",
        "fig04_circuit_heavy_hex_27_3",
    }

    def save(self, fig, name, caption, source):
        if name in self.names:
            super().save(fig, name, caption, source)
        else:
            plots.plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for generated PDF and PNG files")
    output = parser.parse_args().output.resolve()
    protected = (ROOT / "results", ROOT / "figures/reference", ROOT / "figures/reference-supplementary")
    if any(output == path.resolve() or path.resolve() in output.parents for path in protected):
        parser.error("Choose an output directory outside the preserved observations and reference figures.")
    output.mkdir(parents=True, exist_ok=False)
    with (ROOT / "results/phase2/exp2/runs.jsonl").open(encoding="utf-8") as handle:
        data = plots.pd.DataFrame(json.loads(row) for row in handle if row.strip())
    art = SupplementaryFigures(output)
    plots.style()
    plots.primary(art, data)
    written = {record["figure"] for record in art.records}
    if written != art.names:
        raise RuntimeError(f"Unexpected supplementary figure set: {sorted(written)}")
    print(f"Supplementary Figures S1--S8 written to {output}")


if __name__ == "__main__":
    main()
