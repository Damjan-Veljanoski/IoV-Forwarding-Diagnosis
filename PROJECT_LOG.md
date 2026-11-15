# Project log

Use the [task board](TASKS.md) for current status and the [plan](PLAN.md) for the protocol. This file keeps the dated history, including negative results. Keep predictions and large traces in run artifacts; link them here by run ID.

## Work log

| Dubai date | Task | Work completed and evidence | Next action |
|---|---|---|---|
| 2026-11-14 | T00 | Reviewed the final brief, Assignment 2 design and archive. Counted six supplied JSONL partitions totaling 11,000 windows; checked the six detailed labels and the two neighbor reports and queue average in training case `MEDIUM_01210`. Created [plan](PLAN.md), [board](TASKS.md), [README](README.md), [agent instructions](AGENTS.md) and [Claude entry point](CLAUDE.md). | Assign named leads, confirm deadline, inventory environment and write the manifest (T01–T03). |
| 2026-11-14 | T00 | Cross-checked the written Assignment 2 report, especially sections 5 and 8, against the slides. Aligned the experiment IDs with Table 7, restored weighted fusion and the mock ledger, and pinned the proposal’s statistical targets. | T03 documents observable proxies. T12 forecasts the five-run protocol before any scope change. |
| 2026-11-14 | T01 | Prepared named role assignments and a deadline evidence record below. Checked the date against the calendar. Recorded the user's laptop/GPU-PC workflow. Allocation is proposed and the portal cutoff is unavailable in the repository. | Obtain portal date/time/timezone and team allocation confirmation. Resume T02/T03 independently. |
| 2026-11-14 | T01/T02 | User confirmed solo ownership. Created Python 3.11.9 .venv, direct dependency list, local model config, setup and environment-check scripts. Saved actual laptop inventory. Dependency installation failed on DNS; local inference is unavailable. Simulated API checks and Python compilation passed. | Resume installation with package access and run the real GPU-PC check below. T03 can proceed. |
| 2026-11-14 | T03 | Codex assisting Damjan completed T03-AUDIT-001. Six supplied partitions and 11,000 windows passed structural checks. Saved hashes, overlap, label counts, schema and missingness inventories. Defined 18 fields from training schema and scoring-only label mapping. Three synthetic regression checks passed; archive hash unchanged. See [contract](DATA_CONTRACT.md), [manifest](artifacts/data/dataset_manifest.json) and [verification](artifacts/data/verification.json). | T04 and T06 are ready. T02 still awaits GPU-PC inference. |
| 2026-11-14 | T04 | Codex assisting Damjan completed T04-EVIDENCE-001. Built loader, CLI and four role-scoped tools; no model calls. Processed 7,000 training windows, with 6,299 ready and 701 partial. Thirteen regression checks passed, including hidden-label/identifier isolation, zero denominators, empty/null/malformed evidence, duplicate monitors and wrapped headings. Reused numeric validation and confirmed the six-split audit is identical. See [verification](artifacts/evidence/verification.json). | T06 and T08 are ready. T05 awaits T02 GPU-PC inference. |
| 2026-11-14 | T06 | Codex assisting Damjan implemented threshold prediction, validation search and scoring. Selected cutoff 0.75 on 1,000 validation windows under the preselected 5% false-accusation cap. Macro-F1 0.480979, false accusations 12/501, missed attacks 142/334, zero failures. All 24 regression checks passed; independent scikit-learn results and standalone rescoring matched. See [protocol](BASELINE_EVALUATION.md) and [verification](artifacts/baseline/verification.json). | T08 and T11 are ready. T02/T05 await GPU-PC inference. |
| 2026-11-14 | T23 | Received the final Assignment 2 report revised 29 October and 15-slide deck. Replaced project source files with verified bytes. Compared report/slides. Added shared loss context and assigned causes, explicit coverage and final single-cause arbitration/debate requirements. | Completed. All 27 checks and 7,000 training windows pass. Fixed-baseline validation decisions match on all 1,000 cases. See [comparison](ASSIGNMENT2_CHANGES.md) and [verification](artifacts/source_revision/verification.json). |
| 2026-11-14 | T08 | Codex assisting Damjan implemented strict own-cause reports, scoped citation checks, final product-score arbiter, witness proxy and retry-safe simulated ledger. All 37 suite tests passed, including the exact paper example and synthetic malicious/benign outcomes. Controlled MEDIUM_01210 review returned benign. | T11 is ready. T05/T07 require real inference; T09 connects correction/debate. Policy tuning remains T13. See [verification](artifacts/decision/verification.json). |
| 2026-11-14 | T24 | User authorized targeted witness refinement. Added local-plus-neighbor eligibility with measured RSSI and valid counts, preserving neighbor-only support and old-policy behavior. Local contradictions can block the gate. All 45 tests pass. Compared 7,000 training cases under fixed numerical thresholds and added refinements.md. | Validate full-system quality and benign eligibility under T13. T11 remains ready. See [verification](artifacts/refinements/verification.json). |

