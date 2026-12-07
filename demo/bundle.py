"""Load and verify a replay bundle written by scripts/demo_export_bundle.py."""

import hashlib
import json
from pathlib import Path

BUNDLE_SCHEMA = "iov_demo_bundle_v1"
TASKS = ("link", "congestion", "mobility", "witness", "single_agent")


class BundleError(ValueError):
    pass


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


class Bundle:
    """Everything the demo replays, keyed by case_id. Contains no labels."""

    def __init__(self, root):
        self.root = Path(root)
        manifest_path = self.root / "bundle_manifest.json"
        if not manifest_path.exists():
            raise BundleError(f"No bundle_manifest.json in {self.root}")
        self.manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if self.manifest.get("schema") != BUNDLE_SCHEMA:
            raise BundleError(f"Unsupported bundle schema {self.manifest.get('schema')!r}")
        self.verify_hashes()

        self.split = self.manifest["split"]
        self.seed = int(self.manifest["seed"])
        self.synthetic = bool(self.manifest.get("synthetic", False))
        self.masks = [int(m) for m in self.manifest["masks_available"]]
        self.e4_case_ids = list(self.manifest.get("e4_case_ids", []))

        self.thresholds = json.loads((self.root / "thresholds.json").read_text(encoding="utf-8"))
        e5_path = self.root / "e5_thresholds.json"
        self.e5_thresholds = json.loads(e5_path.read_text(encoding="utf-8")) if e5_path.exists() else None
        self.arbiters = json.loads((self.root / "arbiters.json").read_text(encoding="utf-8"))

        self.probs = {}
        self.prompt_tokens = {}
        self.outputs = {}
        for pct in self.masks:
            self.probs[pct], self.prompt_tokens[pct] = {}, {}
            for task in TASKS:
                rows = _read_jsonl(self.root / f"mask_{pct}" / f"probs_{task}.jsonl")
                self.probs[pct][task] = {row["case_id"]: row["probs"] for row in rows}
                self.prompt_tokens[pct][task] = {row["case_id"]: row.get("prompt_tokens") for row in rows}
            self.outputs[pct] = {row["case_id"]: row for row in _read_jsonl(self.root / f"system_outputs_mask_{pct}.jsonl")}

        self.generations = {}
        self.templated = {}
        for task in TASKS:
            path = self.root / f"gen_check_{task}.jsonl"
            self.generations[task] = {row["case_id"]: row for row in _read_jsonl(path)} if path.exists() else {}
            path = self.root / f"prompts_e4_{task}.jsonl"
            self.templated[task] = {row["case_id"]: row["templated_prompt"] for row in _read_jsonl(path)} if path.exists() else {}

        self.case_ids = list(self.outputs[0].keys())

    def verify_hashes(self):
        files = self.manifest.get("files", {})
        if not files:
            raise BundleError("Bundle manifest lists no files")
        on_disk = {p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.is_file()}
        on_disk.discard("bundle_manifest.json")
        extra = on_disk - set(files)
        if extra:
            raise BundleError(f"Files not listed in the bundle manifest: {sorted(extra)[:5]}")
        for rel, expected in files.items():
            path = self.root / rel
            if not path.exists():
                raise BundleError(f"Bundle file missing: {rel}")
            if sha256_file(path) != expected:
                raise BundleError(f"Hash mismatch for bundle file {rel}")
        return True
