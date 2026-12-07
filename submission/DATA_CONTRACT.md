# Dataset and Evidence Contract

Partition membership follows [SPLIT_PROTOCOL.md](SPLIT_PROTOCOL.md). The evidence allowlist, provenance metadata, and scoring-only fields below define exactly what every diagnostic method is permitted to observe.

## 1. Evidence Allowlist

[configs/evidence_contract.json](configs/evidence_contract.json) defines 18 explicitly permitted observable paths with role assignment, data type, physical units, and provenance. The path root is the parsed JSON object inside each window's user message.

| Evidence | Permitted Role | Units | Provenance |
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

Relay self-reports remain claims that can conflict with independent watchdog observations. RSSI supports a visibility assessment, but the dataset supplies no per-monitor overhearing probability and no packet-level identities or loss timestamps.

## 2. Input Boundary & Anti-Leakage Guarantees

- All four role tools receive the same shared observed shortfall fraction from local window counts (with explicit source references), excluded from causal coverage.
- Each specialist sees strictly its allowlisted fields; the matched single-agent baseline (`B3`) receives the exact union of all four views; the hardened Random Forest (`B2-Strong`) extracts 220 parity features strictly from the same 18 paths.
- Session IDs, relay IDs, and absolute timestamps are stripped from inference views. Neighbor watchdog IDs are replaced with per-window ordinals (`monitor_1`, `monitor_2`, …) preserving report grouping without exposing identities.
- Outer-row `ground_truth`, `metadata`, reference assistant answers, and original system instructions never enter the inference path. [configs/label_mapping.json](configs/label_mapping.json) maps the six detailed behaviors to the three target classes (`benign`, `insufficient_evidence`, `malicious`) strictly for training targets and post-inference scoring.

## 3. Missingness & Runtime Validation

Missing keys, explicit `null` values, empty arrays, and numeric zero are kept distinct. A scalar `null` is unavailable; a ratio with no valid positive denominator is undefined; no synthetic packet IDs, SNR, channel load, or clean-channel evidence are fabricated.

Runtime validation checks JSON parsing, valid numeric finiteness, physical bounds (percentages, speeds, counts), integer window bounds, duration consistency, and sorted in-window sample timestamps. Malformed rows yield `invalid_input` at their original line number and are retained in evaluation accounting.

## 4. Runtime Evidence Tool API

Use `iter_cases(archive_path, split)` or `load_case(archive_path, split, case_id)` from `iov_diagnosis.data`, and invoke `inspect_link(case)`, `inspect_congestion(case)`, `inspect_mobility(case)`, or `inspect_witness(case)` via `EVIDENCE_TOOLS` in `iov_diagnosis.evidence`. Each tool returns an isolated copy of its permitted view containing observation references, statuses (`available`, `missing`, `null`, `empty`, `partial`, `invalid`), values, provenance, series summaries, coverage fractions, neighbor summaries, and report-age comparisons.