| 2026-11-15 | T11 | Codex assisting Damjan completed B2: trained on 7,000 medium train cases; selected from eight candidates on 1,000 validation cases. Macro-F1 0.909656, accuracy 91.9%, FAR 12/501, recall 298/334. All 51 checks passed; saved-model replay, train-only medians and failure/integrity paths verified. See [protocol](RANDOM_FOREST.md) and [verification](artifacts/random_forest/verification.json). | Add B2 to the matched T10/T14 runner; freeze with T13. T02 GPU-PC check remains the main pipeline blocker. |

| 2026-11-15 | T25 | User requested feature importance and removal uncertainty. Codex assisting Damjan added the plan/config and started T25-20261115T154833023580Z: three stratified folds within medium_train, 18 source groups plus five bundles, MI with shuffled-label reference, five permutation repeats, and paired removal/retraining. Initial 58-check suite passed. | Reconcile all 72 fits and 345 permutations, verify saved case/probability accounting, and record findings before T13. |

| 2026-11-15 | T25 | Codex assisting Damjan completed T25-20261115T154833023580Z in 582.11 seconds: 72 forests, 345 permutations, 24 conditions x 7,000 out-of-fold cases. All 59 checks and complete probability/accounting/hash/failure verification passed. Baseline macro-F1 0.901847; removing queue fields loses 9.74 points; removing all counts raises FAR to 13%. [Findings](FEATURE_IMPORTANCE.md), [verification](artifacts/feature_importance/verification.json). | T13 reviews the shortlist and explicitly retains or validates/prunes RF features. T11 and all inference evidence remain unchanged; T02 still unlocks the agent pipeline. |

| 2026-11-15 | T13/T25 | User decided to retain all existing features for now (37 numeric plus 13 missing indicators). Recorded R22 and superseded reduced-feature shortlist recommendation in the plan and T25 handoff. Verified saved RF search contains eight settings with 200 trees and seed 42. No model/config/result changes. | T02 remains next for the pipeline. T13 is not cancelled; if further tuning is skipped, still record the fixed configuration before final test scoring. |

| 2026-11-15 | T26 | User authorized full-feature RF regularization search. Codex assisting Damjan saved config and bounded 66-candidate plan before execution: reference + 17 one-parameter controls + 48 seeded combinations. Added gap/complexity measurements and tests (62 passing). Search uses only medium_train and medium_validation; original T11 preserved. | Finish search, rescore/replay, compare train/validation gap and FAR, and save handoff. |

| 2026-11-15 | T26 | Codex assisting Damjan completed T26-20261115T165440366915Z: 66 settings in 489.25 seconds, no failures, all 62 checks and full replay/rescoring verification passed. Selected 200 trees/leaf size 2: validation F1 0.911633, accuracy 92.0%, FAR 12/501. Split-size-20 alternative: gap 5.59 points, FAR 11/501. [Findings](RF_REGULARIZATION.md), [verification](artifacts/random_forest/regularization/verification.json). | Freeze the chosen model under T13; retain all features and original model/results. T02 remains the agent pipeline dependency. |

| 2026-11-15 | T01/T02/T05 | User reassigned all GPU setup/inference to friends and retained laptop/CPU development and analysis. Updated owners, plan, contributor instructions and GPU_HANDOFF.md; T05 implementation is Ready, real-inference acceptance still pending T02/GPU traces. No implementation/run or friend contribution is claimed by this allocation. | Damjan implements T05 on laptop; GPU team runs T02 and returns environment evidence. Name individual operators when assigned. |
| 2026-11-16 | T02 | Claude assisting the GPU-PC operator (Osama, GitHub osamashannak) set up dependencies on the GPU PC (NVIDIA GeForce RTX 3090, 24,576 MiB, driver 621.14) at revision f254710. The PC's only Python was 3.15.2, which cannot install the lock (no contourpy 1.3.3 wheel), so Python 3.11.9 was installed with winget. Built .venv on 3.11.9 from requirements.txt: pip check clean, pip freeze identical to the lock, check_environment.py reports ready, and all 62 unit tests pass. Evidence: [GPU-PC dependency record](artifacts/setup/gpu-pc-development.json). Ollama is not installed and the dataset archive is not on this PC yet, so no model or data check ran. | GPU-PC operator installs Ollama, pulls qwen3.5:9b, places the course archive at the root and runs the `--inference` check. |
| 2026-11-16 | T02 | Claude assisting Osama (GitHub osamashannak) installed Ollama 0.40.16 with winget (`Ollama.Ollama`, installer hash verified) and pulled qwen3.5:9b (digest 56671c2ab938, 9.0B, Q4_K_M, GGUF, llama.cpp runner, 6.55 GB). `scripts/check_environment.py --inference --output artifacts/local/gpu-environment.json` returned status ready / inference_verified at revision f254710 (uncommitted changes limited to docs/setup records): structured reply `{"status":"ok"}`, done_reason stop, 21 prompt / 6 generated tokens, 51.179 s including cold model load, 5.86 GB resident in VRAM. Evidence: [GPU-PC inference record](artifacts/setup/gpu-pc-inference.json). | Damjan reviews the record to close T02. Course archive still absent on the GPU PC; place it before T05/T12 runs. |
| 2026-11-16 | T02/T18 | Claude assisting Osama (GitHub osamashannak) placed the course archive at the GPU-PC project root (gitignored); SHA-256 2ae21b0c...d3d9c matches artifacts/data/dataset_manifest.json. Reproduction checks at revision df40504, outputs under artifacts/local/gpu-repro (local only): `scripts/audit_dataset.py --output-dir artifacts/local/gpu-repro/audit` passed all six partitions (11,000 rows) and its manifest equals the committed one in every field; the MEDIUM_01210 evidence export returned ready; `iov_diagnosis.baseline run --split medium_validation` with the saved threshold config reproduced macro-F1 0.4810, FAR 12/501 and byte-identical scored_cases.jsonl; `iov_diagnosis.rf_baseline run --split medium_validation` replayed the T11 and T26 models with macro-F1 0.909656 and 0.911633, byte-identical scored_cases.jsonl, and predictions differing only in run_id/runtime_s. No selection, tuning or test-split access. | GPU PC is ready for T05 live runs and the T12 timing pilot once Damjan hands over the T05 revision and command. |

