"""Read QCB internal V1 via the verified-QPY recipe in its internal user guide."""

from __future__ import annotations

import copy
import hashlib
import importlib
import io
import json
import os
import stat
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from qiskit import QuantumCircuit, qpy
from qiskit.circuit import Parameter

DEFAULT_ROOT = Path(os.environ.get("QCB_ROOT") or Path(__file__).resolve().parents[1] / "external" / "QCB")
INDEX_SHA256 = "b76c82ba3054ea957f09fa01e389aebe7327f8bb2c25942f2b69e66b0e03cae2"
CORE = "mapping_core_v1"
KNOWN_OPTIMUM = "mapping_known_optimum_v1"
READ_INTERFACES = (
    "quantum_compilation_benchmarks.selections.loads_selection",
    "quantum_compilation_benchmarks.serialization.record_from_dict",
    "quantum_compilation_benchmarks.integrity.verify_raw_asset_file",
    "qiskit.qpy.load",
)


def snapshot_checkout(root: Path = DEFAULT_ROOT) -> dict:
    """Fingerprint every directory, link and file, including every upstream venv and Git."""
    root = Path(root).resolve(strict=True)
    records = {}
    files = []

    def metadata(info):
        return (info.st_mode, info.st_size, info.st_mtime_ns, info.st_ino,
                getattr(info, "st_file_attributes", 0), getattr(info, "st_reparse_tag", 0))

    def fingerprint_file(item):
        key, path = item
        with open(path, "rb") as stream:
            # Windows DirEntry.stat() may have a zero inode. Use the open file
            # handle for the actual identity and metadata without reopening it.
            info = os.fstat(stream.fileno())
            if info.st_size <= 1024 * 1024:
                digest = hashlib.sha256(stream.read())
            else:
                digest = hashlib.sha256()
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(block)
        return key, (*metadata(info), digest.digest())

    directories = [(Path("."), str(root))]
    while directories:
        relative, directory = directories.pop()
        records[relative] = metadata(os.lstat(directory))
        with os.scandir(directory) as entries:
            for entry in entries:
                info = entry.stat(follow_symlinks=False)
                key = relative / entry.name
                # The name-surrogate bit covers both Windows directory junctions
                # and symbolic links. Fingerprint the link itself, never its target.
                if stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0) & 0x20000000:
                    records[key] = (*metadata(os.lstat(entry.path)), os.readlink(entry.path))
                elif stat.S_ISDIR(info.st_mode):
                    directories.append((key, entry.path))
                elif stat.S_ISREG(info.st_mode):
                    files.append((key, entry.path))
                else:
                    records[key] = metadata(os.lstat(entry.path))
    with ThreadPoolExecutor(max_workers=8) as readers:
        records.update(readers.map(fingerprint_file, files))
    return records


def _import_readers(root: Path):
    # The environment variable protects child processes; the runtime flag applies
    # immediately, including when this adapter is used from an existing notebook.
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    sys.dont_write_bytecode = True
    src = root / "src"
    package_dir = src / "quantum_compilation_benchmarks"
    if not (package_dir / "__init__.py").is_file():
        raise ValueError(f"No benchmark package under {src}")
    src_path = str(src)
    sys.path.insert(0, src_path)
    try:
        readers = []
        for qualified_name in READ_INTERFACES[:-1]:
            module_name, _, name = qualified_name.rpartition(".")
            module = importlib.import_module(module_name)
            if Path(module.__file__).resolve().parent != package_dir.resolve():
                raise ImportError(f"{module_name} was imported from a different checkout")
            readers.append(getattr(module, name))
    finally:
        sys.path.remove(src_path)
    return readers


