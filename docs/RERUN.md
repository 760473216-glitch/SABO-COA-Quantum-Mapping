# Re-executing the study

The commands below start new computation. To use the measurements that already exist, follow the data-rebuild commands in the root README. The release check rebuilt tables and figures from saved measurements. The commands below describe a new execution of the original experimental design.

## Environment and inputs

The formal campaign used Windows 11 build 26300 (AMD64), an AMD Ryzen 9 9955HX3D with 16 cores and 32 logical CPUs, CPython 3.14.0, Qiskit 2.5.1, NumPy 2.5.3, SciPy 1.18.1, NetworkX 3.7, pandas 3.1.1 and Matplotlib 3.11.2. The archived requirements file pins 24 packages. Install those versions from an authorized package index or compatible local wheels. The Qiskit wrapper calls the installed SABRE passes. Exact original compiler provenance and run-time binary hashes were not retained. The five R2 figure replacements have their own environment instructions in `docs/FIGURES.md`.

All five suites ran on CPU. The scheduler submitted 16 worker processes with one OpenBLAS, OpenMP and Rayon thread each, and Qiskit parallel execution disabled. The five suites took 953 s from first submission to final result on the recorded machine. Scheduler active times by suite were 5.1, 318.5, 400.3, 138.8 and 73.1 s. Shared-host load and worker count affect timing. The separate serial 54-qubit probe measured 86.05 s for SABO-COA and 91.6 MiB peak working set through mapper return in that child process. Whole-campaign peak RAM was not recorded. The five original journals occupy 9,861,619 bytes together. Allow additional space for the Python installation, inputs, manifests, tables and process checkpoints. A smaller machine can use 1–16 workers per suite with the same job definitions. No QPU access is required.

For a full rerun, obtain an authorized copy of the exact QCB internal V1 inputs **and readers**. The adapter needs the checkout's `src/quantum_compilation_benchmarks`, `selections/index-v1.json`, the selected QPY assets, and the QUEKO reference manifest for post-hoc calculations. The expected selection-index SHA-256 is `b76c82ba3054ea957f09fa01e389aebe7327f8bb2c25942f2b69e66b0e03cae2`. The reader verifies each selection and QPY before deserialization. Place the checkout in `external/QCB` under the extracted candidate or set `QCB_ROOT` to a locally authorized checkout. Public upstream circuit distributions alone do not provide this selection, serialization and reader layout. Keep that checkout separate from the output directory. The input inventory explains source versions and access constraints.

## Full campaign on Windows

Open PowerShell in a fresh extraction of the candidate with CPython 3.14.0 available as `python`. The original project launcher creates a local virtual environment and sets the thread limits, temporary directory and bytecode policy. The following example assumes the checkout is in `external/QCB`. For a checkout elsewhere, change the argument to `Resolve-Path`.

```powershell
$env:QCB_ROOT = (Resolve-Path -LiteralPath '.\external\QCB').Path
& .\scripts\local.ps1 -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
& .\scripts\local.ps1 -m scripts.phase2_guard start
if ($LASTEXITCODE -ne 0) { throw 'Candidate initialization failed' }
$workers = 16
foreach ($suite in @('run_exp1_continuous', 'run_exp2_primary', 'run_exp3_scalability',
                      'run_exp4_ablation', 'run_exp5_sensitivity_and_equiv')) {
    & .\scripts\local.ps1 -m "scripts.$suite" --workers $workers
    if ($LASTEXITCODE -ne 0) { throw "Suite failed: $suite" }
}
& .\scripts\local.ps1 -m scripts.phase2_validation
if ($LASTEXITCODE -ne 0) { throw 'Post-hoc checks failed' }
& .\scripts\local.ps1 -m scripts.phase2_guard finish
if ($LASTEXITCODE -ne 0) { throw 'Checkout comparison failed' }
```

New manifests and measurements go to `reruns/phase2/exp1` through `exp5`. The batch runner records the candidate source fingerprint, verifies journal checksums and resumes completed jobs only for a matching manifest. After interruption, use the same extraction, checkout, environment and command sequence. Begin an independent repetition from a fresh extraction. Retained `results/phase2/exp*/runs.jsonl` files are inputs to the separate analysis workflow. Use the default Exp 2 call shown above. The historical design contains zero optional RevLib files.

Exp 1 and Exp 3 can run solely from the supplied generators. In a separate fresh extraction, install the requirements, initialize with `scripts.phase2_guard start --synthetic-only`, run just the two suite modules, then finish. These commands assume the same PowerShell launcher and environment setup.

```powershell
& .\scripts\local.ps1 -m scripts.phase2_guard start --synthetic-only
if ($LASTEXITCODE -ne 0) { throw 'Initialization failed' }
& .\scripts\local.ps1 -m scripts.run_exp1_continuous --workers 16
if ($LASTEXITCODE -ne 0) { throw 'Exp 1 failed' }
& .\scripts\local.ps1 -m scripts.run_exp3_scalability --workers 16
if ($LASTEXITCODE -ne 0) { throw 'Exp 3 failed' }
& .\scripts\local.ps1 -m scripts.phase2_guard finish
```

