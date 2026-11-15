"""Audit supplied partitions without extracting, rewriting or repartitioning data."""

import argparse
from collections import Counter, defaultdict
import hashlib
from itertools import combinations
import json
from pathlib import Path
import sys
import zipfile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from iov_diagnosis.data import SPLITS
from iov_diagnosis.validation import validate_numeric


def values_at(value, path):
    """Return actual occurrences. An absent field has no occurrences."""
    values = [value]
    for segment in path.split("."):
        array = segment.endswith("[]")
        key = segment.removesuffix("[]")
        found = [item[key] for item in values if isinstance(item, dict) and key in item]
        values = [entry for items in found if isinstance(items, list) for entry in items] if array else found
    return values


def inventory(value, path="", result=None):
    """Track schema occurrences, including nulls and empty arrays."""
    if result is None:
        result = defaultdict(Counter)
    if isinstance(value, dict):
        for key, item in value.items():
            inventory(item, f"{path}.{key}" if path else key, result)
    elif isinstance(value, list):
        result[path]["list"] += 1
        if not value:
            result[path]["empty_list"] += 1
        for item in value:
            inventory(item, path + "[]", result)
    else:
        result[path][type(value).__name__] += 1
    return result


def validate_evidence(payload, contract, availability):
    window = payload["window"]
    start, end, duration = (window[key] for key in ("start_s", "end_s", "duration_s"))
    if any(type(value) is not int for value in (start, end, duration)):
        raise ValueError("Window timestamps and duration must be integers")
    if end - start != duration or duration <= 0:
        raise ValueError("Window bounds disagree with duration")
    for rule in contract["fields"]:
        found = values_at(payload, rule["path"])
        states = availability[rule["path"]]
        if not found:
            states["records_without_occurrences"] += 1
        for value in found:
            states["occurrences"] += 1
            if value is None:
                states["null_occurrences"] += 1
            elif rule["kind"] == "series":
                if not isinstance(value, list):
                    raise ValueError(f"{rule['path']} must be a list")
                if not value:
                    states["empty_occurrences"] += 1
                previous = start
                for sample in value:
                    timestamp = sample["t_s"]
                    if type(timestamp) is not int or not previous <= timestamp <= end:
                        raise ValueError(f"Unsorted or out-of-window sample in {rule['path']}")
                    validate_numeric(sample["value"], {**rule, "kind": "number"})
                    previous = timestamp
            else:
                validate_numeric(value, rule)


def audit_split(archive, name, expected_count, contract, mapping):
    member = f"Monitoring-Dataset/{name}_sft.jsonl"
    raw_hash = hashlib.sha256()
    ids = []
    groups = {key: set() for key in ("sample", "relay", "session", "scenario", "telemetry")}
    counts, labels, diagnoses = Counter(), Counter(), Counter()
    availability, schema = defaultdict(Counter), defaultdict(Counter)
    errors = []
    with archive.open(member) as source:
        for number, line in enumerate(source, 1):
            raw_hash.update(line)
            counts["rows"] += 1
            try:
                row = json.loads(line)
                case_id = row["sample_id"]
                if not isinstance(case_id, str) or not case_id:
                    raise ValueError("Case ID must be a nonempty string")
                ids.append(case_id)
                groups["sample"].add(case_id)
                users = [message for message in row["messages"] if message["role"] == "user"]
                if len(users) != 1:
                    raise ValueError("Expected exactly one user telemetry message")
                payload = json.loads(users[0]["content"])
                for key in ("session_id", "monitored_node"):
                    if not isinstance(payload[key], str) or not payload[key]:
                        raise ValueError(f"Missing or invalid {key}")
                behavior = row["ground_truth"]["true_behavior"]
                diagnoses[mapping[behavior]] += 1
                labels[behavior] += 1
                groups["relay"].add(payload["monitored_node"])
                groups["session"].add(payload["session_id"])
                groups["scenario"].add(row["metadata"]["generation_case"])
                telemetry = {key: payload[key] for key in ("window", "raw_sources")}
                groups["telemetry"].add(hashlib.sha256(
                    json.dumps(telemetry, sort_keys=True, separators=(",", ":")).encode()
                ).hexdigest())
                for path, types in inventory(payload).items():
                    schema[path].update(types)
                validate_evidence(payload, contract, availability)
                reports = payload["raw_sources"]["other_watchdog_query"]["watchdog_reports"]
                counts["empty_neighbor_report_windows"] += int(not reports)
                local = payload["raw_sources"]["watchdog_direct_observation"]
                counts["zero_local_received_windows"] += int(local["packets_overheard_received"] == 0)
                counts["local_forwarded_exceeds_received_windows"] += int(
                    local["packets_overheard_forwarded"] > local["packets_overheard_received"]
                )
                monitor_ids = [item["watchdog_id"] for item in reports]
                counts["duplicate_monitor_id_windows"] += int(len(monitor_ids) != len(set(monitor_ids)))
            except (ValueError, TypeError, KeyError) as error:
                counts["invalid_rows"] += 1
                if len(errors) < 20:
                    errors.append({"line": number, "error": str(error)})
    counts.setdefault("invalid_rows", 0)
    duplicate_ids = len(ids) - len(groups["sample"])
    result = {
        "member": member,
        "sha256": raw_hash.hexdigest(),
        "bytes": archive.getinfo(member).file_size,
        "expected_rows": expected_count,
        "counts": dict(counts),
        "duplicate_sample_ids": duplicate_ids,
        "ordered_sample_ids_sha256": hashlib.sha256("\n".join(ids).encode()).hexdigest(),
        "unique_groups": {key: len(value) for key, value in groups.items()},
        "detailed_label_counts": dict(sorted(labels.items())),
        "diagnosis_counts": dict(sorted(diagnoses.items())),
        "evidence_availability": dict(availability),
        "payload_field_inventory": dict(sorted(schema.items())),
        "error_examples": errors,
    }
    result["status"] = "passed" if (
        counts["rows"] == expected_count and not counts["invalid_rows"] and not duplicate_ids
    ) else "failed"
    return result, groups