Append a row after each material change or work session. Include contributor, task ID, what changed, exact check or command, outcome, evidence path or revision, and next action. For a blocker, record who is handling it and the next check date.

Historical entries above describe the versions available at the time. T23 and ASSIGNMENT2_CHANGES.md supersede the earlier weighted-average design and Table 7 reference.

## Decisions and open risks

| ID | Date | Decision or risk | Action and report impact |
|---|---|---|---|
| D01 | Nov 14 | User confirmed the supplied splits are fixed. Relay IDs can recur across partitions. | Preserve membership, exclude identifiers from predictors, report overlap and the change from the proposed 70/15/15 relay-grouped split. |
| D02 | Nov 14 | Feature selection is allowed. | Choose observable fields on training/validation. Freeze the allowlist before test scoring. Store subgroup metadata only on the evaluation side. |
| D03 | Nov 14 | Multiple monitors report window-level packet counts. They cannot match individual missing packets. | Replace Assignment 2's packet-matching condition with a documented corroboration and visibility rule. Record what evidence supports it and where it can still fail. |
| D04 | Nov 14 | The brief says “Monday 22nd Nov. 2026”; 22 November is Sunday. | Eval lead checks the portal or asks the instructor (T01). Keep 21 November as the internal package target until resolved. |
| R01 | Nov 14 | Model availability and GPU throughput are unverified. Five repeats and a second model could exceed the available compute. | Agents lead records model smoke test and timed forecast by Nov 17. Prioritize E1/E4 and log scope decisions before final evaluation. |
| R02 | Nov 14 | Mobility, simulator scenario types and evidence availability provide different kinds of information. | Data lead maps supported evaluation subgroups. Avoid assigning a new mobility truth label; document unavailable tests or obtain an agreed alternative. |
| D06 | Nov 14 | T06 uses a provisional 5% validation false-accusation cap and a 101-point threshold grid. | Selected threshold 0.75 by macro-F1, then lower FAR and higher cutoff. Undefined ratios abstain; invalid inputs fail. Final settings freeze at T13. |
| D07 | Nov 14 | User supplied the final report revised 29 October and final deck. | Use own-cause scoring, product-based support, benign-assessed gate and safeguarded single debate. Preserve supplied splits. Track changes under T23. |
| D05 | Nov 14 | T03 selects 18 observable paths from the training schema. Ledger history and willingness samples are initially excluded. | Runtime tools use only the selected paths, retain provenance and replace witness IDs with local ordinals. Final feature selection freezes at T13. |
| R03 | Nov 14 | Resolved allocation. The user will do all work alone for now. | Damjan owns Data, Agents and Eval. Record actual contributions and revisit the calendar after the runtime pilot. |

For a new decision, append its date, task ID, alternatives considered, selected option, reason and affected runs or deliverables. Resolve risks with dated evidence.

## T01 coordination handoff

**Status on 14 November 2026:** Ownership is resolved by the user's solo-work instruction. Only the portal cutoff remains outstanding. The earlier proposed allocation was superseded.

| Workstream | Current lead | Responsibility |
|---|---|---|
| Data | Damjan Veljanoski | Split manifest, evidence contract and tools, deterministic verifier/arbiter/ledger, reproducibility documentation |
| Agents | Damjan Veljanoski | Laptop development, model setup on the GPU PC, specialists, orchestration, integration and demonstration |
| Eval | Damjan Veljanoski | Baselines, validation freeze, experiment execution/accounting, paper integration and release checklist |

Damjan owns every workstream for now. Actual contributions are recorded separately in the contributions table.

| Deadline field | Recorded evidence |
|---|---|
| Course source | [Final project specifications, page 1](Final_Project_Specifications.pdf), stating Monday 22nd Nov. 2026 |
| Calendar check | Python `datetime.date(2026, 11, 22).strftime('%A')` returns Sunday |
| Portal or instructor confirmation | Pending; no portal cutoff is supplied in the project files or conversation |
| Official submission date | Pending confirmation of the conflicting weekday/date |
| Cutoff time and source timezone | Pending |
| Internal package target | Saturday 21 November 2026, Dubai date; this is a planning target |
| Follow-up | Damjan obtains the portal cutoff. Update T01 and D04 when the details arrive. |

