# SABO-COA quantum circuit mapping

Reproduction materials for *A Hybrid SABO-COA Algorithm for Topology-Constrained Quantum Circuit Mapping*, Electronics manuscript 4732215. The five experiment journals contain 7,130 runs. You can rebuild the paper’s quantitative tables and all 18 figures from these files on a CPU. An exact new execution of the full experiment also needs separately authorized benchmark inputs.

## Rebuild the reported results

Run the following PowerShell commands from the repository root with CPython 3.14.0. On other platforms use the corresponding virtual-environment Python executable. The first command uses only the standard library. It verifies the file digests, the SHA-256 digest of each job manifest, and the association of every journal row with its planned job.

```powershell
python -B tools/verify_candidate.py
python -m venv .venv-study
.\.venv-study\Scripts\python.exe -m pip install -r requirements.txt
.\.venv-study\Scripts\python.exe -B -X utf8 analysis/rebuild_tables.py
.\.venv-study\Scripts\python.exe -B -X utf8 figures/rebuild_other_figures.py rebuilt/figures-other
.\.venv-study\Scripts\python.exe -B -X utf8 figures/rebuild_supplementary_figures.py rebuilt/figures-supplementary
```

Use a second environment for the five revised figures. The delivered PDFs identify Matplotlib 3.10.8. The historical experiment environment used Matplotlib 3.11.2. The exact NumPy and pandas versions used in the original redraw were not recorded. The reconstruction check used NumPy 2.5.3 and pandas 3.1.1 for both sets.

```powershell
python -m venv .venv-r2
.\.venv-r2\Scripts\python.exe -m pip install -r figures/requirements-r2.txt "numpy==2.5.3" "pandas==3.1.1"
.\.venv-r2\Scripts\python.exe -B -X utf8 figures/rebuild_r2_figures.py rebuilt/figures-r2
```

Choose a new output directory for each invocation. The table command writes to `rebuilt/tables/` by default and accepts `--out`. It reads the journals and six recorded QUEKO reference contexts. The figures use the journals, their archived summaries and the supplied plotting definitions. In the Windows release check, the 13 LaTeX fragments for Supplementary Tables S1–S9 matched the delivered supplement byte for byte. The ten main figures and eight supplementary figures matched the reference renderings at 144 dpi. The public files include reference hashes for comparison. Different PDF writers and creation timestamps can change the PDF bytes. [Table definitions and coverage](docs/DATA.md) · [Figure-to-source map](docs/FIGURES.md)

## Experiment records

| Suite | Runs | Historical design |
| --- | ---: | --- |
| Exp 1, continuous optimization | 1,500 | Five optimizers, 15,030 function evaluations per method and seed |
| Exp 2, primary mapping comparison | 2,280 | 32 input circuits, 57 circuit–device pairs, four methods, ten paired seeds |
| Exp 3, scaling | 1,800 | 30 generated circuits, two topology families, three mappers, ten seeds |
| Exp 4, ablations | 1,200 | Ten circuits, four configurations, 30 seeds and 656 evaluations per run |
| Exp 5, sensitivity | 350 | Five circuits, seven switch/restart settings and ten seeds |

All 5,630 mapping records report a passing structural check. The 2,670 eligible mappings report passing numerical checks over 319,680 basis inputs. Main Figure 10 uses the 2,460 eligible mappings in Exp 2–4. Main Table 13 also includes Exp 5. The journals retain one maximum numerical error per eligible mapping. One Exp 3 row retains the gate and layout information used to draw the example in main Figure 9. Full mapped circuits, individual basis-state errors and gate-level validation traces were not archived. The separate 54-qubit timing probe has four rows outside the formal run count.

`results/phase2/exp*/runs.jsonl` and their manifests preserve the historical bytes. `index/run-index.csv` and `index/verification-index.csv` give the journal path and line for each indexed record. The 85 passing development tests in `verification/historical_phase2_test_summary.json` come from the original campaign. The table and figure check above used the release entry points. Publication layouts, the literature comparison and the written method descriptions belong to the article. [Historical protocol and source correspondence](provenance/source-portability.csv)

## Run new experiments

Exp 1 and Exp 3 use the packaged generators. Exp 2, 4 and 5 also use the paper-side adapter and a separately supplied QCB internal V1 selection. An authorized tree must supply the 32 exact QPY files, the selection index and its two lists, seven reader modules and the QUEKO reference manifest. The default input check verifies those 43 files. It can check all 103 recorded input, preprocessing and notice files with `--all`. The upstream MQT Bench, QASMBench and QUEKO distributions identify source material. Reproducing the historical input bytes also requires the V1 preprocessing, serialization and selection used in the study.

Set `QCB_ROOT` to the authorized tree or place it at `external/QCB/`. Use `--synthetic-only` to initialize a separate run for Exp 1 and 3. The formal campaign used Windows 11, CPython 3.14.0, Qiskit 2.5.1 and 16 single-threaded workers. New runs write to `reruns/phase2/`. The frozen protocol, source hashes and job manifests identify the original execution. A release Git tag identifies the packaged materials. [Input sources and byte checks](docs/INPUTS.md) · [Commands, seeds and budgets](docs/RERUN.md)

## Citation, funding and rights

The paper lists Hao Jin, Pengxiang Han, Jincheng Shang, Hewen Bai and Hui Li, School of Computer and Information Engineering, Harbin University of Commerce. It acknowledges the Heilongjiang Provincial Natural Science Foundation of China (PL2026F004) and the Harbin University of Commerce Doctoral Research Support Plan (22BQ89). The citation file follows the reviewed author order. [Citation metadata](CITATION.cff) · [Study and funding metadata](metadata/study.json)

Pengxiang Han maintains the repository. The study credits Pengxiang Han and Hao Jin for software, investigation and formal analysis. [GitHub repository](https://github.com/760473216-glitch/SABO-COA-Quantum-Mapping)

| Material | Terms |
| --- | --- |
| Team-authored software, experiment configuration, table and figure scripts, and archived source listings | MIT. Copyright (c) 2026 Pengxiang Han. Retain applicable copyright and permission notices when redistributing. [Software license](LICENSE) |
| Team-owned measurements, derived statistics, verification records and documentation | Creative Commons Attribution 4.0 International. Credit the release, link the license and indicate changes. [Data and documentation license](LICENSE-DATA.md) |
| Upstream components, benchmark references and notices | The applicable upstream terms and attributions continue to apply, including where a table combines a project result with an externally supplied reference value. [Third-party terms](docs/THIRD_PARTY.md) |
