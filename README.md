# IoV Forwarding Diagnosis

COSC 630/788 Advanced Computer Networks · Track 1, Collaborative Diagnosis Agents

Given one relay observation window, can four specialists distinguish malicious forwarding from benign loss more reliably than one agent with the same model and evidence? The system will return **benign**, **malicious**, or **insufficient evidence**, with references to the observations that support its decision. False accusations against honest relays are a primary outcome.

## Start here

| File | Use it for |
|---|---|
| [Implementation plan](PLAN.md) | Day-by-day milestones, system design, experiments, scoring and submission criteria |
| [Task board](TASKS.md) | Owners, due dates, dependencies, acceptance checks and current status |
| [Refinements](refinements.md) | Changes from the final Assignment 2 proposal, reasons and validation status |
| [Project log](PROJECT_LOG.md) | Decisions, risks, dated work, experiment records and actual contributions |
| [Validation and freeze protocol](EXPERIMENT_PROTOCOL.md) | T13 candidate definitions, ID-only manifests, readiness evidence and frozen run configuration tooling |
| [Demo and replay](DEMO.md) | T19 local interactive playback, explicit mock/live training capture and Osama's rehearsal handoff |
| [Contributor instructions](AGENTS.md) · [Claude instructions](CLAUDE.md) | How to pick up work and leave a verifiable handoff |

**Current state, 17 November 2026 (Dubai).** Damjan owns laptop development, CPU baselines and analysis; Osama owns GPU setup and real-model inference. T01 awaits the portal cutoff. T02 is approved: laptop readiness and Osama's real GPU-PC setup/inference records passed [review](artifacts/setup/T02_review.json). T05/T07/T09/T10/T12 live acceptance is complete. T13 v2 scope/sharding/merge tooling preserves existing validation signatures; final freeze remains pending validation evidence and configuration decisions. T19 laptop demo/replay is verified with the current 141-test suite and browser QA; Osama's live/slide rehearsal remains pending. T03/T04/T06/T08/T11/T23/T24/T25/T26 are complete; the selected full-feature T26 forest has validation macro-F1 0.911633 and FAR 12/501. Final configuration freeze remains T13. The internal target is a submission-ready package on **Saturday 21 November**. The course brief pairs Monday with 22 November, which falls on Sunday. See [GPU handoff](GPU_HANDOFF.md).

**Independent GPU workflow, 16 November:** Osama checks the documented acceptance evidence, closes his GPU milestones and continues without waiting for Damjan's approval. He waits only for a missing prerequisite from Damjan's work, such as code, an extension or the T13 frozen configuration/case manifests. He can prepare training acceptance/pilot cases and finish T12's timing/forecast himself. Full details and the dependency map are in [GPU_HANDOFF.md](GPU_HANDOFF.md). The freeze remains required before test runs.

## Source materials

The Assignment 2 report and deck are the final supplied revision, dated 29 October 2026. [The revision comparison](ASSIGNMENT2_CHANGES.md) lists the changes and implementation impacts.

- [Final project specifications](Final_Project_Specifications.pdf)

- [Assignment 2 report](Assignment%202/Assignment2_Report_Full.pdf) and [slides](Assignment%202/IoV_Forwarding_Diagnosis.pptx)

- The supplied archive is `Monitoring-Dataset 2.zip` at the repository root. Its six JSONL files are under `Monitoring-Dataset/` inside the archive. Obtain it through the course if it is absent from a checkout. Preserve the supplied partitions.

## Running the project

The T19 laptop demo now captures the existing training workflow and exports a standalone, offline HTML replay with evidence, own-cause reports/checks, correction/debate and the recorded final outcome. All 141 tests and desktop/mobile/browser-control checks passed. It preserves current inference fingerprints. [Commands and live rehearsal requirements](DEMO.md).

The evidence loader and four role-scoped tools are implemented. Keep the supplied archive at the repository root. T05 provides a one-specialist smoke CLI with validated mock traces; Osama's real-model acceptance remains pending. T18 will record evaluation and trace-replay commands, measured runtime and known limitations here. The demo starts from training case MEDIUM_01210.

## Python setup on Windows

