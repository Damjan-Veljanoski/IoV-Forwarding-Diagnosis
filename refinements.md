# Refinements from Assignment 2

This register tracks implementation choices and dataset-driven changes relative to the **final report revised 29 October 2026**. Update it whenever behavior, evidence selection, experimental protocol or reporting changes. Record the reason, status and evidence for each entry. Parameters marked provisional await validation and T13 freeze.

[ASSIGNMENT2_CHANGES.md](ASSIGNMENT2_CHANGES.md) compares the older and final submitted documents. This register follows the subsequent implementation adaptations.

## Refinement register

| ID | Date | Proposal or initial assumption | Refinement and reason | Status and evidence |
|---|---|---|---|---|
| R01 | Nov 14 | Create a relay-grouped 70/15/15 split | Use the six supplied partitions exactly as provided, per the user's instruction. Exclude relay/session IDs from predictors and report their overlap. | Applied. [Data audit](artifacts/data/DATA_AUDIT.md), T03. |
| R02 | Nov 14 | Map broad evidence categories after dataset release | Select 18 actual source paths with units, provenance and role permissions. Initially exclude ledger history and willingness samples from predictors. | Applied initial selection. [Evidence contract](configs/evidence_contract.json). Final selection freezes at T13. |
| R03 | Nov 14 | Common loss summary includes rate, timing and affected packets/types | Supply the local observed shortfall from window counts. Mark loss timing and packet identities/types unavailable. | Applied under T23. [Data contract](DATA_CONTRACT.md). |
| R04 | Nov 14 | Direct evidence matches missing packets across independent, clearly observing monitors with clean channels | Use an explicitly labeled window-count proxy, with observable counts, RSSI, report age and consistency. Record unavailable packet matching, channel conditions and independence. | Implemented with provisional settings. [Decision rules](DECISION_RULES.md). |
| R05 | Nov 14 | Initial T08 code required two neighboring watchdogs | Count a qualified local watchdog alongside distinct qualified neighbors. The proposal requires two monitors. The initial extra restriction capped gate eligibility for malicious training cases at 18.5%. | Applied in T24. [Comparison](artifacts/refinements/witness_policy_comparison.json). See details below. |
| R06 | Nov 14 | Generic visibility and consistency conditions | Local visibility uses mean measured RSSI with valid local counts in the current window. Neighbors need fresh report ages and adequate RSSI. Duplicate identities cannot inflate corroboration. Reliable reports with low shortfall block accusation as contradictory. | Implemented proxy. Source-type distinctness remains an assumption. Threshold tuning remains T13. |
| R07 | Nov 14 | Coverage is the share of expected evidence present | Compute coverage in code and check the reported value. A partially populated series with usable values counts as present. Null, empty, missing and invalid fields do not. Exclude shared loss context and duration from causal coverage. | Applied. [Data contract](DATA_CONTRACT.md). |
| R08 | Nov 14 | Citation gives field, value and supported cause | Add optional supports/opposes stance to express counter-evidence for a low own-cause score. Scores at least 0.5 need a supporting verified item, lower scores need an opposing item. Reject cross-role fields and coverage inflation. | Applied implementation convention. [Report model and verifier](iov_diagnosis/decision.py). Midpoint and direction rules are recorded for T13 review. |
| R09 | Nov 14 | Direction and sufficiency thresholds to be selected on validation | Start with documented development defaults for RSSI, queues, mobility, evidence support, accusation and witness spread. Neighbor age must fit within the current window duration. | Provisional. [Policy](configs/decision_policy.json). No claim of tuned agent performance. |
| R10 | Nov 14 | Normally binary threshold watchdog | Undefined ratios produce insufficient evidence. Malformed input produces execution failure. Use exact rational comparisons at the strict cutoff. | Applied. [Baseline protocol](BASELINE_EVALUATION.md). All validation ratios are defined. |
| R11 | Nov 14 | Tune decision thresholds subject to a preselected fairness target, with 5% given as an example | Adopt a provisional 5% FAR cap and search 101 cutoffs on medium validation. Select 0.75 by macro-F1, then lower FAR and higher cutoff. | Development selection completed. Rechecked after source reconciliation with identical validation predictions. |
| R12 | Nov 14 | Report quality, abstention and cost | Include an explicit failure column and retain missing/failed predictions in denominators. Score all three target classes. Undefined class metrics use zero, undefined rates use null. | Applied. [Scorer](iov_diagnosis/scoring.py) and hand-counted fixtures. |
| R13 | Nov 14 | Mock reputation/payment ledger with unspecified update sizes | Use caller-supplied simulated reward units, initial reputation 1 and a provisional 0.1 penalty. Retried events are idempotent, conflicting retries fail and concurrent updates are serialized. Failure defers payment without punitive withholding. | Implemented. [Ledger](iov_diagnosis/ledger.py). Common-run checkpointing is T10. |
| R14 | Nov 14 | Local GPU hardware described in the proposal | Develop on the laptop and run inference on the separate GPU PC identified by the user. Verify that PC's actual model, quantization, hardware and throughput. | Laptop setup complete. GPU PC identified 16 Nov as an RTX 3090 (24 GB); its Python 3.11.9 dependency environment matches the lock and passes 62 tests ([record](artifacts/setup/gpu-pc-development.json)). Ollama 0.40.16 serves qwen3.5:9b at Q4_K_M and passed the structured inference check ([record](artifacts/setup/gpu-pc-inference.json)); T02 awaits review. Runtime pilot remains T12. |
| R15 | Nov 14 | Five repeats for every configuration | Retain five as the model-workflow target. Deterministic rules use one run per fixed configuration. Any compute-driven reduction is documented, with at least three stochastic main runs required by the brief. | Planned protocol. Runtime budget is T12. |
| R16 | Nov 14 | Evaluate six proposed network scenarios | Map to available conditions, report detailed-label subgroups, and score supplied easy/hard/held-out sets separately. Mobility observations lack a standalone mobility truth label. | Data mapping documented. Scenario evaluation remains T15–T17. |
| R17 | Nov 14 | Worked example uses rounded weights and assumes a watchdog flags 40% loss | Retain full precision in code. Congestion support in the illustration is 0.57375. Use the measured 75% B1 cutoff in demonstrations. | Applied. [Source comparison](ASSIGNMENT2_CHANGES.md) and arbiter tests. |
| R18 | Nov 14 | Group allocation and original calendar | Damjan currently owns all workstreams. Target a ready package by Nov 21. The official deadline still needs clarification because the brief pairs Monday with Nov 22. | User-confirmed solo work. Deadline remains T01. |
| R19 | Nov 14 | Environment examples used uv or conda | Use a Python 3.11 virtual environment with pip, frozen dependency versions and a reusable PowerShell setup script on the Windows machines. | Laptop verified. [Setup instructions](README.md#python-setup-on-windows). |

| R20 | Nov 15 | B2 is a random forest on the same evidence with missing values imputed; evaluation prose calls baselines unable to abstain | Use all 18 allowlisted source paths, fixed scalar/series summaries and order-independent neighbor aggregates. Exclude duplicate/unidentified monitors from aggregates. Train median imputation and missing indicators only on medium train; all-empty training columns fill with zero plus an indicator. Learn the existing three-way target, including insufficient evidence, rather than forcing uncertain training labels into a binary class. Eight 200-tree configurations use seed 42 and one CPU worker; select macro-F1 under the provisional 5% FAR cap, then lower FAR, then earlier candidate. | T11 complete: 51 checks, exact saved-model replay and training-only medians verified; validation macro-F1 0.909656, FAR 12/501. Final freeze remains T13. No test scoring. [Protocol](RANDOM_FOREST.md). |

| R21 | Nov 15 | B2 uses all initially selected evidence; no explicit feature-importance study in the proposal | Add user-requested T25 exploratory study on medium_train only: fold-local MI with shuffled-label reference, source-group permutation and removal/retraining, broader bundle removals, paired out-of-fold quality and predictive entropy. Fixed T11 reference parameters, three stratified folds and five permutation repeats. No feature replacement or final-test access. | Completed under T25: 72 fits, 345 permutations, 7,000 paired out-of-fold cases per condition, 59 passing tests and complete verification. [Findings](FEATURE_IMPORTANCE.md). No feature change; shortlist validation/retain decision remains T13. |

| R22 | Nov 15 | T25 recommended considering reduced-feature validation before freeze | User chose to retain the complete existing feature set for now: 37 numeric features and 13 training-fitted missing indicators. No pruning or subset comparison. Considering skipping further T13 work is tentative; configuration freeze remains required before final test scoring. | Feature decision applied to plans; T11 model/config and measured results unchanged. No rerun needed. T13 remains Waiting, not cancelled. |

| R23 | Nov 15 | T11 searched eight RF settings; training accuracy 100%, validation 91.9% | User authorized a bounded full-feature RF regularization follow-up under T26. Compare baseline/one-parameter controls and 48 seeded combinations; measure train/validation gap, macro-F1 and FAR. Retain all features and original artifacts. | Completed T26: 66 settings, 62 tests and full verification passed. Best macro-F1 used leaf size 2 with 200 trees; split size 20 is the smaller-gap alternative. [Findings](RF_REGULARIZATION.md). Original artifacts preserved; T25 applies to its original reference. Repeated validation selection disclosed; no test scoring. |

| R24 | Nov 15 | Earlier solo ownership with all workstreams assigned to Damjan | User now assigns all GPU setup/inference to friends; Damjan keeps laptop development, CPU baselines, analysis and integration. Mixed tasks distinguish implementation/mock checks from real GPU acceptance. Individual GPU names pending. | Allocation applied in TASKS/PLAN/AGENTS/README and [handoff](GPU_HANDOFF.md); no completed results or protocol gates changed. Supersedes R18 solo allocation only. |

The final report's single-cause scoring, product-based support, benign-assessed gate and safeguarded debate are part of the final proposal itself. They are captured in the source comparison and current plan. The optional peer review round still awaits T09 integration.

## R05 targeted witness refinement

Policy version 2 enables allow_local_monitor. A local observation qualifies only when received/forwarded counts form a defined ratio, its observed shortfall reaches the configured minimum, and valid measured RSSI reaches the visibility cutoff. Local age is zero because the counts come from the current validated window. The trace labels that age as derived from the source window.

A neighbor qualifies using its own defined ratio, reported age and measured RSSI. Two qualifying sources can be local plus neighbor or two distinct neighbors. Local alone cannot pass. A missing/weak local RSSI cannot supply the second monitor. Duplicate neighbor identities are excluded. Low-shortfall observations from any fresh, adequately visible source, including local, block the gate as contradictory. The shortfall-spread limit remains inclusive, with 1e-12 tolerance at equality.

The local source has no monitor ID. The implementation assumes that other_watchdog_query represents monitors different from the local watchdog. This source-type interpretation and the lack of statistical independence evidence are explicitly recorded in each gate result. The gate remains an observed-evidence proxy.

## Training-only policy comparison

The comparison holds all numerical thresholds fixed and changes local participation. Counts describe gate eligibility, before specialist scores and the arbiter's benign-assessment checks.

| Ground truth | Training cases | Previous neighbor-only gate | Refined gate | Gained | Lost |
|---|---:|---:|---:|---:|---:|
| Benign | 3,500 | 339 | 1,224 | 946 | 61 |
| Malicious | 2,334 | 432 | 1,448 | 1,066 | 50 |
| Insufficient evidence | 1,166 | 175 | 344 | 228 | 59 |

Malicious-case gate eligibility increases from **18.51% to 62.04%**. Benign-case eligibility also increases from 9.69% to 34.97%. These measure gate eligibility before model scores and arbitration. The arbiter must still assess benign causes and clear every accusation condition.

Some previously eligible cases lose eligibility because a qualified local source adds a contradiction or widens the observed shortfall spread. This is expected when adding evidence and is included in the comparison.

```powershell
.\.venv\Scripts\python.exe scripts/audit_witness_policy.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The supplied partitions and numerical settings were preserved for this comparison. No final test diagnosis scores or LLM outputs were used. Version-one policies missing allow_local_monitor retain their original neighbor-only interpretation when loaded. [Verification](artifacts/refinements/verification.json) records the checks. Validation of full-system coverage and false accusations remains T13–T14.

The expanded suite passed 45 checks, including local-plus-neighbor corroboration, weak/missing local RSSI, undefined counts, stale neighbors, local contradictions, duplicate identities, spread equality and version-one policy compatibility.

## Adding future entries

Add the next ID with its date, proposal reference, implemented change, reason, task/run ID, evidence link and status. Record provisional decisions explicitly. If results require re-running, name the affected runs. Preserve historical entries and append a dated superseding decision when a refinement changes again.
