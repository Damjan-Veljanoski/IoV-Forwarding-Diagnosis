# Single-specialist model adapter (T05)

`python -m iov_diagnosis.diagnose` loads one relay_train case through the observable-field projection, runs that role's evidence tool, and requests one single-cause report. The output is a specialist report, not a relay verdict.

## Interface

- **Prompt:** [prompts/specialist.txt](prompts/specialist.txt) with `$ROLE`, `$CAUSE`, `$SCOPE` (role scopes in `diagnose.py`) and `$RULES` (rendered citation rules) substituted.
- **Request:** the role's evidence view and the shared loss summary only. Identifiers, hidden truth, reference answers and other roles' observations never enter the request.
- **Schema:** `AgentReport`, specialized to the dispatched role and cause, the tool-computed coverage, and rule-bearing citation fields.
- **Transport:** non-streaming Ollama `/api/chat` with the JSON schema as `format` and thinking disabled. [configs/diagnosis.json](configs/diagnosis.json) versions model, decoding options, request/response byte caps and socket timeout. One model call, no retries.
- **Validation:** strict JSON, schema, role/cause and coverage checks; duplicate keys and non-finite numbers are rejected; zero causal coverage requires a neutral abstention. The citation verifier records accepted and discarded citations. "Completed" means a structurally valid report, not a verified cause.
- **Failures:** HTTP, connection, timeout, model identity mismatch, input/response limits, truncation or output-budget exhaustion and report validation each have an explicit status. Unknown usage stays null. Thinking and unvalidated response text are not saved; failed content is identified by hash.

## Commands

```powershell
# Mock: synthetic response fixture, no network
.\.venv\Scripts\python.exe -m iov_diagnosis.diagnose --case-id <CASE_ID> --role congestion --mock-response tests/fixtures/ollama_abstain.json --output-dir artifacts/local/diagnose-mock
# Live: after the T02 environment record exists
.\.venv\Scripts\python.exe -m iov_diagnosis.diagnose --case-id <CASE_ID> --role congestion --environment artifacts/setup/environment.json --output-dir artifacts/local/diagnose-live
# Server-free replay of the saved reports
.\.venv\Scripts\python.exe -m iov_diagnosis.review --case-id <CASE_ID> --reports artifacts/local/diagnose-mock/reports.json --output artifacts/local/diagnose-review.json
```

Use a new, empty output directory for each attempt. The environment argument links the T02 record by hash; it is not sent to the model and is not authenticated by the adapter.

## Traces

`trace.json` is checkpointed atomically before the model call and after completion or failure. It records the role evidence and request, config, prompt, policy, archive, schema and source identifiers, git revision, actions, response-content hash, accepted report, citation checks, usage, latency and status. `reports.json` carries case/split identity and execution status; `run_manifest.json` hashes both. Raw traces contain course observations and stay under the ignored `artifacts/local`.

## Tests

`tests/test_model_adapter.py` covers role scopes and shared loss context, own-view citations, schema/coverage/unavailable data, payload/output/usage limits, model identity, timeout/HTTP/offline failures, no retries, no saved thinking, CLI success/failure, output preservation and failed-replay rejection. HTTP is simulated; no model is called.
