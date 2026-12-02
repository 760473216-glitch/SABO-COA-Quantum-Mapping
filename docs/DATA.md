# Stored measurements and table reconstruction

Each experiment directory under `results/phase2/` contains its original job manifest and line-delimited journal. Each line represents one completed run. The four mapping journals carry the verification outcomes in fields of those same lines. The counts below therefore overlap. The four single-process timing probe rows under `probe_54q/` are separate from the 7,130 formal runs.

| Suite | Formal runs | Tier 1 passed | Tier 2 eligible and passed | Basis inputs checked |
|---|---:|---:|---:|---:|
| Exp 1, continuous optimization | 1,500 | — | — | — |
| Exp 2, primary comparison | 2,280 | 2,280 | 1,440 | 133,760 |
| Exp 3, scaling | 1,800 | 1,800 | 300 | 76,800 |
| Exp 4, ablation | 1,200 | 1,200 | 720 | 84,480 |
| Exp 5, sensitivity | 350 | 350 | 210 | 24,640 |
| Total | 7,130 | 5,630 | 2,670 | 319,680 |

The `total` field in the historical `exp5/equivalence_summary.json` covers Exp 2–4, as specified by its `total_scope` field. That subset has 5,280 structural records and 2,460 numerical records covering 295,040 basis inputs. Add the Exp 5 suite once to obtain the all-suite total. The Exp 2–4 subset supplies the numerical-error figure. The largest recorded per-mapping maximum across Exp 2–5 is 4.165426082638614e-14.

## Pre-routing benchmark inventory

`inputs/exp2_pre_routing_inventory.csv` provides one row for each of the 32 primary benchmark circuits. `source_instruction_count` and `source_parameter_count` describe the source before parameter binding and 1Q+CX lowering. The `orig_1q`, `orig_cx`, `orig_gates` and `orig_depth` fields describe the common bound, normalized pre-routing representation. Input-byte and normalized-IR SHA-256 values, tested topologies and the journal locator accompany those fields.

These input characteristics were copied from the preserved Exp 2 run metadata. Exact duplicate comparison established that each circuit has the same values across its recorded methods, topologies and seeds; this operation did not recompute performance statistics. `index/exp2_pre_routing_inventory_provenance.json` records the original journal and CSV hashes, compared fields and field definitions. The inventory supplies the data for the supplementary pre-routing table.

## What was retained

* The journal records include job identity, methods, seeds, endpoints, timings and record/manifest SHA-256 values. Mapping rows also include the input and bound IR digests, initial and final layouts, resource counts, verification flags, basis count, simulator label and the maximum recorded error where applicable. Missing numerical checks on circuits wider than ten logical qubits have an explicit inapplicability flag and a null maximum.
* For up to eight logical qubits, the numerical check covered all computational basis inputs. For nine or ten, a mapping record covers 32 selected inputs. The journal records one maximum per eligible mapping. Individual basis-state errors and a gate-by-gate verification log were not archived. The structural pass flags record the checks performed during the historical execution.
* One predeclared row, `exp3|synthetic.layers12.q08.d50|grid-8|SABO-COA|0`, has a `figure_example` field with logical and mapped gate names and wire indices, the graph edges and both layouts. Those fields suffice to draw the representative circuit. The field omits gate angle values. The campaign did not retain complete compiled circuits, native traces, or gate-level logs for every job.
* The five journals, five job manifests, stored experiment summaries, timing overview, probe method records and historical table files were copied byte-for-byte. Their file digests matched the evidence-package SHA-256 list and the local project. A static parse checked each journal digest with its `record_sha256` field removed, the signed manifest binding on every row, each manifest digest, every planned job field, and one-to-one job coverage. It counted Tier 1 and Tier 2 outcomes, basis inputs and finite maxima from stored fields. The preparation did not execute a scientific test.

## Rebuild numerical tables

Use a fresh extraction and a Python environment with the recorded versions of NumPy, pandas and SciPy from the package's `requirements.txt`. This workflow reads the journals and six stored QUEKO target contexts. It requires neither benchmark files nor a configured QCB checkout. From the candidate root run

```shell
python tools/verify_candidate.py
python analysis/rebuild_tables.py
```

The default output is a new `rebuilt/tables/` directory. For another run, pass a different unused directory with `--out`. This entry point uses a single Python process. Its longest statistical step computes 5,000 paired bootstrap samples per eligible contrast. No runtime or RAM requirement was benchmarked for this new entry point.

