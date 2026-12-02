# Obtaining the experiment inputs

The stored results can be read without QCB. The original mapping protocol loaded 32 specific QPY assets from the internal `qcb-v1-internal` selection. There is no verified public distribution of that selection and its reader. Obtain an authorized copy from the QCB rights holder for an exact rerun. Preserve the original relative directory structure and file bytes. A fresh export from an upstream application may serialize differently.

## Connecting an authorized copy

1. From the candidate root, place the supplied tree at `external/QCB` or set `QCB_ROOT` to its existing location. Its immediate children include `selections`, `src`, `circuits`, and `manifests`. Keep this tree in a separate working area from the results. The mapper fingerprints the input checkout; including a large virtual environment in it adds I/O.
2. Use Python 3.11 or later for the following byte check. It reads only the 32 selected QPY files, three selection/index files, seven Python reader modules and one QUEKO reference manifest. With `--all` it checks all 103 retained input, preprocessing and notice files in the inventory. It prints the relative path of each mismatch. A mismatch requires recovering the expected bytes from an authorized source.

```powershell
$env:QCB_ROOT = (Resolve-Path './external/QCB').Path
python -B inputs/verify_qcb.py "$env:QCB_ROOT"
```

3. Follow the experiment commands in [RERUN.md](RERUN.md). The expected selection index SHA-256 is `b76c82ba3054ea957f09fa01e389aebe7327f8bb2c25942f2b69e66b0e03cae2`. The adapter checks the selection IDs, counts, sizes and hashes and verifies the QPY bytes before deserializing. The two mapping selections contain 26 core and six known-optimum circuits. The separate QCB checkout reference retained in the evidence was `f142972c91d90dfdbfd0927f9825cad2692b17dd`. This identifier refers only to the benchmark project.

## Inventories

| File under `inputs/` | Interpretation |
| --- | --- |
| `mapping-inputs.csv` | 71 distinct circuit IDs across Exp 2–5, with suite membership, job counts, widths, seeds, source/producer, selected asset and bound instruction-list digest. For 39 generated circuits the asset column is empty and the identity digest covers the generated bound gate sequence. |
| `exp2_pre_routing_inventory.csv` | The 32 primary circuits, with source instruction/free-parameter counts and pre-routing normalized 1Q/CX counts, total gates, depth, input/IR digests and tested topologies. Values are transcribed from saved run metadata; provenance and consistency checks are recorded in `index/exp2_pre_routing_inventory_provenance.json`. |
| `topology-index.csv` | All 17 topology labels, job counts by experiment, and constructors. The explicit QX5 control/target arcs, grids, heavy-hex subgraphs, Aspen-4 and Sycamore definitions are in `src/topologies.py`. QX5 is directed in Exp 2/5 and undirected in Exp 4. |
| `queko-reference-values.csv` | One record per reference instance with device, model ID, optimum added SWAP count, exact logical depth, and graph digest. |
| `qcb-files.csv` | Byte size, SHA-256, role and available upstream download URLs for each QCB evidence member under `circuits/`, `manifests/`, `selections/`, `sources/`, `src/`, and `third_party/`. The first column is relative to `QCB_ROOT`. |

The three historical CSVs retain evidence-member locators beginning with `benchmark/QCB/`. Replace that prefix with the authorized QCB root when locating files. The `source_revision` field can identify a QCB adapter or factory. The upstream pins below separately identify the original projects. Static comparison matched all 32 selected QPY hashes to their selection and mapping-input entries, all 71 job counts to the 5,630 mapping rows, all 17 topology totals by suite to those rows, and all six reference value sets to the saved QUEKO manifest. All 103 QCB inventory hashes matched both the evidence archive and corresponding local checkout files.

## Obtaining source material and reproducing the preprocessing

Use the pinned upstream raw URL in `qcb-files.csv` for each public QASMBench/QUEKO original. For example, these commands download the recorded QASMBench header into a new working directory and verify it before use. Equivalent raw downloads avoid changes to line endings. Keep the source notices with any copies. The public QASM and the upstream MQT wheel cover the original material; the exact V1 selectors, QPY files and readers still require the authorized QCB tree.

```powershell
$row = Import-Csv inputs/qcb-files.csv | Where-Object qcb_relative_path -Like '*/qelib1.inc'
$staging = New-Item -ItemType Directory -Path ("input-sources-" + [guid]::NewGuid())
$headerFile = Join-Path $staging 'qelib1.inc'
Invoke-WebRequest -Uri $row.upstream_raw_url -OutFile $headerFile
if ((Get-FileHash -Algorithm SHA256 $headerFile).Hash -ne $row.sha256) { throw 'Header digest mismatch' }
```

