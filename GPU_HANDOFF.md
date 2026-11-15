# Laptop / GPU team handoff

Ownership updated 15 November 2026 by the user. Damjan handles laptop work; friends handle all GPU work. Individual GPU operators are not yet named. This allocation supersedes the earlier solo plan, without assigning completed contributions to anyone else.

| Damjan: laptop / CPU | Friends: GPU team |
|---|---|
| Model adapter, CLI, schema, error handling, mocked tests (T05) | Install/serve pinned model and perform real environment check (T02) |
| Specialist prompts, role isolation, deterministic rules, orchestration (T07/T09) | Run real specialist/integration training cases (T05/T07/T09) |
| Comparator, runner, resume, CPU baselines (T10) | Execute matched real-model smoke checks and timing pilot (T10/T12) |
| Prepare configs/case lists; review validation results and freeze (T13) | Execute agreed model-side validation runs; return raw outputs (T13) |
| Run CPU baselines, score/reconcile/analyze experiments (T14-T17) | Execute frozen full/single/ablated and approved additional LLM runs (T14-T16) |
| Documentation, demo/replay, paper and release integration (T18-T21) | Supply model-side reproduction/live demo, hardware details and traces (T18/T19) |

T05 is Ready for laptop implementation now. Its real training-case acceptance requires T02 and returned GPU evidence. Similar mixed tasks can be built with mocks, but stay open until required real runs pass. Mock results are not model performance. No inference implementation was started merely by changing the allocation.

## First GPU assignment: T02

Transfer/clone the agreed project revision with requirements.txt, scripts, package and configs. Obtain the original course dataset archive through authorized course access and keep it at the project root; do not distribute restricted data in a public handoff/release. Follow README's Python setup instructions using Python 3.11 or newer. Install/start Ollama, then run the versioned project's pending GPU-PC check:

```powershell
ollama pull qwen3.5:9b
.\.venv\Scripts\python.exe scripts/check_environment.py --inference --output artifacts/local/gpu-environment.json
```

The model pull and real-inference check still await execution; the handoff does not claim those commands passed. Return gpu-environment.json and any setup/failure logs. The check should record actual hardware, package/server versions, model digest/quantization, structured response, tokens and time. T02 closes only when the evidence is reviewed. After this, diagnosis/pilot commands will be supplied as those interfaces become implemented and verified; no unimplemented CLI is prescribed here.

## Every subsequent run

Damjan hands over a concrete code revision and dependency lock, config/prompt hashes, split/case manifest, method/repetition/seeds, exact command and expected counts. The GPU operator records their name, machine/model identity, exact command and run ID. Keep raw predictions separate from scored output, retain failed attempts, and return traces/predictions, run/environment manifests, timing/token data and failure logs. Record the fields required by PROJECT_LOG.md. Damjan reconciles counts and computes comparative metrics; both parties retain original artifacts.

Use medium_train for smoke/debug and timing. Run medium_validation only under the agreed selection plan. Do not execute any test evaluation until the shared T13 configuration freeze. No party changes prompts, thresholds, features or limits silently. The selected RF remains the full-feature 200-tree, leaf-size-2 development model; RF scoring/training runs on CPU and does not need GPU time. Record individual contributions when work is actually completed.