def write_summary(manifest, destination):
    lines = [
        "# Supplied dataset audit", "",
        "Generated by scripts/audit_dataset.py. The archive is read without modifying its partitions.", "",
        f"**Audit status:** {manifest['status']}. **Total windows:** {manifest['total_rows']:,}.", "",
        "| Split | Windows | Benign | Malicious | Insufficient evidence | Invalid rows |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name in SPLITS:
        item = manifest["splits"][name]
        labels = item["diagnosis_counts"]
        lines.append(f"| {name} | {item['counts']['rows']} | {labels.get('benign', 0)} | "
                     f"{labels.get('malicious', 0)} | {labels.get('insufficient_evidence', 0)} | "
                     f"{item['counts']['invalid_rows']} |")
    lines.extend([
        "", "## Shared identifiers and exact telemetry", "",
        "Telemetry fingerprints cover window and raw_sources with sorted JSON keys. "
        "Identifier overlap describes shared strings; it does not establish that sessions are globally unique. "
        "These counts leave split membership intact.", "",
        "| Left | Right | Case IDs | Relay IDs | Session IDs | Exact telemetry |",
        "|---|---|---:|---:|---:|---:|",
    ])
    for item in manifest["pairwise_overlap_counts"]:
        lines.append(f"| {item['left']} | {item['right']} | {item['sample']} | {item['relay']} | "
                     f"{item['session']} | {item['telemetry']} |")
    lines.extend(["", "## Missing and null evidence", "",
                  "| Split | Windows without neighbor reports | Explicit null scalar or series fields |",
                  "|---|---:|---:|"])
    for name in SPLITS:
        item = manifest["splits"][name]
        nulls = sum(value.get("null_occurrences", 0) for value in item["evidence_availability"].values())
        lines.append(f"| {name} | {item['counts']['empty_neighbor_report_windows']} | {nulls} |")
    lines.extend(["", "## Held-out scenario types absent from training", ""])
    lines.extend(f"- {scenario}" for scenario in manifest["heldout_scenarios_absent_from_training"])
    lines.extend([
        "", "The machine-readable dataset_manifest.json contains member hashes, ordered-ID hashes, "
        "schema inventories, label counts, evidence availability and validation errors. "
        "Label and scenario information is for audit/scoring use. The evidence contract was selected "
        "from the training schema. This audit measures no diagnosis performance.", "",
    ])
    destination.write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ROOT / "Monitoring-Dataset 2.zip")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts/data")
    args = parser.parse_args()
    contract_path = ROOT / "configs/evidence_contract.json"
    mapping_path = ROOT / "configs/label_mapping.json"
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    mapping = json.loads(mapping_path.read_text(encoding="utf-8"))["mapping"]
    with args.archive.open("rb") as archive_source:
        archive_hash = hashlib.file_digest(archive_source, "sha256").hexdigest()
    manifest = {
        "audit_version": 1,
        "archive": args.archive.name,
        "archive_sha256": archive_hash,
        "evidence_contract_sha256": hashlib.sha256(contract_path.read_bytes()).hexdigest(),
        "label_mapping_sha256": hashlib.sha256(mapping_path.read_bytes()).hexdigest(),
        "partitions_preserved": True,
        "purpose": "Structural audit and scoring-label inventory; no feature tuning or test scoring.",
        "splits": {},
        "pairwise_overlap_counts": [],
    }
    groups = {}
    with zipfile.ZipFile(args.archive) as archive:
        for name, count in SPLITS.items():
            manifest["splits"][name], groups[name] = audit_split(archive, name, count, contract, mapping)
    for left, right in combinations(SPLITS, 2):
        manifest["pairwise_overlap_counts"].append({
            "left": left, "right": right,
            **{key: len(groups[left][key] & groups[right][key]) for key in groups[left]},
        })
    manifest["heldout_scenarios_absent_from_training"] = sorted(
        groups["case_heldout_test"]["scenario"] - groups["medium_train"]["scenario"]
    )
    manifest["total_rows"] = sum(item["counts"]["rows"] for item in manifest["splits"].values())
    manifest["status"] = "passed" if all(
        item["status"] == "passed" for item in manifest["splits"].values()
    ) else "failed"
    args.output_dir.mkdir(parents=True, exist_ok=True)
    output = args.output_dir / "dataset_manifest.json"
    output.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_summary(manifest, args.output_dir / "DATA_AUDIT.md")
    for name, result in manifest["splits"].items():
        print(f"{name}: {result['counts']['rows']} rows, {result['status']}")
    print(f"Saved {output}")
    return 0 if manifest["status"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