The user has a GPU on a separate PC. Develop locally on the laptop, transfer versioned code and the original data to the GPU PC, and run the real-model pilot and long inference jobs there. Record that machine's actual hardware and model settings under T02/T12. T01's outstanding administrative details do not delay T02 or T03.

### T02 installation follow-up

On 14 November, the user's own terminal reached dependency resolution and reported ResolutionImpossible. The excerpt includes the resolver's closing advice but omits the packages and constraints causing the conflict. The current requirements.in has seven unpinned direct dependencies and requirements.txt is absent. The new virtual environment still contains only pip 24.0 and setuptools 65.5.0 in this session. The exact conflict remains unverified. Updated setup.ps1 to preserve pip's full output at artifacts/local/pip-install.log and to direct failures to resolver evidence. Next action is a setup retry from the user's terminal and inspection of the conflict block. No dependency compatibility claim is made.

## T02 environment setup

**Operator:** Codex assisting Damjan, 14 November 2026. Laptop development setup is verified complete. T02 remains open for the real model check on the separate GPU PC.

| Check | Actual evidence |
|---|---|
| Interpreter | Python 3.11.9; the default Python is 3.9.11 |
| Project isolation | .venv created with Python 3.11.9 and ignored by Git |
| Laptop GPU | NVIDIA GeForce MX350, 2,048 MiB, driver 582.67 |
| Separate GPU PC | User reports access; hardware, server version, model digest and quantization still unmeasured |
| Dependencies | Installation subsequently succeeded in the user terminal. All seven imports passed and pip check found no broken requirements. The previous failures are retained in the dated history. |
| Local inference | No Ollama CLI found or responding server at 127.0.0.1:11434; no model smoke run completed |
| Configuration | configs/local.json proposes qwen3.5:9b, temperature 0, seed 42, thinking off, context 8192, output limit 512, timeout 120s for the setup check. These settings await pilot validation. |
| Actual record | [Ready laptop environment](artifacts/setup/laptop-development.json), copied from the successful setup record; development_ready true and status ready. The [initial failed record](artifacts/setup/laptop.json) retains the earlier failure. |
| Code checks | Python compilation passed. Three simulated API checks passed for valid completion, malformed model JSON and absent model. These provide no real model performance evidence. |
| Lock status | requirements.txt now records all resolved versions. Replicate this file on the GPU PC. |

Use the setup and smoke commands in [README.md](README.md). The checker records package versions, NVIDIA hardware when accessible, server version, model identity and inference status. Its --inference flag requires a real structured response. The next check is model setup and real inference on the GPU PC. T02 closes after the dependency environment and real inference evidence are available.

### Successful laptop setup, 14 November 2026

The user supplied successful installation output. Verified the saved environment record and requirements.txt, and independently reran pip check successfully. Recorded Pydantic 2.14.3, LangGraph 1.2.21, pandas 3.1.1, scikit-learn 1.9.1, SciPy 1.17.1, statsmodels 0.15.0 and matplotlib 3.11.2. Preserved the ready record in artifacts/setup/laptop-development.json. Ollama remains unavailable on the laptop. The earlier dependency conflict is no longer blocking setup; its cause was not established by the supplied excerpt. T03 can begin; T02 awaits the GPU-PC model check.

### GPU-PC dependency setup, 16 November 2026

**Operator:** Claude assisting the GPU-PC operator (Osama, GitHub osamashannak). Revision f254710.

| Check | Actual evidence |
|---|---|
| Hardware | NVIDIA GeForce RTX 3090, 24,576 MiB, driver 621.14; Windows 11 Pro 22631 |
| Interpreter | Only Python 3.15.2 was present. Installing the lock there failed: contourpy 1.3.3 has no 3.15 wheel. Installed Python 3.11.9 per user with `winget install --id Python.Python.3.11 --exact --scope user` (installer hash verified by winget), matching the laptop. |
| Dependencies | .venv rebuilt on 3.11.9 from requirements.txt. pip check found no broken requirements; pip freeze is identical to requirements.txt, so the lock was not rewritten. |
| Checks | `scripts/check_environment.py` status ready, development_ready true. `python -m unittest discover -s tests`: 62 tests OK. |
| Not yet done | Ollama CLI absent, so no server/model identity or inference was recorded. The course archive is absent, so the real-data audit, evidence export and saved-model replay were not run on this PC. |
| Record | [artifacts/setup/gpu-pc-development.json](artifacts/setup/gpu-pc-development.json), copied from artifacts/local/environment.json |

The setup was run step by step rather than through setup.ps1 because that script rewrites the tracked requirements.txt from pip freeze; the steps are otherwise identical. T02 stays open for the real inference check.

### GPU-PC model check, 16 November 2026

**Operator:** Claude assisting Osama (GitHub osamashannak). Revision f254710 with uncommitted documentation/setup-record changes only.

