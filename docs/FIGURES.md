# Rebuilding the figures

The three plotting commands in the README write to new directories. Five main-text figures and all eight supplementary figures use the experiment environment with Matplotlib 3.11.2. The other five main figures use the supplied R2 wrapper and Matplotlib 3.10.8. All workflows run from the repository root. [Environment setup and commands](../README.md)

| Paper figure | Output filename stem | Input and plotted quantity | Entry point under `figures/` |
| --- | --- | --- | --- |
| 1 | fig01_two_layer_mapper | Workflow defined in the plotting source | rebuild_other_figures.py |
| 2 | fig02_continuous_ranks | Exp 1 function summary, per-function and mean ranks | rebuild_other_figures.py |
| 3 | fig03_primary_sources_devices | Exp 2 runs, paired structural gains by source and device | rebuild_other_figures.py |
| 4 | fig10_queko_gaps | Exp 2 gap table, mean extra SWAPs and depth for six QUEKO instances | rebuild_r2_figures.py |
| 5 | fig05_scalability_structure | Exp 3 runs, structural changes by width and topology | rebuild_other_figures.py |
| 6 | fig06_scalability_time | Exp 3 runs, median and interquartile range of seed-mean runtimes across densities | rebuild_r2_figures.py |
| 7 | fig07_ablation_circuit_pairs | Exp 4 runs, per-circuit output/input ratios across four ablations | rebuild_r2_figures.py |
| 8 | fig09_sensitivity | Exp 5 sweep summary, deviations from the shared centre (8, 5) | rebuild_r2_figures.py |
| 9 | fig08_representative_structure | The single retained Exp 3 gate/layout example | rebuild_other_figures.py |
| 10 | fig11_equivalence | Exp 2–4 runs, ECDF of 2,460 recorded per-mapping maximum L2 errors | rebuild_r2_figures.py |
| S1–S8 | fig04_circuit_* | Exp 2 per-circuit panels in supplement order, Aspen-4, directed QX5 (three pages), Sycamore and Heavy-Hex-27 (three pages) | rebuild_supplementary_figures.py |

`figures/rebuild_r2_figures.py` calls the byte-preserved `redraw_figures.py` with a protected output directory. The reference indexes contain the original filenames and SHA-256 values. The PDFs themselves are kept with the authors’ article materials. The original R2 NumPy, pandas and font-build versions were not recorded. The release check compared PDF renderings at 144 dpi. For byte identification of an existing reference PDF, use its archived digest. [Main figure index](../figures/reference.csv) · [Supplementary figure index](../figures/supplementary-reference.csv) · [Font notice](../notices/LICENSE_DEJAVU.txt)