| Numerical content in the paper | Reconstructed output beneath `rebuilt/tables/` |
|---|---|
| Exp 1 mean/SD, ranks, Friedman and post-hoc tests | `exp1/function_summary.csv`, `exp1/average_ranks.csv`, `exp1/omnibus.json`, `exp1/posthoc.csv` |
| Exp 2–4 method means and timing | `method_means.csv` weighted equally across circuits, averaging seeds within each topology first |
| Exp 2–4 paired comparisons | `expN_paired_statistics.csv`, filter `level=circuit` for main comparisons; `level=run` for the pooled paired rows; Exp 4 also has `level=within_circuit` |
| Exp 2 per-circuit and overall QUEKO gaps | `exp2_queko_by_circuit.csv`, `exp2_queko_means.csv` using stored optimal depths and extra-SWAP references joined by circuit/device |
| Exp 5 threshold sweep and aggregate changes | `sensitivity_summary.csv`, `exp5_sensitivity_means.csv`; pair by circuit and seed against the shared (8, 5) center |
| Exp 2–5 verification table | `equivalence_coverage.csv` including the Exp 2–4 subtotal and all-suite total |

For the single-process comparison in the Exp 2 timing caption, read `mapping_seconds` for SABO-COA in `results/phase2/probe_54q/methods.jsonl`. For the concurrent comparison, average the ten Exp 2 `mapping_seconds` values for the same method on `queko.bntf.q54.d45.qse.s00`.

The stored tables under `results/phase2/publication/tables/` include full-precision CSVs and formatted LaTeX fragments. Twelve of these fragments were compared directly with their counterparts in the R2 supplementary source archive and were byte-identical: the Exp 1 mean/SD and post-hoc tables, the structure-by-circuit, timing-by-circuit and run-statistics tables for each of Exp 2–4, and the Exp 4 within-circuit statistics. The table command rebuilds the numerical source tables and LaTeX fragments. The release exporter also rebuilds Supplementary Table S9 directly from all 2,280 Exp 2 rows, checking agreement among observations for each circuit. The two S7 panels retain the delivered spelling of Perm+Schedule. All 13 table fragments in S1–S9 matched the delivered supplementary source byte for byte on Windows. Main-text row selection, captions and manuscript typography are editorial material.

## Release analysis entry points

`analysis/rebuild_tables.py` is a new reader/exporter. It reads the journals from the release and writes only to a new output directory. The original Exp 1 statistic routine and the original `src/stats_analysis.py` implement the paired estimates and tests. `analysis/table_functions.py` contains the original table-formatting, aggregation, sensitivity, loss and coverage functions, with imports limited to their table dependencies. The QUEKO export reads the six frozen circuit/device reference tuples from the historical gap CSV and recomputes gaps using mapped counts in the journal. The original QUEKO reference-graph check took place during the historical campaign. The saved-data check rebuilt the statistics and figures from the recorded inputs. The external reference-graph check belongs to experiment execution.

## Correspondence to the paper

| Paper table | Source in the release |
| --- | --- |
| 1 and 2 | Literature comparison and method description in the paper. The implementation and protocol describe the algorithm. |
| 3 | The five job manifests, study design, recorded evaluation counts and suite summary. |
| 4 | Exp 1 ranks, omnibus test and all-function post-hoc rows. |
| 5 and 6 | Exp 2 entries in the method means and the separate serial timing probe. |
| 7 | Circuit-level rows in the Exp 2 paired statistics. |
| 8 | Per-circuit and overall QUEKO gaps. |
| 9 | Exp 3 method means and circuit-level paired statistics. |
| 10 and 11 | Exp 4 method means and circuit-level paired statistics. |
| 12 | Exp 5 sensitivity means relative to the shared centre. |
| 13 | Equivalence coverage, including the Exp 2–4 subtotal and Exp 2–5 total. |
| Appendix parameter table | Frozen protocol, algorithm defaults, suite-specific job parameters and configuration. |
| Supplementary S1–S9 | Thirteen LaTeX fragments written by the table command, including exp2_pre_routing_inventory.tex for S9. |

## Historical development tests

`verification/historical_phase2_test_summary.json` transcribes the retained Phase 2 development test report: 85 tests, zero failures, zero errors and zero skipped tests. It includes all 85 test-case attributes and identifies the original `results/phase2/pytest.xml` and its evidence archive by SHA-256. The machine hostname is omitted from this distribution summary. These test outcomes come from the historical development codebase. The saved-data reconstruction check is documented in the README.

The per-run algebraic/structural and numerical outcomes remain in the mapping journals and are summarized above. The historical unit/regression report and the run-level verification records therefore have explicitly identified sources and scopes.