| Check | Actual evidence |
|---|---|
| Server | Ollama 0.40.16, installed with `winget install --id Ollama.Ollama --exact`; responding at 127.0.0.1:11434 |
| Model | qwen3.5:9b, digest 56671c2ab938..., family qwen35, 9.0B parameters, Q4_K_M GGUF, llama.cpp runner, 6,550,825,550 bytes; capabilities completion, vision, tools, thinking |
| Inference | `--inference` check status ready, Ollama inference_verified. Response `{"status":"ok"}` with done_reason stop; 21 prompt and 6 generated tokens; 51.179 s wall time, which includes the first (cold) model load and is not a throughput measurement |
| Memory | 5,862,210,928 bytes resident in VRAM of the 24 GB RTX 3090 |
| Settings | configs/local.json unchanged: thinking off, temperature 0, seed 42, context 8192, output limit 512, timeout 120 s |
| Record | [GPU-PC inference record](artifacts/setup/gpu-pc-inference.json), copied from artifacts/local/gpu-environment.json |

Per GPU_HANDOFF.md, T02 closes when Damjan reviews this record. Throughput belongs to the T12 timing pilot. The course archive is not yet on this PC.

## Experiment register

| ID | Comparison or condition | Status | Run IDs / result / limitation |
|---|---|---|---|
| E1 | Full vs threshold, random forest and matched single agent | Planned | T11–T14 |
| E2 | Shared field masks at 0%, 25% and 50% | Planned | T16 |
| E3 | Four individual specialist removals | Planned | T16 |
| E4 | Full vs verifier-off | Planned, priority ablation | T09–T14 |
| E5 | Asymmetric arbiter vs majority vs LLM judge | Planned | T16 |
| E6 | Static pipeline vs rule-based vs LLM orchestration | Planned | T16 |
| E7 | Qwen vs Gemma | Planned | T12, T16 |
| E8 | Scenario breakdown S1–S6 where supported | Planned | T15, T17 |

For each measured run, append one entry with run ID, date, operator, task/experiment, purpose (pilot, validation or final), revision and config, prompt/model versions, split and manifest, method, repetition/seed, exact command and hardware. On completion add expected/predicted/failed counts, elapsed time, artifact paths, deviations and interpretation. Mark interrupted or superseded runs and identify replacement run IDs. A mock run is recorded as a mock.

## Contributions

| Team member listed in Assignment 2 | Implementation | Experiments | Writing and demonstration |
|---|---|---|---|
| Mohammad Mohammad | Pending | Pending | Pending |
| Osama Hussein | Pending | Pending | Pending |
| Damjan Veljanoski | Sole implementation lead. T02 laptop setup, T03 data contract and T04 evidence tools prepared with AI assistance. | T03/T04 deterministic audit and verification completed with AI assistance; diagnosis experiments pending. | Planning and runtime documentation maintained with AI assistance; presentation pending. |

Record actual contributions with dates and task, revision or artifact references. The planning documents were drafted with AI assistance on 14 November. At release, each member checks their entry and the team completes the course-policy disclosure.

## T04 development evidence run

Run T04-EVIDENCE-001 used Python 3.11.9 on the laptop with the working-tree implementation and saved contract/archive hashes. The actual sample command and regression command are stored in artifacts/evidence/verification.json. A full pass over iter_cases for medium_train called all four registered tools on each window, validated JSON serialization and counted input/tool statuses. It found no invalid projected observations. The single incomplete congestion view preserves the explicit null delay, and 700 partial witness views preserve empty neighboring-report arrays. Source archive hashing matched T03. The separately rerun six-split structural audit matched the saved manifest exactly. No inference model, seed or diagnostic scoring was used.

Runtime choices preserve missing scalar ancestors, reject malformed series as a whole, retain null-valued samples, and compare report age with window duration without treating this comparison as proof of staleness. These choices and coverage accounting are documented in DATA_CONTRACT.md. Next work is T06 or T08 while real inference remains pending on the GPU PC.

## T06 development run

T06-medium_validation-20261113T213937512660Z records the medium-validation run. Commands, source/archive hashes, independent metric checks and the eight-case hand fixture are in artifacts/baseline/verification.json. The model-free baseline is deterministic and requires one run per fixed configuration. The 101-candidate development search used only medium validation. Per-case runtime covers witness-tool execution and the rule; batch time also includes loading, prediction writing and scoring. No final test scores were inspected. The mock ledger loss metric remains T08.

## T23 final-source reconciliation

The report revised 29 October 2026 and final 15-slide deck replace the earlier project copies. Source hashes and the old Git revision are in artifacts/source_revision/assignment2_sources.json. Pre-revision audit/evidence verification records are preserved under artifacts/source_revision/prior_evidence. ASSIGNMENT2_CHANGES.md lists design, schema, numerical, experiment and document differences.