| Source | Original instances and preprocessing used in V1 |
| --- | --- |
| Controlled (12) | Internal factory `6510a12034875ec7a2d521b3b0eb3dd76c848e5c`. Widths 4, 6, 8, 10, 12, 16, two repetitions. Use RY or RY then RZ on every wire, linear directed CX entanglers and a final rotation layer. The QCB controlled recipe fixes each parameter slot and UUID. The standalone helper in the candidate uses independent UUIDs. Exact QPY checks require the archived factory outputs. |
| MQT Bench (9) | Obtain `mqt-bench==2.3.0` from the [publisher release](https://pypi.org/project/mqt-bench/2.3.0/). Wheel SHA-256 `90337047f042037e7f2e62221a8a77f3c41a974e0ac1b87238e53b6841b6a78e`, upstream commit `2cd3f3b08d5d8866595948fbce955e701e86a5df`. Generate GHZ, W state and graph state at 4, 8, 16 qubits using `get_benchmark_alg`, no random parameter assignment or mirrored circuit. Graph state uses degree 3, seed 17. QCB adapter `48736c71af1c1e1ef0c690765a32bcf98422d7fa` checks the gate prefix and bijective terminal readout, then removes its final all-qubit barrier and measurements into a separate zero-clbit gate-core view. Both QPY layers are indexed. MQT is needed for upstream generation only. |
| QASMBench (5) | At `357b942396d5c2b7cbc1c229c585a6ef5ccaebac`, take original adder_n4, basis_change_n3, qaoa_n6, ising_n10, ising_n26 and root qelib1.inc. Verify each hash. Inline the literal verified header at the sole include, then use Qiskit 2.5.1 `qasm2.loads` in strict mode with empty include path and empty custom instruction/classical definitions. QCB adapter `e66754a872c74c406db763b59a83a6d4c5b4dea2` strips only the checked terminal measurements and optional all-qubit barrier. Preserve ordered operands, phase, source gate definitions and parameters. The saved parsed and gate-core QPY digests are separate. |
| QUEKO BNTF (6) | At `2ee23a12aff894f1861d3d49eb14d09d9f9956bd`, obtain 16QBT TFL and 54QBT QSE, depths 05/15/45, serial 0, plus their metadata, solution CSVs and CONNECTION.py. QCB adapter `2c6f8ed384f9821a7671fac7e21c225847ec1577` accepts X/CX only, preserves logical order, uses standard Qiskit qelib semantics (strict parser, empty include/custom definitions), and writes a logical QPY. The physical witness belongs to the reference layer. The mapper receives the logical circuit and independently chosen target. |
| Generated layers (30) | `src/synthetic_benchmarks.py` uses 12 full-width layers, widths 8/12/16/20/24/30, density targets 20/35/50/65/80%, and seed `30000 + 100 * width + density_percent`. Gate-pair counts are apportioned across the layers. |
| Generated MaxCut (9) | The same module uses a connected cubic graph, initial graph seed `40000 + width`, widths 6/8/10/12/14. At width 6 use p=1, otherwise p=1 and p=2. Gamma = (0.41, 0.73) and beta = (0.29, 0.52). |
| RevLib | Zero formal circuit IDs and zero formal jobs. Leave the optional extra-QASM directory unset for the historical design. An independently obtained QASM for an extension needs its own provenance and permissions, and changes the design. |

All QPY producers recorded Qiskit 2.5.1 and QPY format 17. For each circuit the mapping harness binds free parameters in Qiskit's iteration order with NumPy seed 42, builds the frozen normalized instruction representation, and hashes its width, global phase and ordered gate names/operands/parameters. Circuit-generation and binding seeds are separate from the optimizer run seed. The stored hashes make discrepancies observable without changing frozen inputs.

The six QUEKO optima apply under `queko-fixed-dag-unit-gate-v1`. Preserve the original gates and per-wire dependencies, count one cycle for each X/CX, use undirected device edges, allow free initial placement and an unconstrained final layout. On each reference graph the optimum added SWAP count is zero; the exact reference depths are 5, 15 and 45. Compare depth to the matched instance and report absolute added SWAPs. The saved solution mapping is solely reference evidence.

## Scope of the primary circuit inventory

The primary pre-routing inventory records the input characteristics used for comparing methods on each circuit. Source instructions and free parameters are measured before binding/lowering, while normalized counts and ASAP depth refer to the common bound 1Q+CX representation. The records and their hashes can be inspected directly without obtaining QCB or executing a mapper. Exact re-execution still uses the authorized V1 tree described above.