class BenchmarkAdapter:
    """Expose selected logical circuits; optimizer inputs contain no QUEKO solutions."""

    def __init__(self, root: str | Path | None = None):
        self.root = Path(root or os.environ.get("QCB_ROOT", DEFAULT_ROOT)).resolve(strict=True)
        self._loads_selection, self._record, self._verify = _import_readers(self.root)
        index_bytes = self._inside("selections/index-v1.json").read_bytes()
        if hashlib.sha256(index_bytes).hexdigest() != INDEX_SHA256:
            raise ValueError("QCB selection index does not match frozen internal V1")
        index = json.loads(index_bytes)
        self._index = {s["selection_id"]: s for s in index["selections"]}
        self._selections = {}

    def _inside(self, locator: str) -> Path:
        path = (self.root / locator).resolve(strict=True)
        if not path.is_relative_to(self.root):
            raise ValueError(f"QCB path escapes its checkout: {locator}")
        return path

    def _verified_bytes(self, locator: str, size: int, digest: str) -> bytes:
        data = self._inside(locator).read_bytes()
        if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Size or SHA-256 mismatch: {locator}")
        return data

    def _selection(self, selection_id: str) -> dict:
        if selection_id not in self._selections:
            rec = self._index[selection_id]
            data = self._verified_bytes(rec["path"], rec["size_bytes"], rec["sha256"])
            selection = self._loads_selection(data)
            if (selection["selection_id"] != selection_id
                    or len(selection["entries"]) != rec["member_count"]):
                raise ValueError(f"Selection disagrees with V1 index: {selection_id}")
            self._selections[selection_id] = {r["benchmark_id"]: r for r in selection["entries"]}
        return self._selections[selection_id]

    def ids(self, selection_id: str = CORE) -> tuple[str, ...]:
        return tuple(self._selection(selection_id))

    def _entry(self, benchmark_id: str) -> dict:
        subset = KNOWN_OPTIMUM if benchmark_id.startswith("queko.") else CORE
        return self._selection(subset)[benchmark_id]

    def asset_hash(self, benchmark_id: str) -> str:
        return self._entry(benchmark_id)["raw_asset"]["raw_sha256"]

    def load(self, benchmark_id: str) -> QuantumCircuit:
        record = self._record(self._entry(benchmark_id)["raw_asset"])
        path = self._inside(record.asset_locator)
        if not self._verify(record, path).matches:
            raise ValueError(f"QCB byte verification failed for {benchmark_id}")
        # Pin the exact bytes passed to the deserializer as well as the file.
        data = self._verified_bytes(record.asset_locator, record.size_bytes, record.raw_sha256)
        circuits = qpy.load(io.BytesIO(data))
        if len(circuits) != 1 or not isinstance(circuits[0], QuantumCircuit):
            raise ValueError(f"Expected one QuantumCircuit in {benchmark_id}")
        return copy.deepcopy(circuits[0])

    def reference_context(self, benchmark_id: str) -> dict | None:
        """Post-hoc reporting only. Read optima and graph, omit the solution layout."""
        context = self._entry(benchmark_id)["reference_context"]
        if context is None:
            return None
        ref = context["reference_manifest"]
        manifest = json.loads(self._verified_bytes(ref["path"], ref["size_bytes"], ref["sha256"]))
        entry = next(e for e in manifest["entries"] if e["benchmark_id"] == benchmark_id)
        evidence = entry["reference"]
        graph = next(g for g in manifest["architectures"]
                     if g["graph_sha256"] == context["architecture_sha256"])
        return {
            "reference_model_id": evidence["reference_model_id"],
            "additional_swaps_optimum": evidence["additional_swaps_optimum"],
            "exact_optimal_depth": evidence["exact_optimal_depth"],
            "architecture": graph["selector"],
            "reference_edges": tuple(tuple(edge) for edge in graph["edges"]),
        }


def generate_controlled(family: str, n_qubits: int) -> QuantumCircuit:
    """Standalone V1 recipe counterpart with independent deterministic parameter IDs."""
    blocks = {"efficient_su2_ryrz": ("ry", "rz"), "real_amplitudes": ("ry",)}
    if family not in blocks or type(n_qubits) is not int or n_qubits < 2:
        raise ValueError("Expected a Controlled V1 family and at least two qubits")
    circuit = QuantumCircuit(n_qubits, name=f"{family}_{n_qubits}_r2")
    slot = 0
    for layer in range(3):
        for axis in blocks[family]:
            for qubit in range(n_qubits):
                key = f"urn:sabo-coa:{family}:{n_qubits}:r2:{slot}"
                angle = Parameter(f"theta_{slot:06d}", uuid=uuid.uuid5(uuid.NAMESPACE_URL, key))
                getattr(circuit, axis)(angle, qubit)
                slot += 1
        if layer < 2:
            for qubit in range(n_qubits - 1):
                circuit.cx(qubit, qubit + 1)
    return circuit
