# Laptop / Osama handoff

Ownership updated 15 November 2026 by the user. Damjan handles laptop work; Osama owns all GPU setup and real-model inference. This allocation supersedes the earlier solo plan, without assigning completed contributions to anyone else.

| Damjan: laptop / CPU | Osama: GPU |
|---|---|
| Model adapter, CLI, schema, error handling, mocked tests (T05) | Install/serve pinned model and perform real environment check (T02) |
| Specialist prompts, role isolation, deterministic rules, orchestration (T07/T09) | Run real specialist/integration training cases (T05/T07/T09) |
| Comparator, runner, resume, CPU baselines (T10) | Execute matched real-model smoke checks and timing pilot (T10/T12) |
| Prepare configs/case lists; review validation results and freeze (T13) | Execute agreed model-side validation runs; return raw outputs (T13) |
| Run CPU baselines, score/reconcile/analyze experiments (T14-T17) | Execute frozen full/single/ablated and approved additional LLM runs (T14-T16) |
| Documentation, demo/replay, paper and release integration (T18-T21) | Supply model-side reproduction/live demo, hardware details and traces (T18/T19) |

T05 laptop implementation passed 73 tests and mock CLI/replay checks. Its real training-case acceptance requires T02 and returned GPU evidence. Similar mixed tasks can be built with mocks, but stay open until required real runs pass. Mock results are not model performance. Mock evidence will be kept separate from Osama's pending real-inference acceptance.

## Continue without approval (16 November update)

Osama and his assistant may run, validate and close GPU milestones independently. **Do not wait for Damjan to approve a successful run or task.** Check the documented acceptance evidence, save it, update the task/log and proceed. Later review by Damjan is a nonblocking cross-check. The existing live acceptance requirements still apply; a process exiting successfully alone does not establish all checks passed.

T02 is Done and T05 is Ready. Follow T05 → T07 → T09 → T10, then finish T12 timing/forecast. The required laptop implementations already exist. Osama can select and record suitable training cases for missing-evidence/correction/debate checks and the timing pilot; he does not need Damjan to send a bespoke case list for these development checks. Use the versioned settings, retain failures, and record a fixed case list shared across compared methods. Routine execution, evidence validation and documented compute/fallback decisions within PLAN.md do not need permission.

| GPU work | Actual prerequisite from Damjan |
|---|---|
| T05/T07/T09/T10 live acceptance | Existing laptop code is available. Wait only if a discovered defect requires a missing code fix; other ready work can continue. |
| T12 timing and compute forecast | None beyond the implemented methods and their acceptance. Osama measures and computes the forecast; Damjan can cross-check it later. |
| T13 model-side validation | Use the published validation settings/scope; Osama can prepare matched case lists from that scope. Wait only for a missing required configuration/implementation decision from Damjan's work. Return evidence as it completes; no separate approval is needed. |
| T14/T15 frozen GPU evaluations | Damjan's published T13 frozen configuration/protocol and case manifests. Once available and checked, start without requesting approval. CPU baseline/reconciliation work can proceed separately. |
| T16 extensions | The particular extension's implementation/configuration and frozen experiment definition; do not wait for unrelated extensions. |
| T18/T19 reproduction/demo | The particular reproduction/demo/replay implementation or published artifact needed by that step. Existing model-side setup and trace work can proceed independently. |

When a prerequisite is missing, log its exact artifact/task and owner and continue any other unblocked GPU work. For mixed tasks, record the GPU portion complete if Damjan's remaining implementation/analysis is still absent; close the full task once all acceptance evidence exists. Do not create a blanket approval dependency. Preserve the T13 freeze before any test projection; creating that configuration/manifest is Damjan's actual work, not a request to approve every subsequent run.

## First GPU assignment: T02

Transfer/clone the agreed project revision with requirements.txt, scripts, package and configs. Obtain the original course dataset archive through authorized course access and keep it at the project root; do not distribute restricted data in a public handoff/release. Follow README's Python setup instructions using Python 3.11 or newer. Install/start Ollama, then run the versioned project's pending GPU-PC check:

```powershell
ollama pull qwen3.5:9b
.\.venv\Scripts\python.exe scripts/check_environment.py --inference --output artifacts/local/gpu-environment.json
```