Contract version 2 retains the 18 causal paths and adds common observed-loss context, assigned causes and explicit coverage fractions. The source dataset and its membership hashes are identical to T03. The complete audit and training projection passed. T06 retained its selected threshold and was rechecked separately on medium validation, with identical predictions and quality metrics. Source-code hashes, all 27 test results and actual commands are in artifacts/source_revision/verification.json. Single-cause model outputs, deterministic arbiter and safeguarded debate remain pending under T07–T09 and now have revised acceptance checks. No final test diagnosis scores were inspected.

## T08 implementation decisions

T08-CONTROLLED-001 verifies deterministic components with controlled reports and synthetic fixtures. No model performance was measured. Numerical defaults await validation tuning. Citations support or oppose their own cause using a documented 0.5 own-score midpoint. Coverage is recomputed. Neighbor reports older than the window or lacking age cannot support witness citations. The gate exposes missing packet matching, clean-channel measurements and independence. Fresh conflicting monitors block the proxy gate.

The mock ledger uses caller-supplied rewards, a provisional 0.1 reputation penalty and Decimal balances. Retries are idempotent, conflicting retries fail, and updates are serialized with a lock. Failed execution defers reward without punitive withholding. The CLI uses one simulated reward unit. Policy details are in DECISION_RULES.md. Correction and the debate round remain T09.

## Dataset-fit review, 14 November 2026

A training-only diagnostic of monitor availability found 700 windows with zero neighboring watchdogs, 4,589 with one and 1,711 with two. Among 2,334 malicious training windows, 567 have two neighbors and 432 pass the current provisional T08 proxy. Thus the current gate can admit at most 18.51% of malicious training windows before any agent/arbiter checks. This measures gate eligibility, with no LLM predictions or final test scoring. The implementation chose two identified neighbors, which is stricter than the proposal's two-monitor condition. Review whether the local watchdog can qualify alongside a neighbor using observable visibility proxies, and evaluate this policy during T13. No policy or code was changed during this explanatory review.

The core four evidence views and three-way target match the supplied fields/labels. Packet matching, clean-channel evidence and measured monitor visibility remain unavailable. Relay self-reported queues may be false, so citation verification does not authenticate congestion. Mobility has useful observations but no separate mobility truth label. These limitations constrain the report's claims and comparison design.

## T24 targeted witness refinement

Policy version 2 counts a qualified local monitor plus one neighbor, or two qualified neighbors. Qualifying local evidence needs coherent positive-denominator counts and measured RSSI above the visibility cutoff. Current-window local age is derived rather than invented as a reported field. The source-type distinctness assumption is exposed in traces. A reliable local observation indicating forwarding can now contradict neighboring loss reports. All numerical thresholds remain provisional and were held fixed in the training comparison.

Malicious gate eligibility changed from 432/2334 to 1448/2334. Benign eligibility changed from 339/3500 to 1224/3500. These are gate permissions before agent and arbiter decisions. The comparison records gains and losses separately, because extra local evidence can also block previously eligible cases. Scripts, policy hashes and 45-test verification are in artifacts/refinements. The previous controlled review/policy were preserved there under prior, and the current controlled review still returns benign. The original dataset hash matches the T03 manifest. No final test diagnosis scoring or LLM calls occurred. Future refinements must be added to refinements.md.

## T11 supervised baseline development run, 15 November 2026

Run **T11-medium_validation-20261115T152752671487Z**, Codex assisting Damjan, is development selection for E1/B2, not final test measurement. The working tree is uncommitted; source hashes and base Git revision are recorded. See [protocol](RANDOM_FOREST.md) for exact commands, search space, features and results. The run manifest records environment/config/archive/source hashes, expected/predicted/failed counts, seeds and command.

CPU measured with Get-CimInstance Win32_Processor: 11th Gen Intel Core i7-1165G7 @ 2.80GHz, four cores/eight logical processors. The forest uses one worker and seed 42. Python 3.11.9 and pinned scikit-learn/NumPy/joblib versions are recorded in the manifest and requirements.txt. NumPy/joblib are declared direct dependencies; pip check passes. No LLM, prompt, tokens or GPU inference were involved. The PDF reader for inspecting final-report sections 7/8 was installed only under ignored artifacts/local/pdf_reader; it is not a runtime dependency.

All six supplied partitions remain intact. Training uses only medium_train labels and permitted observables; the 7,000 training IDs and 1,000 validation IDs are saved in rf_config.json. Expected/predicted/failed validation counts are 1,000/1,000/0. Eight-candidate selection took 61.72 seconds; subsequent validation took 45.04 seconds including loading, writing and scoring. The selected pipeline, imputer statistics, missing indicators, 37-feature order/provenance, full search, predictions, metrics and hashes are under artifacts/random_forest/validation.

The saved pipeline replay reproduced every validation probability and label. Independent scikit-learn metrics and common scoring agree. Tests cover leakage boundaries, monitor permutation/duplicates, zero versus missing, wrapped headings, training-only imputation, selection failure and contract mismatch. Invalid-cap CLI and corrupted-model checks passed. All 51 suite checks passed. Verification command: `.\.venv\Scripts\python.exe scripts/verify_random_forest.py`.

