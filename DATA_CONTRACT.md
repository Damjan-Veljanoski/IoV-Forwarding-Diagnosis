# Dataset and evidence contract

Updated under T23 on 14 November 2026 for the report revised 29 October 2026. The user's supplied six partitions govern every run. [The audit summary](artifacts/data/DATA_AUDIT.md) and [machine-readable manifest](artifacts/data/dataset_manifest.json) record their actual membership hashes, counts, schemas and overlap. T13 freezes the final development-selected features and thresholds.

## Evidence selection

[configs/evidence_contract.json](configs/evidence_contract.json) defines 18 explicitly permitted paths with role, type, units and provenance. The path root is the parsed JSON inside the row's user message. The initial selection follows the training schema and the four proposed roles.

| Evidence | Permitted role | Units | Provenance |
|---|---|---|---|
| Window duration | All | seconds | Window metadata |
| Local received and forwarded counts | Witness | packets | Local watchdog |
| Forwarding delay | Congestion | milliseconds | Local watchdog |
| Route changes | Mobility | count | Local watchdog |
| Watchdog-measured relay RSSI series | Link, witness | dBm | Local watchdog |
| Queue occupancy series and queue-drop percentage | Congestion | percent, 0–100 | Relay self-report |
| Upstream/downstream link RSSI series | Link | dBm | Queried report, reporter unspecified |
| Speed and heading series | Mobility | m/s and degrees | Advertised protocol information |
| Upstream sent and downstream received counters | Witness | packets | Queried counters, reporter unspecified |
| Neighbor received/forwarded counts, RSSI and report age | Witness | packets, dBm, seconds | Neighbor watchdog report |

Self-reports remain claims that can conflict with independent observations. RSSI can support a visibility assessment, but the dataset supplies no measured per-monitor probability of overhearing. Two distinct reports cannot establish statistical independence or agreement on individual missing packets.

## Input boundary

Contract version 2 adds the common loss summary required by revised sections 5.1–5.2. All four tools return the same observed shortfall fraction from local window counts, with source references. Loss timing within the window and affected packet identities/types are explicitly unavailable. This context is excluded from causal coverage. Each tool identifies its assigned cause, with witness assigned malicious. T08 provides the revised report validator and causal citation-direction checks. T07 will use this shared validator for model outputs.

Construct each specialist's input from its allowlisted fields. A matched single agent receives their union. Scalar field definitions permit only their value. Selected series permit only t_s and value within each sample. New or unknown fields are excluded by default. T04 implements and tests this boundary in iov_diagnosis.data and iov_diagnosis.evidence.

Session and relay IDs are audit/join keys. Window start/end times support validation and conversion to relative sample times. Watchdog IDs support deduplication within a window. Replace them with per-window ordinals before model exposure, preserving which measurements belong to the same report. Neither identity strings nor absolute timestamps are predictive features in this initial contract.

Ledger history and willingness samples are observable but excluded from the initial feature set because the four selected evidence views address the current window directly. This is an implementation choice. Any later addition requires a development-data decision recorded in PROJECT_LOG.md and a matched evidence update for the baselines. The mock ledger's simulated consequence remains part of the evaluation.

Outer-row ground_truth, metadata, reference assistant answers and original system instructions are outside the inference contract. The summary CSVs are audit material. The application supplies its own prompts. [configs/label_mapping.json](configs/label_mapping.json) maps six detailed labels to the three targets for scoring and supervised training targets only.

## Missingness and validation

Keep missing keys, explicit nulls, empty arrays and numeric zero distinct. The training split contains 700 empty neighbor-report arrays and one explicit null forwarding delay. A scalar null is unavailable. A ratio with no valid positive denominator is undefined. Overheard forwarding counts need not reconstruct true losses. Avoid manufacturing packet IDs, SNR, packet error rate, channel load, neighbor churn, link lifetime or clean-channel evidence that the record does not contain.

The audit checks JSON parsing, one user-message payload, known target labels, nonempty identifiers, unique case IDs, expected row counts, integer window bounds, duration consistency, numeric types and finiteness, physical bounds for percentages/speed/counts, and sorted in-window sample timestamps. Empty or missing evidence is recorded. The audit also counts monitor-ID duplication, zero receive counts and forwarding counts exceeding receive counts. Runtime numeric validation shares the audit's checks and keeps original row positions for error accounting.

An absent occurrence below an empty report array means no reports supplied that field. It does not establish that a field was removed from a nonempty report. The manifest separates null and empty occurrences and retains full observed field/type inventory. Label inventories are descriptive counts with no model fitting or threshold selection.

## Reproduce the audit

```powershell
.\.venv\Scripts\python.exe scripts/audit_dataset.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The audit exits 1 for validation failure and saves row-level error examples in the manifest. It overwrites its two audit outputs when rerun. The source archive is opened read-only. Record changed hashes and investigate them before treating a replacement archive as the same dataset.

## Runtime evidence API

Use iter_cases(archive_path, split) from iov_diagnosis.data for batch processing, or load_case(archive_path, split, case_id) for a single case. The loader scans the chosen supplied partition. Each EvidenceCase contains an identity envelope, input status, rebuilt observations and a monitor summary. It retains no original messages, labels or raw telemetry object. A malformed row yields invalid_input at its original line number. Repeated case IDs yield explicit error records. Looking up a repeated case ID fails because its identity is ambiguous.

Call inspect_link(case), inspect_congestion(case), inspect_mobility(case) or inspect_witness(case) from iov_diagnosis.evidence. EVIDENCE_TOOLS maps the four role names to those callables. Bind the appropriate callable when assigning a specialist. Each tool returns a copy of its permitted view, without the case ID or split. The CLI retains case ID, split and line number outside that view for trace joins.

| Output | Meaning |
|---|---|
| Observation reference | Concrete path in the parsed source payload, including neighbor-report array index |
| Observation status | available, missing, null, empty, partial or invalid |
| Observation value | Selected scalar or rebuilt series, with sample times relative to window start |
| Provenance and unit | Taken from the versioned evidence contract |
| Series summary | Valid-sample count and mean/min/max, with circular means and wrapped observed changes for headings |
| Coverage | Counts of present and expected substantive field occurrences and their fraction. Valid partially populated series count as present. Duration and shared loss context are excluded. |
| Witness summary | Report count, distinct identified monitors, duplicate identified reports and missing identities |
| Observed forwarding ratios | Forwarded/received counts per report and locally, with source references. Zero received or inconsistent counts produce an undefined value and explicit status. |
| Report-age checks | Whether the reported age exceeds the current window duration. This is an age comparison with no automatic staleness verdict. |

A tool with no substantive observations is unavailable even when duration and shared loss context exist. Coverage describes field availability and does not measure independent corroboration or calibrated confidence. A series with malformed numeric values or timestamps is marked invalid as a whole. A series with valid timestamps and some null values preserves the nulls and partial status, computes summaries from valid values and counts as a present field. Witness IDs become monitor_1, monitor_2 and so on within each case. Repeated identities reuse the same ordinal and do not increase the distinct-monitor count.

Export the four views for the integration example using the following verified command. The output is evidence preparation for T05's later diagnosis.

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis --split medium_train --case-id MEDIUM_01210 --output artifacts/evidence/MEDIUM_01210.json
```

Use --role link, congestion, mobility or witness to export one view. Input errors return exit 1. Missing evidence can return a partial record with exit 0 because processing succeeded. Output files are replaced atomically. [The sample](artifacts/evidence/MEDIUM_01210.json) and [T04 verification](artifacts/evidence/verification.json) record the actual export and training-split checks. No model calls or diagnostic accuracy measurements occurred in T04.