Update, 16 November: Osama returned the [dependency record](artifacts/setup/gpu-pc-development.json) and [real inference record](artifacts/setup/gpu-pc-inference.json): Python 3.11.9, RTX 3090 24 GB, Ollama 0.40.16 and qwen3.5:9b Q4_K_M. The course archive was subsequently placed and audited, with saved CPU results reproduced; see PROJECT_LOG.md. **T02 is approved and Done** following the user's requested review: [18 checks passed and four synthetic failures rejected](artifacts/setup/T02_review.json). The CLI PATH flag is nonblocking because HTTP discovery/inference succeeded and subsequent inference uses HTTP. Retain the original gpu-environment.json for subsequent commands. T05/T07/T09/T10 live acceptance and T12 throughput remain pending; setup's tiny cold-load response is not a timing pilot.

## Every subsequent run

Use a concrete published code revision and dependency lock, config/prompt hashes, split/case manifest, method/repetition/seeds, exact command and expected counts. Damjan supplies configuration/implementation artifacts where required; Osama can prepare training acceptance/pilot manifests himself. The GPU operator records their name, machine/model identity, exact command and run ID. Keep raw predictions separate from scored output, retain failed attempts, and return traces/predictions, run/environment manifests, timing/token data and failure logs. Record the fields required by PROJECT_LOG.md. Osama checks his own run counts/acceptance before continuing; Damjan reconciles combined CPU/GPU outputs and comparative metrics later. Both parties retain original artifacts.

Use medium_train for smoke/debug and timing. Run medium_validation only under the agreed selection plan. Do not execute any test evaluation until the shared T13 configuration freeze. No party changes prompts, thresholds, features or limits silently. The selected RF remains the full-feature 200-tree, leaf-size-2 development model; RF scoring/training runs on CPU and does not need GPU time. Record individual contributions when work is actually completed.

## Next GPU assignment after T02: T05 live smoke

Osama runs this after his passed T02 environment check:

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.diagnose --split medium_train --case-id MEDIUM_01210 --role congestion --environment artifacts/local/gpu-environment.json --output-dir artifacts/local/T05-live-smoke
```

Executed and accepted 16 November (run T05-20261116T125515356135Z); see [live acceptance](artifacts/model_adapter/T05_live_acceptance.json). Return trace.json, reports.json, run_manifest.json and the original T02 environment record, with actual operator/hardware/model identity and failures. Use a fresh output folder per attempt. Raw traces contain course observations and stay in ignored local artifacts unless sharing is authorized. [Adapter documentation](MODEL_ADAPTER.md) explains interpretation and replay. T05 stays open until live inference/replay is accepted; one specialist report is not a complete four-agent diagnosis.

## T07 after the T05 smoke: four-role first round

The laptop dispatcher passed 82 tests and mock supported/missing-data/partial-failure checks. Osama runs the following after real T02/T05 checks:

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.specialists --split medium_train --case-id MEDIUM_01210 --environment artifacts/local/gpu-environment.json --output-dir artifacts/local/T07-live
```