## Experimental units and budgets

| Suite | Formal jobs | Design and per-run budget |
| --- | ---: | --- |
| Exp 1 | 1,500 | 10 continuous functions × 5 optimizers × 30 seeds. Dimension 30, population 30, 500 iterations, **15,030 function evaluations** per method per seed including initialization. |
| Exp 2 | 2,280 | 32 V1 circuits, 57 circuit–device combinations × 4 methods × 10 seeds. SABO-COA uses population 20, 40 generations, **820** candidate-route evaluations. |
| Exp 3 | 1,800 | 6 widths × 5 density settings × 2 topology families × 3 methods × 10 seeds. The three methods are A*, SABRE and SABO-COA (820 evaluations). |
| Exp 4 | 1,200 | 10 circuits × 4 internal ablations × 30 seeds on undirected QX5. All use common AHP weights, population 16 and 40 generations, **16 + 16 × 40 = 656** evaluations each. |
| Exp 5 | 350 | 5 circuits × 7 switch/restart settings × 10 seeds. The two sweeps share the (8,5) centre. Each run uses 820 evaluations. |

Ref-Greedy routes from the identity layout in original gate order along deterministic shortest paths. A* uses the same starting layout, four upcoming CXs and a cap of 512 node expansions per blocked gate on devices below 20 sites, or 64 on larger devices, with a shortest-path fallback. Qiskit SABRE uses `SabreLayout(layout_trials=5, swap_trials=5, max_iterations=4, skip_routing=True)`, then ancilla allocation, enlargement, layout application and `SabreSwap(heuristic="decay", trials=5)`. Both passes use the run seed. These three external comparators retain their own work units. Their `objective_evaluations` field is null. All four internal Exp 4 configurations charge one evaluation per candidate routing call, including initialization and charged refinement/restart proposals.

The algorithm seed is 42 + zero-based run ID. The scheduler shuffles jobs with seed 20261127. Exp 1 spawns initialization, search and observation-noise streams from the run seed. Circuit binding always uses 42 independently of the run seed. Exp 3 fixes each circuit seed to 30000 + 100 × width + density percentage. The Exp 4 synthetic MaxCut graph seed starts at 40000 + width. Tier 2 uses all basis states through 8 logical qubits and 32 distinct basis states at 9–10 qubits with seed 42. A successful run requires a maximum complex-state L2 error strictly below 1e-12. Larger mappings receive Tier 1 checks. Refer to each retained manifest for individual job IDs, seeds and parameters.

## Historical identity and candidate changes

The original frozen mapper archive has SHA-256 `8abddc854675bf978e8b6a33f29b0d8c45b8052ce7e9d4b29519810c21e84441`. The 11 member hashes are in `results/protocol_summary.json`, whose SHA-256 is `935f13f69134c9c357320529ea1982f60c457096a47a7226c1c6ae76bdb90e62`. The original archive remains in private preservation because two members embed historical user paths. The mapper has no verifiable Git commit. The QCB commit identifies an external input project.

`provenance/source-portability.csv` records the original and candidate hash for each distributed run-related file, its place in the freeze or execution manifests and its exact disposition. Candidate preparation compared the frozen archive members, the working files, the evidence package member checksums and all 24 execution-source entries across the five formal manifests. The optimizer, circuit IR, router, equivalence checks, all baseline implementations, input generators and topology definitions have their archived bytes.

| Candidate change | Scope |
| --- | --- |
| `src/benchmark_adapter.py`, `config/default_config.yaml` | The historical user directory becomes the `external/QCB` fallback. The adapter honors `QCB_ROOT`. The configuration retains the original numerical settings. The formal suite manifests and job factories define suite-specific parameters. |
| `scripts/phase2_guard.py` | The candidate verifies its own source index and original protocol digest, then records its own start/finish environment and input-tree digest. It compares the supplied checkout to its own starting state. The original launch required a private freeze, a completed serial 54-qubit probe and the historical checkout count. The portable guard records filesystem metadata on the machine running the experiments. Synthetic-only starts cover Exp 1/3 and skip the external checkout. |
| `scripts/batch.py` | The original pool, job ordering, budgets and checkpoint logic remain. Each new manifest also identifies the candidate source list. A synthetic-only start accepts Exp 1/3. The guard directs journal writes to the rerun directory. |
| `scripts/run_exp1_continuous.py`, `scripts/phase2_validation.py` | Summary tables and post-hoc checks write under `reruns/phase2`. |
| Historical launcher and smoke source | `scripts/local.ps1` is the unchanged environment launcher. The frozen smoke driver is retained as archival text. The PowerShell sequence above replaces the combined historical entry that also invoked legacy figures, publication audits and development tests. |

The per-run verification fields are the retained evidence. Complete mapped circuit files, full gate traces and per-basis error vectors were not archived for every run. The Exp 3 example embeds a limited diagram in one journal row.