Refinement R20 records numeric summaries, training-fitted imputation, neighbor deduplication, provisional 5% FAR selection and the three-class supervised target. No final test diagnosis scores were inspected. B2 is ready for E1 through its saved-model run command; common resume/integration remain T10, final freeze T13. Existing T06/witness results are unaffected. Damjan owns this baseline work, prepared with Codex assistance; no contribution from other listed members is claimed.

### T11 training accuracy diagnostic, 15 November 2026

Codex assisting Damjan measured the saved forest on its original 7,000 medium training windows, without refitting. Run T11-training-diagnostic-20261115T154035Z predicted 7,000/7,000 correctly (100% training accuracy), with zero failures, in 24.40 seconds including loading and scoring. Model/config/archive hashes, procedure and environment are in [training diagnostic](artifacts/random_forest/training_diagnostic.json). This is resubstitution accuracy; validation accuracy remains 91.9%. No test data or configuration changes. The 8.1 percentage-point gap warrants checking generalization and complexity before T13; it does not establish test performance. Next step remains T02 or the separately proposed training-only feature analysis.

## T25 feature information and uncertainty study, 15 November 2026

**Run ID:** T25-20261115T154833023580Z. **Operator:** Codex assisting Damjan (owner). **Purpose:** exploratory E1/B2 development, not final evaluation. **Revision:** base Git revision plus uncommitted source hashes are in run_manifest.json. **Configuration:** configs/feature_study.json, fixed T11-reference 200-tree settings, RF seed 42, one worker, three row-stratified training-only folds (split seed 42), MI seeds 42/43/44, five permutation repeats per group/fold. These are internal fold comparisons, not stochastic main-run repetitions. No prompts, LLM calls/tokens or GPU were used. Reference settings were previously selected on validation; this is not nested evaluation.

**Command:** `.\.venv\Scripts\python.exe -u -m iov_diagnosis.feature_study --config configs/feature_study.json --output-dir artifacts/feature_importance/training_cv`. PowerShell captured output with `2>&1 | Tee-Object -FilePath artifacts/local/T25-console.log`; a copy is retained in artifacts/feature_importance/console.log. Verification and plotting commands are in FEATURE_IMPORTANCE.md. **Hardware:** laptop Intel Core i7-1165G7, CPU, Python 3.11.9; actual library versions and source/config/archive hashes are in the manifest. **Runtime:** 582.114 seconds including loading, fitting, permutation, retraining and output generation.

**Accounting:** all 7,000 original medium_train cases have exactly one held-out prediction in each of 24 conditions; 72 forests, 345 permutation evaluations, zero failed cases/fits. All six supplied partitions remain intact and the archive hash matches T03. Neither validation nor test cases were loaded. Fold IDs, group/source-path definitions, numeric feature specs, MI by seed/fold and shuffled labels, all permutation metrics, fold/pooled removal metrics, per-case probabilities/entropy, baseline common-scoring output and RESULTS.md are under artifacts/feature_importance/training_cv. Plot provenance links generated figures to the run. Tests and CLI failure output are retained with verification.json.

**Outcome:** baseline OOF macro-F1 0.901847, accuracy 91.14%, FAR 152/3,500 (4.34%), malicious recall 2,101/2,334 (90.02%), predictive entropy 0.682060 bits. Individual removal leaders are queue occupancy (3.64 F1 points), queue drops (3.12) and forwarding delay (2.70). Removing both queue fields costs 9.74 points and adds 0.175852 entropy bits. Removing all forwarding counters raises FAR to 455/3,500 (13%) despite a smaller 2.75-point F1 loss. Neighbor-summary removal gains 0.52 points in aggregate with substantial fold variation. Full metrics, denominators, negative effects and interpretation limits are in FEATURE_IMPORTANCE.md and generated tables.

**Verification:** `.\.venv\Scripts\python.exe scripts/verify_feature_study.py` passed all artifact/source/original-archive hashes, fold coverage, all 24 common-scorer comparisons, probability normalization/order, per-case entropy and condition counts. The full suite passed 59 tests. A nontraining configuration was rejected before archive/output access. Scikit-learn emitted dtype warnings for fractional median values in discrete MI features; the retained log and added categorical-encoding equivalence regression establish the intended category-counting result. No warnings were silently discarded from the run. Figures were generated with standard matplotlib and visually inspected.

**Protocol/refinement:** R21 records this user-requested extension and distinguishes marginal MI, fixed-model permutation, retrained removal and uncalibrated predictive entropy. Small LOFO effects can reflect correlated features and altered random feature sampling, not just information loss. Row-stratified CV is not a claim about unseen relays. **Affected results:** none superseded; T11's model, validation metrics, evidence contract and arbiter remain unchanged. **Next:** T13 explicitly retains features or validates a small predeclared shortlist before freeze. Agent evidence, including neighbor ages and witness checks, must not be pruned merely because RF summaries appear replaceable. T02 remains the pipeline dependency. This work was completed with Codex assistance; no contributions from other listed members are claimed.

## T26 RF regularization development experiment, 15 November 2026

