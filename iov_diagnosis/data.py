"""Stream original partitions and discard answers before evidence projection."""

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import zipfile

from .evidence import project_evidence


ROOT = Path(__file__).resolve().parents[1]
# Study partitions (SPLIT_PROTOCOL.md).
TRAIN_SPLIT, VALIDATION_SPLIT, TEST_SPLIT = "relay_train", "relay_validation", "relay_test"
SPLITS = {TRAIN_SPLIT: 6308, VALIDATION_SPLIT: 1322, TEST_SPLIT: 1370,
          "easy_test": 500, "hard_stress_test": 1000, "case_heldout_test": 500}
RELAY_SPLITS = SPLITS
DEVELOPMENT_SPLITS = (TRAIN_SPLIT, VALIDATION_SPLIT)
DEFAULT_ARCHIVE = ROOT / "artifacts/local/relay-data-v1/relay-split-v1.zip"
DEFAULT_TRAIN_SPLIT = TRAIN_SPLIT
DEFAULT_THRESHOLD = Path(os.environ.get("IOV_THRESHOLD_CONFIG") or ROOT / "artifacts/baseline/relay_validation/threshold_config.json")
DEFAULT_RF_DIR = Path(os.environ.get("IOV_RF_DIR") or ROOT / "artifacts/random_forest/relay_regularization")
# The IOV_* variables let the test suite use synthetic inputs; runs record the files they actually used.
DEFAULT_POLICY = Path(os.environ.get("IOV_DECISION_POLICY") or ROOT / "configs/decision_policy.json")


def member(split):
    return f"Monitoring-Dataset/{split}_sft.jsonl"


def check_study_archive(archive_path):
    """Refuse archives holding partitions other than the study partitions."""
    with zipfile.ZipFile(archive_path) as archive:
        names = {name for name in archive.namelist() if name.endswith(".jsonl")}
    unexpected = sorted(names - {member(split) for split in SPLITS})
    if unexpected:
        raise ValueError(f"Archive holds partitions outside the study partitions: {unexpected}")


def check_baselines(threshold_config=None, rf_config=None):
    """Fitted baselines must come from relay_train (fitting) and relay_validation (selection)."""
    if threshold_config is not None and threshold_config.get("selection_split") != VALIDATION_SPLIT:
        raise ValueError(f"Threshold config was selected on {threshold_config.get('selection_split')}; "
                         f"the study requires {VALIDATION_SPLIT}")
    if rf_config is not None and (rf_config.get("training_split"), rf_config.get("selection_split")) != (TRAIN_SPLIT, VALIDATION_SPLIT):
        raise ValueError(f"Random forest was fitted on {rf_config.get('training_split')}/{rf_config.get('selection_split')}; "
                         f"the study requires {TRAIN_SPLIT}/{VALIDATION_SPLIT}")


@dataclass(frozen=True)
class EvidenceCase:
    """Identity stays in this transport envelope, outside specialist tool outputs."""

    case_id: str | None
    split: str
    line_number: int
    status: str
    observations: dict = field(default_factory=dict)
    monitor_summary: dict = field(default_factory=dict)
    error: str | None = None


def parse_case(row, split, line_number, contract):
    case_id = None
    try:
        if not isinstance(row, dict):
            raise ValueError("Case record must be an object")
        case_id = row.get("sample_id")
        if not isinstance(case_id, str) or not case_id:
            case_id = None
            raise ValueError("Case requires a nonempty sample_id")
        messages = row.get("messages")
        if not isinstance(messages, list):
            raise ValueError("Case messages must be a list")
        users = [item for item in messages if isinstance(item, dict) and item.get("role") == "user"]
        if len(users) != 1 or not isinstance(users[0].get("content"), str):
            raise ValueError("Case requires exactly one JSON user telemetry message")
        payload = json.loads(users[0]["content"])
        if not isinstance(payload, dict):
            raise ValueError("User telemetry must be an object")
        observations, monitor_summary = project_evidence(payload, contract)
        status = "ready" if all(
            item["status"] == "available" for items in observations.values() for item in items
        ) else "partial"
        return EvidenceCase(case_id, split, line_number, status, observations, monitor_summary)
    except (ValueError, TypeError) as error:
        # Errors describe the malformed envelope, never quote excluded message content.
        message = "Malformed JSON telemetry" if isinstance(error, json.JSONDecodeError) else str(error)
        return EvidenceCase(case_id, split, line_number, "invalid_input", error=message)


def iter_cases(archive_path, split, contract_path=ROOT / "configs/evidence_contract.json"):
    if split not in SPLITS:
        raise ValueError(f"Unknown split: {split}")
    contract = json.loads(Path(contract_path).read_text(encoding="utf-8"))
    seen = set()
    with zipfile.ZipFile(archive_path) as archive:
        if member(split) not in archive.namelist():
            raise ValueError(f"Split {split} is not in this archive")
        with archive.open(member(split)) as source:
            for line_number, line in enumerate(source, 1):
                try:
                    row = json.loads(line)
                except (ValueError, UnicodeDecodeError):
                    yield EvidenceCase(None, split, line_number, "invalid_input", error="Malformed JSON record")
                    continue
                case = parse_case(row, split, line_number, contract)
                if case.case_id is not None:
                    if case.case_id in seen:
                        case = EvidenceCase(case.case_id, split, line_number, "invalid_input", error="Duplicate sample_id")
                    seen.add(case.case_id)
                yield case


def load_case(archive_path, split, case_id):
    selected = None
    for case in iter_cases(archive_path, split):
        if case.case_id == case_id:
            if selected is not None:
                raise ValueError("Requested sample_id occurs more than once in the split")
            selected = case
    if selected is None:
        raise ValueError("Requested case was not found in the selected split")
    return selected
