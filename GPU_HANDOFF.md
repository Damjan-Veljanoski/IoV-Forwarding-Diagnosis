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

## First GPU assignment: T02

Transfer/clone the agreed project revision with requirements.txt, scripts, package and configs. Obtain the original course dataset archive through authorized course access and keep it at the project root; do not distribute restricted data in a public handoff/release. Follow README's Python setup instructions using Python 3.11 or newer. Install/start Ollama, then run the versioned project's pending GPU-PC check:

```powershell
ollama pull qwen3.5:9b
.\.venv\Scripts\python.exe scripts/check_environment.py --inference --output artifacts/local/gpu-environment.json
```

Update, 16 November: Osama returned the [dependency record](artifacts/setup/gpu-pc-development.json) and [real inference record](artifacts/setup/gpu-pc-inference.json): Python 3.11.9, RTX 3090 24 GB, Ollama 0.40.16 and qwen3.5:9b Q4_K_M. The course archive was subsequently placed and audited, with saved CPU results reproduced; see PROJECT_LOG.md. **T02 is approved and Done** following the user's requested review: [18 checks passed and four synthetic failures rejected](artifacts/setup/T02_review.json). The CLI PATH flag is nonblocking because HTTP discovery/inference succeeded and subsequent inference uses HTTP. Retain the original gpu-environment.json for subsequent commands. T05/T07/T09/T10 live acceptance and T12 throughput remain pending; setup's tiny cold-load response is not a timing pilot.

## Every subsequent run

Damjan hands over a concrete code revision and dependency lock, config/prompt hashes, split/case manifest, method/repetition/seeds, exact command and expected counts. The GPU operator records their name, machine/model identity, exact command and run ID. Keep raw predictions separate from scored output, retain failed attempts, and return traces/predictions, run/environment manifests, timing/token data and failure logs. Record the fields required by PROJECT_LOG.md. Damjan reconciles counts and computes comparative metrics; both parties retain original artifacts.

Use medium_train for smoke/debug and timing. Run medium_validation only under the agreed selection plan. Do not execute any test evaluation until the shared T13 configuration freeze. No party changes prompts, thresholds, features or limits silently. The selected RF remains the full-feature 200-tree, leaf-size-2 development model; RF scoring/training runs on CPU and does not need GPU time. Record individual contributions when work is actually completed.

## Next GPU assignment after T02: T05 live smoke

Osama runs this after his passed T02 environment check:

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.diagnose --split medium_train --case-id MEDIUM_01210 --role congestion --environment artifacts/local/gpu-environment.json --output-dir artifacts/local/T05-live-smoke
```

This awaits real-model execution; only mock transport has been verified so far. Return trace.json, reports.json, run_manifest.json and the original T02 environment record, with actual operator/hardware/model identity and failures. Use a fresh output folder per attempt. Raw traces contain course observations and stay in ignored local artifacts unless sharing is authorized. [Adapter documentation](MODEL_ADAPTER.md) explains interpretation and replay. T05 stays open until live inference/replay is accepted; one specialist report is not a complete four-agent diagnosis.

## T07 after the T05 smoke: four-role first round

The laptop dispatcher passed 82 tests and mock supported/missing-data/partial-failure checks. Osama runs the following after real T02/T05 checks:

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.specialists --split medium_train --case-id MEDIUM_01210 --environment artifacts/local/gpu-environment.json --output-dir artifacts/local/T07-live
```

This is a pending real-model command, not a claimed GPU result. Return trace.json, roles/*.json, reports.json, run_manifest.json, environment/model identity and failures. Include a suitable additional training case demonstrating abstention on unavailable causal evidence. [SPECIALISTS.md](SPECIALISTS.md) explains scope and interpretation. T07 stays open for those results. T09 correction/debate and final arbitration remain separate.

## T09 after specialist acceptance: integrated workflow

Damjan's bounded LangGraph workflow passed 100 tests and direct/debate/correction/rollback/failure mock CLI checks. After real T02/T05/T07 checks, Osama runs:

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.collaborate --split medium_train --case-id MEDIUM_01210 --environment artifacts/local/gpu-environment.json --output-dir artifacts/local/T09-live
```

This command awaits real-model execution. Return trace.json, prediction.json, reports.json, run_manifest.json, environment/model identity and failures. Review additional training traces for correction, debate and unavailable evidence as encountered; the first case is not guaranteed to elicit model mistakes. Verify actual timing/token behavior against provisional budgets. Local deadlines ignore late responses but do not certify cancellation on the GPU server. [ORCHESTRATION.md](ORCHESTRATION.md) records exact guarantees and limitations. T09 stays open until live acceptance. Use training for these acceptance checks; agreed validation precedes the freeze, and test evaluation follows it.

## T10 matched acceptance, then T12 timing

The comparator and batch implementation pass 114 tests and mock/CPU checks. After live T02/T05/T07/T09, use the identical agreed training case list for CPU and GPU batches:

```powershell
New-Item -ItemType Directory -Force artifacts/local | Out-Null
Set-Content -LiteralPath artifacts/local/T10-cases.json -Value '["MEDIUM_01210"]' -Encoding utf8
.\.venv\Scripts\python.exe -m iov_diagnosis.batch --cases artifacts/local/T10-cases.json --methods single_agent collaborative verifier_off --environment artifacts/local/gpu-environment.json --output-dir artifacts/local/T10-live
.\.venv\Scripts\python.exe -m iov_diagnosis.batch_score --run-dir artifacts/local/T10-live
```

This live command has not been executed. Return run/score manifests, terminal records, traces, exact environment/model identity, timing/tokens and failures. Check B3's four-view request fits actual context, all methods use matched model/options/cases, and partial-run resume preserves existing terminals. Completed accounting can contain failures; inspect counters/statuses. Source/config hashes are checked at startup/resume, so transfer a fixed revision and keep it unchanged while running. Check remote service state before resuming after a local timeout.

[BATCH_RUNNER.md](BATCH_RUNNER.md) defines E4: neutral citation weights and no corrections, while structural/coverage/witness gates and own-view checks for changed debate scores remain. Review that precise interpretation before T13. T12 then measures at least ten fixed training windows per LLM method, including missing/slow cases, to forecast the proposed five repetitions. Mock timings are not a GPU estimate. Damjan prepares manifests, budget analysis and reproduction tools in parallel. No actual test split is projected before the reviewed protocol freeze.