**Run:** T26-20261115T165440366915Z. **Operator:** Codex assisting Damjan. **Purpose:** E1/B2 development selection, not independent validation or final test evaluation. **Revision:** base 9f4b9c9a2af1a534c43cebc45aed2804cb78d1b5, uncommitted implementation identified by source hashes in the run manifest. **Config:** configs/rf_regularization.json saved before execution; 66 candidates consisting of reference, 17 one-parameter controls and 48 combinations sampled with seed 42. RF seed 42, one CPU worker, one deterministic run per setting. All 37 numeric features and training-fitted missing indicators retained. No prompts, LLM tokens/calls or GPU inference.

**Command:** `.\.venv\Scripts\python.exe -u -m iov_diagnosis.rf_regularization --config configs/rf_regularization.json --output-dir artifacts/random_forest/regularization`. Console captured using `2>&1 | Tee-Object -FilePath artifacts/local/T26-console.log`, copied to the run folder. **Hardware:** laptop Intel Core i7-1165G7; Python/library versions, archive/contract/config/source hashes and exact command are in run_manifest.json. **Elapsed:** 489.254 seconds including loading, all fits, train/validation prediction/scoring and selected-model persistence/replay. **Counts:** 7,000 training cases, 1,000 validation cases, 66/66 completed candidates, zero failed candidates, 1,000 selected-model predictions and zero prediction failures. The original archive hash matches T03 and no final test cases were loaded.

The run folder stores case lists, complete candidate plan/metrics, raw validation labels/probabilities for every candidate, training accuracy gaps, fitted mean tree depth/node counts, selected model/configuration, raw selected predictions, common-scoring outputs, all ranked results and a summary. The original reference exactly reproduces all T11 validation labels and probabilities. Original T11 model/configuration/results and T25 reference analyses are preserved; T25 was not rerun on the new settings.

**Selection:** best validation macro-F1 under FAR <= 5%, followed by lower FAR, smaller accuracy gap, fewer trees and earlier index. Candidate 7 wins: 200 trees, unlimited depth, minimum leaf size 2, split size 2, sqrt features, full bootstrap, no class weighting or pruning, seed 42. Training accuracy 6,992/7,000 (99.886%), validation 920/1,000 (92.0%), gap 7.886 points, macro-F1 0.911633, FAR 12/501 and malicious detection 298/334. Original gap was 8.100 points and macro-F1 0.909656. The gain is small; selected log loss/Brier values are slightly worse than the reference. A smaller gap is not proof of resolved overfitting.

**Alternative:** candidate 11 changes only minimum split size to 20. Training accuracy 6,831/7,000 (97.586%), validation 920/1,000, gap 5.586 points, macro-F1 0.910007, FAR 11/501 and malicious detection 300/334. Its predictions/settings are saved but its fitted model was not separately persisted. It offers a different regularization/fairness trade-off; it is not substituted for the declared macro-F1 winner. Tree-count-only reductions to 25/50/100 lowered validation F1. Full ranked values and interpretation are in RF_REGULARIZATION.md.

**Checks:** `.\.venv\Scripts\python.exe scripts/verify_rf_regularization.py` passed all listed artifact/source/config/archive hashes, independent common rescoring of all 66 candidates, candidate-plan/selection replay, original-reference equality, selected-model serialization/probability replay, train-only medians and training accuracy. The full suite passed 62 tests. Invalid-budget CLI failed before reading an absent archive or creating outputs; tests/failure logs are preserved. R23 records the user-authorized scope extension. Repeated use of medium validation is disclosed as exploratory selection with potential optimism. T13 records the final model/config choice and freeze; all features stay available. No other team member contributions are claimed for this Codex-assisted work.

## Ownership update, 15 November 2026

The user superseded the earlier solo allocation: friends handle everything requiring GPU, while Damjan handles the other work. GPU-team individual names are pending; the earlier 14-November coordination table and solo-work references are historical. Current ownership is in TASKS.md and GPU_HANDOFF.md. This is allocation, not proof of contribution. Existing historical contribution records remain unchanged. Damjan owns implementation, mocks, CPU baselines, analysis, freeze review and integration; GPU operators own setup, live inference, timing and real-model experiment execution. Mixed tasks keep their original live acceptance requirements. T05 can start laptop implementation before T02 finishes; no such implementation was started in this allocation-only session. T13/fixed split/scoring boundaries still apply to everyone. No messages were sent to friends and no new GPU run was executed.

## Git snapshot preparation, 15 November 2026

At the user request, Codex prepared the current version for origin/main. Fetch found no incoming changes; all 62 unit tests passed. The snapshot includes code, locked dependencies, plans, the revised project-authored report/deck, fitted RF pipelines and derived experiment evidence. The supplied archive, course brief, local environment/logs and raw projected observation exports/threshold records carrying source counts are excluded through .gitignore; all remain on disk and can be regenerated from authorized course inputs. No model, feature setting, experiment result or task-completion claim changed. Push outcome is reported in the chat; commit identity is available from Git history. Next implementation task remains T05 on the laptop, alongside the GPU team's T02.

The snapshot adds .gitattributes to disable automatic newline conversion so source/artifact SHA-256 values remain stable across checkouts; generated SVG spacing is retained to preserve its recorded figure hash.
