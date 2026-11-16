# T05 single-specialist model adapter

15 November 2026. Damjan owns laptop implementation; Osama owns all real-model/GPU setup and execution. **Laptop checks passed; T05 remains open for Osama's T02 environment and real-inference/replay evidence.** No real-model performance is measured here.

## Implemented interface

`python -m iov_diagnosis.diagnose` loads one medium_train case using the observable-field projection, invokes one actual Python evidence tool, and requests one single-cause report. The versioned prompt is prompts/specialist_v1.txt, with role scopes in diagnose.py. The existing AgentReport schema is specialized to the dispatched role/cause and tool-computed coverage. The shared loss context accompanies only that role's evidence. Identifiers, hidden truth, reference answers and other roles' observations do not enter the model request.

The tool invocation is Python-dispatched, not model-selected native function calling. This smoke stage produces a specialist report, **not a final relay verdict**. Four-specialist dispatch remains T07; integrated correction/debate and final verdict remain T09.

The transport follows the [Ollama chat API](https://docs.ollama.com/api/chat) and [structured-output interface](https://docs.ollama.com/capabilities/structured-outputs): non-streaming POST /api/chat, JSON schema in format, thinking disabled. Configs/diagnosis.json versions the model/origin, temperature 0, seed 42, context 8192, output 1024 tokens, 128/256 KiB request/response caps, and 120-second socket timeout. There is one model call and no retries. This timeout is not a strict case-wide elapsed-time limit; T09 must implement the latter. Limits and prompts await real-model pilot validation. T02 retains its separate smaller setup-only output allowance.

Responses must pass strict JSON, schema, assigned role/cause and computed coverage checks. Duplicate keys/nonfinite JSON are rejected. Missing causal evidence requires neutral abstention. The existing citation verifier records accepted/discarded citations and any correction request, without making another model call. **Completed means structurally valid report, not a verified cause or correct diagnosis.** Relay claims remain claims. HTTP/connection/timeout, identity mismatch, input/response limits, truncation/output-budget and report-validation failures have explicit statuses. Unknown usage stays null. Thinking and unvalidated response text are not saved; failed content is identified by hash.

## Verified laptop smoke: mock only

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.diagnose --split medium_train --case-id MEDIUM_01210 --role congestion --mock-response tests/fixtures/ollama_abstain.json --output-dir artifacts/local/T05-mock-smoke
.\.venv\Scripts\python.exe scripts/verify_model_adapter.py
```

The fixture is explicitly synthetic, returns abstention and carries synthetic token counts. An actual evidence tool runs on the training case, but no network/model call occurs. Timing measures CPU mock integration, not GPU throughput. Use a new/empty output directory for each attempt.

## Osama's pending real-model command

After a passed T02 check, with the original course archive locally available:

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.diagnose --split medium_train --case-id MEDIUM_01210 --role congestion --environment artifacts/local/gpu-environment.json --output-dir artifacts/local/T05-live-smoke
```

**Executed 16 November on the GPU PC (run T05-20261116T125515356135Z) and accepted; see [live acceptance](artifacts/model_adapter/T05_live_acceptance.json).** Return trace.json, reports.json, run_manifest.json, the original T02 environment record and failures. Confirm the actual model digest/quantization/server/hardware and that its tag/config match the request. The environment argument links the record by hash; the adapter does not authenticate its contents or send it to inference. The smoke CLI accepts medium_train only. Validation/test runs are not part of T05.

## Durable traces and replay

Trace.json is atomically checkpointed before the model call and after completion/failure. It records the actual role evidence/request, config/prompt/policy/archive/schema/source identifiers, Git revision, actions, response-content hash, accepted report, citation checks, usage, latency and status. Reports.json includes case/split identity and execution status; the manifest hashes both outputs. Raw traces contain course observations and stay under ignored artifacts/local by default.

Server-free deterministic replay:

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.review --split medium_train --case-id MEDIUM_01210 --reports artifacts/local/T05-mock-smoke/reports.json --output artifacts/local/T05-mock-review.json
```

Replay of the synthetic abstention yields insufficient evidence from a partial report set, not a measured full-system result. Review rejects failed executions and mismatched case/split metadata, preventing failures from becoming completed verdicts. Existing controlled files without transport metadata remain compatible.

## Verification and next work

All **73 tests passed**. Tests cover four role scopes/shared loss context, own-view citations, schemas/coverage/unavailable data, payload/output/usage limits, model identity, timeout/HTTP/offline failures, no retries, no saved thinking, durable CLI success/failure, output preservation and failed-replay rejection. HTTP behavior is simulated; no real LLM/GPU is used. The verification command exercises the real CLI on MEDIUM_01210 with synthetic success/failure responses and deterministic replay. It retains raw traces locally and saves concise commands, run IDs, statuses and hashes in [verification](artifacts/model_adapter/verification.json).

T05 closes when Osama runs and validates the real inference/replay evidence against these checks. Under the 16 November independent completion policy, he marks it Done, records evidence and proceeds to T07 without Damjan approval. Existing baselines, RF settings, feature-study results and six data partitions are unchanged.

T07 laptop dispatch is now implemented and mock-verified; see [SPECIALISTS.md](SPECIALISTS.md). T05 acceptance remains unchanged and its original source was reused without modification. The expanded suite has 82 passing tests.

T09 adds optional request-builder/admission hooks to the shared adapter; default T05/T07 behavior was reverified. Earlier source/verification snapshots are retained in artifacts/orchestration/prior. The current integrated suite has 100 passing tests; see [ORCHESTRATION.md](ORCHESTRATION.md).