Use Python 3.11 or newer. Run these commands from the project root. The script creates .venv, installs dependencies, checks compatibility, writes resolved versions to requirements.txt, and records the environment. Subsequent installations use requirements.txt when present.

```powershell

.\scripts\setup.ps1 -Python python

```

The laptop's default Python is 3.9.11. Its verified Python 3.11 interpreter can be selected explicitly.

```powershell

.\scripts\setup.ps1 -Python 'C:\Users\damja\AppData\Local\Programs\Python\Python311\python.exe'

```

Dependency installation succeeded on 14 November. All seven direct dependency imports passed, pip check found no broken requirements, and requirements.txt records the resolved versions. Copy or commit requirements.txt when transferring code to the GPU PC. Setup retains full installation logs at artifacts/local/pip-install.log for future troubleshooting.

To inventory the environment again, use this tested command.

```powershell

.\.venv\Scripts\python.exe scripts/check_environment.py --output artifacts/local/environment.json

```

It returns exit 1 when Python or dependency checks fail. Without --inference, the laptop check permits an unavailable Ollama server once development dependencies work. See the [setup record](PROJECT_LOG.md#t02-environment-setup) and [approved T02 review](artifacts/setup/T02_review.json) for laptop readiness and Osama's completed GPU-PC setup check.

## GPU PC setup and real model check

Clone or copy the project, run the Python setup using that machine's interpreter, and place the original data archive in its root. Install and start Ollama, then run these commands on that PC.

```powershell

ollama pull qwen3.5:9b

.\.venv\Scripts\python.exe scripts/check_environment.py --inference --output artifacts/local/gpu-environment.json

```



On 16 November the GPU PC's dependency environment was verified ready. That PC had only Python 3.15, which cannot install the lock, so Python 3.11.9 was added per user first:

```powershell
winget install --id Python.Python.3.11 --exact --scope user
```

The model pull and --inference check passed on the GPU PC on 16 November with Ollama 0.40.16 and qwen3.5:9b Q4_K_M; see the [inference record](artifacts/setup/gpu-pc-inference.json). The saved records were approved for T02 after 18 checks passed; the review also rejected four synthetic failure variants. Reproduce the saved-evidence review locally with:

```powershell
.\.venv\Scripts\python.exe scripts/review_gpu_setup.py
```

The review makes no GPU requests and retains the original records unchanged. It validates setup's tiny JSON response, recorded identity, imports, config and usage; it does not measure diagnosis or throughput. The CLI was absent from the checker's PATH, while the HTTP server/inference worked. T05 owns training-case diagnosis. [configs/local.json](configs/local.json) uses setup output limit 512; the later diagnosis config uses 1024 and still needs live acceptance. The checker excludes hidden model reasoning.

Ollama's official model listing provides the qwen3.5:9b tag. The checker uses the documented model and chat APIs. [Model listing](https://ollama.com/library/qwen3.5:9b) · [Chat API](https://docs.ollama.com/api/chat) · [Model metadata](https://docs.ollama.com/api/tags) · [Running models](https://docs.ollama.com/api/ps)

## Dataset audit and selected evidence

The six original partitions contain 11,000 windows. The [data contract](DATA_CONTRACT.md) defines permitted fields, source trust, missingness and scoring-only labels. The [audit summary](artifacts/data/DATA_AUDIT.md) reports counts and overlap. The [manifest](artifacts/data/dataset_manifest.json) records hashes and structural checks.

To regenerate these audit outputs without changing the source archive, run the following from the project root.

```powershell

.\.venv\Scripts\python.exe scripts/audit_dataset.py

.\.venv\Scripts\python.exe -m unittest discover -s tests -v

```

## Inspect a case on the laptop

The following verified command exports the four specialists' permitted observations, summaries, missingness and source references.

```powershell

.\.venv\Scripts\python.exe -m iov_diagnosis --split medium_train --case-id MEDIUM_01210 --output artifacts/evidence/MEDIUM_01210.json

```

Add --role witness to export only that specialist's view. The [sample output](artifacts/evidence/MEDIUM_01210.json) contains prepared evidence. The T05 adapter is implemented; its real-model check remains pending with Osama. The [data contract](DATA_CONTRACT.md#runtime-evidence-api) documents the four callable tool interfaces and error statuses. The evidence tools include the common loss summary and assigned cause from the final report. T23 rechecked all 7,000 training windows and passed 27 suite checks. See [verification](artifacts/evidence/verification.json).

## Threshold baseline and evaluation

The [baseline protocol](BASELINE_EVALUATION.md) documents threshold selection, failure accounting and the initial validation results. The selected cutoff is 0.75 under a provisional 5% false-accusation cap. Validation macro-F1 is 0.480979, with 12/501 false accusations and 142/334 missed malicious cases. These are development results.

```powershell

.\.venv\Scripts\python.exe -m iov_diagnosis.baseline tune --max-far 0.05 --output-dir artifacts/baseline/validation

```

[Selected config](artifacts/baseline/validation/threshold_config.json) · [Validation metrics](artifacts/baseline/final_source_recheck/metrics.json) · [Verification](artifacts/baseline/verification.json)

## Deterministic report review

[Decision rules](DECISION_RULES.md) document the implemented verifier, arbiter and simulated ledger, with provisional settings and witness-gate limitations. The [controlled review](artifacts/decision/MEDIUM_01210_review.json) uses synthetic specialist reports over a real training case. All 37 suite checks passed. Live model reports remain T05/T07. The exact review command is in the decision rules.

The witness gate now permits a qualified local watchdog plus a neighbor under policy v2. [The refinement register](refinements.md) records all adaptations from the final proposal and the training-only eligibility comparison. The latest suite passes 141 checks, including T09/T10 workflows, T13 freeze/merge and T19 capture/replay integrity, uncertainty/failure and safe HTML projection.

## Random forest baseline (B2)

T11 is implemented and verified on medium train/validation. The selected 200-tree forest scores 0.909656 macro-F1 and 91.9% accuracy on validation, with 12/501 false accusations and 298/334 malicious detections. These are development selections; final test scoring awaits T13. The saved model includes training-fitted median imputation and missing indicators.

```powershell

.\.venv\Scripts\python.exe -m iov_diagnosis.rf_baseline tune --max-far 0.05 --output-dir artifacts/random_forest/validation

.\.venv\Scripts\python.exe -m iov_diagnosis.rf_baseline run --split medium_validation --model-dir artifacts/random_forest/validation --output-dir artifacts/local/rf-validation-replay

```

[Protocol, feature representation and results](RANDOM_FOREST.md) · [Verification](artifacts/random_forest/verification.json). B2 is integrated into the [T10 batch runner](BATCH_RUNNER.md); final evaluation awaits T13 freeze.

## Feature importance and removal uncertainty

T25 is complete: mutual information, grouped permutation importance, and source/bundle removal with retraining on three folds entirely inside medium_train. Queue fields and forwarding delay lead the removal ranking; forwarding counters are particularly important for limiting false accusations. All 59 checks pass. T11 remains the full-feature model; feature-subset validation and the retain/prune decision belong to T13.

```powershell
.\.venv\Scripts\python.exe -u -m iov_diagnosis.feature_study --config configs/feature_study.json --output-dir artifacts/feature_importance/training_cv
.\.venv\Scripts\python.exe scripts/verify_feature_study.py
.\.venv\Scripts\python.exe scripts/plot_feature_study.py
```

The main command requires a fresh/empty output directory. [Protocol, results and interpretation](FEATURE_IMPORTANCE.md) · [Full rankings](artifacts/feature_importance/training_cv/RESULTS.md) · [Verification](artifacts/feature_importance/verification.json).

## RF regularization follow-up

T26 compared 66 full-feature configurations. The selected development model keeps 200 trees and increases minimum leaf size to 2: validation macro-F1 0.911633, accuracy 92.0%, FAR 12/501. The original T11 model is preserved; gains are small and final freeze remains T13. A split-size-20 alternative has a smaller training/validation gap and FAR 11/501. [Complete comparison and interpretation](RF_REGULARIZATION.md).

```powershell
.\.venv\Scripts\python.exe -u -m iov_diagnosis.rf_regularization --config configs/rf_regularization.json --output-dir artifacts/random_forest/regularization
.\.venv\Scripts\python.exe scripts/verify_rf_regularization.py
```

Use a new/empty directory for a new search. The selected fitted pipeline and configuration are in artifacts/random_forest/regularization; original artifacts remain in artifacts/random_forest/validation. [Verification](artifacts/random_forest/regularization/verification.json).

## Live model runs on the GPU PC (verified 16 November)

Osama's GPU PC (RTX 3090, Ollama 0.40.16, qwen3.5:9b Q4_K_M) has run the live T05, T07, T09 and T10 commands on medium_train. Each needs the T02 record from `scripts/check_environment.py --inference` and a fresh output folder.

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.diagnose --split medium_train --case-id MEDIUM_01210 --role congestion --environment artifacts/local/gpu-environment.json --output-dir artifacts/local/T05-live-smoke
.\.venv\Scripts\python.exe -m iov_diagnosis.specialists --split medium_train --case-id MEDIUM_01210 --environment artifacts/local/gpu-environment.json --output-dir artifacts/local/T07-live
.\.venv\Scripts\python.exe -m iov_diagnosis.collaborate --split medium_train --case-id MEDIUM_01210 --environment artifacts/local/gpu-environment.json --output-dir artifacts/local/T09-live
Set-Content -LiteralPath artifacts/local/T10-T12-cases.json -Encoding utf8 -Value '["MEDIUM_00486","MEDIUM_01210","MEDIUM_06968","MEDIUM_00009","MEDIUM_01688","MEDIUM_00948","MEDIUM_00261","MEDIUM_00433","MEDIUM_07769","MEDIUM_05679","MEDIUM_06584","MEDIUM_06069","MEDIUM_08149"]'
.\.venv\Scripts\python.exe -m iov_diagnosis.batch --cases artifacts/local/T10-T12-cases.json --methods threshold random_forest single_agent collaborative verifier_off --repeats 2 --environment artifacts/local/gpu-environment.json --output-dir artifacts/local/T10-T12-live
.\.venv\Scripts\python.exe -m iov_diagnosis.batch_score --run-dir artifacts/local/T10-T12-live
```

Records: [T05](artifacts/model_adapter/T05_live_acceptance.json) · [T07](artifacts/specialists/T07_live_acceptance.json) · [T09 v2](artifacts/orchestration/T09_v2_live_acceptance.json) · [T10/T12 timing and forecast](artifacts/batch/T10_T12_live_acceptance.json). These are development checks on training data, not test performance.

## Repository snapshot contents

The Git snapshot includes implementation, locked dependencies, project-authored Assignment 2 report/deck, plans, fitted RF models and generated evaluation artifacts. The supplied dataset archive, course brief, virtual environment, local logs/caches and raw observation exports (including threshold records carrying source counts) stay local. Some links to those local evidence outputs become available after regeneration with the course archive; use the documented evidence/audit/baseline commands. Obtain course inputs through authorized course access. The current snapshot passed all 62 unit tests; GPU inference remains pending.

## Single-specialist adapter smoke (T05)

Damjan's implementation is verified with synthetic responses; Osama owns the real-model run. All 73 tests pass. Use a fresh/empty output directory. Mock usage is synthetic, not inference performance. The existing evidence-export entry point is unchanged.

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.diagnose --split medium_train --case-id MEDIUM_01210 --role congestion --mock-response tests/fixtures/ollama_abstain.json --output-dir artifacts/local/T05-mock-smoke
.\.venv\Scripts\python.exe scripts/verify_model_adapter.py
```

[Implementation, replay and Osama's pending live command](MODEL_ADAPTER.md) · [Verification](artifacts/model_adapter/verification.json). T05 remains open for real inference; a specialist report is not a final relay verdict.

## Four-specialist first round (T07)

Damjan's laptop workflow is implemented and mock-verified: separate link, congestion, mobility and witness reports with the shared loss context, own evidence/citations, exact coverage checks and retained failure statuses. It makes no final relay verdict; T09 adds correction/debate and integrated arbitration. Osama's live-model acceptance is pending.

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.specialists --split medium_train --case-id MEDIUM_01210 --mock-reports artifacts/decision/controlled_reports.json --output-dir artifacts/local/T07-mock
.\.venv\Scripts\python.exe scripts/verify_specialists.py
```

Use a fresh output folder per attempt. Mocks are integration evidence, not measured model accuracy/throughput. All 82 suite tests pass. [Behavior, artifacts and Osama's pending command](SPECIALISTS.md) · [Verification](artifacts/specialists/verification.json).

## Bounded collaborative workflow (T09)

Damjan's LangGraph implementation is mock-verified: one correction per role at most, one strict-margin debate, filtered/frozen peer context, own-view re-verification and score rollback, final deterministic arbitration and simulated ledger. It bounds calls/turns, conservative token reservations and local response waiting; unresolved execution/budget failures yield no verdict or punitive loss. Osama's real-model integration remains pending.

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.collaborate --split medium_train --case-id MEDIUM_01210 --mock-reports artifacts/decision/controlled_reports.json --output-dir artifacts/local/T09-mock
.\.venv\Scripts\python.exe scripts/verify_orchestration.py
```

Use a fresh/empty output directory. Mock results are not inference accuracy or throughput. T09's original checkpoint passed 100 tests; the current T10 suite passes 114. [Rules, limits and Osama's pending command](ORCHESTRATION.md) · [Verification](artifacts/orchestration/verification.json).

## Matched batch runner (T10)

The laptop implementation supports threshold, saved random forest, single-agent, collaborative and verifier-off methods. CPU baselines run once; LLM methods share configured model/settings/cases and run the requested repetitions. Atomic outcomes and trace checks permit resume without repeated calls, including retention of failed/interrupted results. Scoring is a separate command with no inference access to hidden labels.

```powershell
New-Item -ItemType Directory -Force artifacts/local | Out-Null
Set-Content -LiteralPath artifacts/local/T10-cases.json -Value '["MEDIUM_01210"]' -Encoding utf8
.\.venv\Scripts\python.exe -m iov_diagnosis.batch --cases artifacts/local/T10-cases.json --methods threshold random_forest --output-dir artifacts/local/T10-cpu
.\.venv\Scripts\python.exe -m iov_diagnosis.batch_score --run-dir artifacts/local/T10-cpu
.\.venv\Scripts\python.exe scripts/verify_batch.py
```

The original T10 laptop checkpoint passed 114 tests; live T10/T12 acceptance is now Done, and the v2 suite passes 132 tests. Final test execution still requires the published T13 freeze. [Method definitions, resume/failure semantics and live command](BATCH_RUNNER.md) · [Verification](artifacts/batch/verification.json).

## Validation preparation (T13)

**17 November v2:** T10/T12 are Done. The compute plan now uses three main E1/E4 repetitions and single-pass exploratory E1 on the secondary splits, with two disjoint GPU halves per test split. CPU baselines remain once; all supplied cases are retained. Preparation emits fourteen jobs and twelve eventual evaluation markers. Both original validation signatures and the inference configuration ID remain unchanged, so preserve/reuse matching validation results. All 132 tests pass; no inference code/prompt/current policy changed. Final freeze still waits on validation/configuration decisions and a refreshed budget. The forecast is about 42.4 GPU-hours for remaining tests with allowance, subject to actual runtime; see the slower proxy and limitations in [the current workflow](EXPERIMENT_PROTOCOL.md).

```powershell
.\.venv\Scripts\python.exe scripts/prepare_protocol.py prepare --output-dir artifacts/local/T13-v2
.\.venv\Scripts\python.exe scripts/prepare_protocol.py check --prepared artifacts/local/T13-v2 --readiness artifacts/local/T13-v2/readiness.template.json
```

The initial check remains pending (exit 2). [V2 verification](artifacts/protocol/sharding/verification.json) includes unchanged validation signatures and synthetic freeze/merge/score checks. The v1 checkpoint below is historical; use fresh v2 directories and receipts.

The laptop tooling prepares the core E1/E4 validation and evaluation definitions, all original ordered case-ID manifests and ten exact CPU/GPU runner protocols. It does not run inference or create an official freeze. The current suite passes 125 tests, including synthetic success/refusal/drift checks for the freeze tooling.

```powershell
.\.venv\Scripts\python.exe scripts/prepare_protocol.py prepare --output-dir artifacts/local/T13-preparation
.\.venv\Scripts\python.exe scripts/prepare_protocol.py check --prepared artifacts/local/T13-preparation --readiness artifacts/local/T13-preparation/readiness.template.json
```

Use a new destination if it exists. The initial check intentionally exits 2 with missing evidence/decisions. T10/T12, full validation outputs and resolved candidate choices are required before producing final markers. Osama can continue T10/T12 on his fixed revision; no inference code, prompt or current model/policy config changed for this preparation. [Protocol and complete workflow](EXPERIMENT_PROTOCOL.md) · [Verification](artifacts/protocol/verification.json).

## Interactive saved-run demo (T19)

```powershell
.\.venv\Scripts\python.exe scripts/demo.py run --mode mock --case-id MEDIUM_01210 --mock-reports artifacts/decision/controlled_reports.json --output-dir artifacts/local/T19-mock
.\.venv\Scripts\python.exe scripts/demo.py replay --run-dir artifacts/local/T19-mock/source --output-dir artifacts/local/T19-replay
```

Open replay/index.html within the capture folder, or index.html in the replay destination. The page runs without a model/server/archive, with case selection and step/slider/play controls. It checks source integrity before export, distinguishes completed uncertainty from execution failure and retains unknown usage. It makes no inference or ledger writes during playback. No current prompts/policy/model settings changed. [Full mock/uncertain/failure rehearsal and live command](DEMO.md), [verification](artifacts/demo/verification.json).

## OpenRouter transport (T27, Phase 1)

An optional second transport runs the unchanged specialist, collaborative, verifier-off and single-agent code against `deepseek/deepseek-v4.1-flash-1017` on OpenRouter. It lives in `iov_openrouter/`, outside the hashed `iov_diagnosis` package. Design, limits and open decisions are in [OPENROUTER_ADAPTER.md](OPENROUTER_ADAPTER.md); checks are in [verification](artifacts/openrouter/verification.json). The key is read from `OPENROUTER` in the environment or the ignored `.env`.

Verified 23–24 November on macOS (use `.venv\Scripts\python.exe` on Windows):

```bash
.venv/bin/python -m unittest discover -s tests -p test_openrouter.py
.venv/bin/python -m iov_openrouter.check --output artifacts/local/openrouter-environment.json --inference
.venv/bin/python -m iov_openrouter.run collaborate --case-id MEDIUM_01210 --environment artifacts/local/openrouter-environment.json --allow-data-egress --output-dir artifacts/local/T27-collaborate
```

The tests use simulated HTTP only. The preflight reads OpenRouter's listings and key status and, with `--inference`, makes three billed calls on a synthetic window; it sends no course data. The runner modes are `specialist`, `specialists`, `collaborate` (optionally `--verifier-off`) and `single`, on `medium_train` only. A case run sends that case's observations to OpenRouter and the pinned provider and requires `--allow-data-egress`. Use a new output path each time.

Batches reuse the unchanged batch runner (development splits only, one process per disjoint case list), then merge and score once over all cases:

```bash
.venv/bin/python -m iov_openrouter.batch --split medium_validation --cases cases_00.json --environment artifacts/local/openrouter-environment.json --allow-data-egress --output-dir artifacts/local/run/shard_00
.venv/bin/python -m iov_openrouter.merge --shards artifacts/local/run/shard_00 artifacts/local/run/shard_01 --expected-cases cases.json --output-dir artifacts/local/run/merged
.venv/bin/python -m iov_openrouter.compare --merged artifacts/local/run/merged --output artifacts/local/run/comparison.json
```

Run 24 November: a 13-case training pilot and one declared pass over all 1,000 `medium_validation` cases. Results and their limits are in [OPENROUTER_RESULTS.md](OPENROUTER_RESULTS.md). They are development estimates. API results are a different model on different infrastructure and are not pooled with the GPU runs.