Executed and accepted 16 November on MEDIUM_01210, MEDIUM_06584 and MEDIUM_08149, with recorded limitations; see [live acceptance](artifacts/specialists/T07_live_acceptance.json). Return trace.json, roles/*.json, reports.json, run_manifest.json, environment/model identity and failures. Include a suitable additional training case demonstrating abstention on unavailable causal evidence. [SPECIALISTS.md](SPECIALISTS.md) explains scope and interpretation. T07 stays open for those results. T09 correction/debate and final arbitration remain separate.

## T09 after specialist acceptance: integrated workflow

Damjan's bounded LangGraph workflow passed 100 tests and direct/debate/correction/rollback/failure mock CLI checks. After real T02/T05/T07 checks, Osama runs:

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.collaborate --split medium_train --case-id MEDIUM_01210 --environment artifacts/local/gpu-environment.json --output-dir artifacts/local/T09-live
```

Executed 16 November; the v1 blocker ([record](artifacts/orchestration/T09_live_acceptance.json)) was fixed with prompt v2 (refinements R36) and T09 accepted on nine cases ([v2 live acceptance](artifacts/orchestration/T09_v2_live_acceptance.json)). Return trace.json, prediction.json, reports.json, run_manifest.json, environment/model identity and failures. Review additional training traces for correction, debate and unavailable evidence as encountered; the first case is not guaranteed to elicit model mistakes. Verify actual timing/token behavior against provisional budgets. Local deadlines ignore late responses but do not certify cancellation on the GPU server. [ORCHESTRATION.md](ORCHESTRATION.md) records exact guarantees and limitations. T09 stays open until live acceptance. Use training for these acceptance checks; agreed validation precedes the freeze, and test evaluation follows it.

## T10 matched acceptance, then T12 timing

**17 November priority update:** T10/T12 are Done. Use the v2 scope/sharding workflow in [EXPERIMENT_PROTOCOL.md](EXPERIMENT_PROTOCOL.md): main E1/E4 x3, secondary E1 x1, CPU once; two GPU halves per test group with one fresh OLLAMA_NUM_PARALLEL=2 server and the fixed warm-up for that group. Generate a fresh preparation directory; preserve the existing prepared validation runs. Both validation protocol hashes and inference configuration ID are verified unchanged, so no validation rerun is required by this tooling update. Reuse their run/score references in the v2 receipt. Final freeze still needs actual validation/B3/policy/witness evidence and a refreshed available-hours budget. There is no new approval gate. Use scripts/merge_protocol_runs.py with the complete group receipt to reconcile all shards and compute full-split metrics. Older five-repeat/ten-job instructions below are superseded by this update; do not stop a matching validation batch to regenerate metadata.

Damjan's T13 laptop preparation is now available: [EXPERIMENT_PROTOCOL.md](EXPERIMENT_PROTOCOL.md), configs/experiment_plan.json and scripts/prepare_protocol.py. Generate a fresh local candidate bundle from the matching revision/environment. After completing T10/T12, its commands.json supplies exact CPU/GPU medium_validation jobs without waiting for another approval. Supply completed evidence references, budget and validation run/score directories in a copy of readiness.template.json; pending records cannot create a freeze. The final configuration decisions/frozen manifest remain Damjan's actual deliverable before test runs. In particular, report the B3 guidance disparity, witness/benign coverage and retained failure rates. No inference code/prompt/current model setting changed for this tooling; preserve the fixed revision for any in-progress run.

The comparator and batch implementation pass 114 tests and mock/CPU checks. After live T02/T05/T07/T09, use the identical recorded training case list for CPU and GPU batches; Osama can prepare it directly:

```powershell
New-Item -ItemType Directory -Force artifacts/local | Out-Null
Set-Content -LiteralPath artifacts/local/T10-cases.json -Value '["MEDIUM_01210"]' -Encoding utf8
.\.venv\Scripts\python.exe -m iov_diagnosis.batch --cases artifacts/local/T10-cases.json --methods single_agent collaborative verifier_off --environment artifacts/local/gpu-environment.json --output-dir artifacts/local/T10-live
.\.venv\Scripts\python.exe -m iov_diagnosis.batch_score --run-dir artifacts/local/T10-live
```

Executed and accepted 16 November (T10 and T12 Done; [T10/T12 live record](artifacts/batch/T10_T12_live_acceptance.json)). Return run/score manifests, terminal records, traces, exact environment/model identity, timing/tokens and failures. Check B3's four-view request fits actual context, all methods use matched model/options/cases, and partial-run resume preserves existing terminals. Completed accounting can contain failures; inspect counters/statuses. Source/config hashes are checked at startup/resume, so transfer a fixed revision and keep it unchanged while running. Check remote service state before resuming after a local timeout.

[BATCH_RUNNER.md](BATCH_RUNNER.md) defines E4: neutral citation weights and no corrections, while structural/coverage/witness gates and own-view checks for changed debate scores remain. Osama checks that interpretation against live behavior and records discrepancies for T13. T12 then measures at least ten fixed training windows per LLM method, including missing/slow cases, and Osama computes the forecast for the proposed five repetitions. Mock timings are not a GPU estimate. Damjan prepares frozen manifests and reproduction tools in parallel; any budget cross-check is nonblocking. No actual test split is projected before the published T13 protocol freeze.

## T19 live demo pickup (17 November)

Damjan's local viewer/capture wrapper is implemented outside inference fingerprints. [DEMO.md](DEMO.md) covers replay of your existing T09 bundles, committed collaborative/verifier_off batch traces and explicit mock/live capture. Use offline replay during long GPU runs; do not stop a matching validation batch for this demo tooling.

```powershell
.\.venv\Scripts\python.exe scripts/demo.py run --mode live --case-id MEDIUM_01210 --environment artifacts/local/gpu-environment.json --output-dir artifacts/local/T19-live
```

This new wrapper command awaits your real-model execution. A valid failed source remains a failed outcome, with no fabricated diagnosis/penalty. Record the real walkthrough, source/capture/replay hashes, uncertainty/failure replay, timing/limitations and exact slide-deck version/SHA used; update T19 when its acceptance evidence exists and continue independently. The laptop rehearsal uses synthetic responses and is not model performance. No presentation deck or live rehearsal is claimed complete by that verification.
