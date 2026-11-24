# T27 OpenRouter transport specification

23 November 2026 (Dubai). **Phases 1 and 2 are implemented, unit-tested and run live; see [section 15](#15-implementation-status) and the results in [OPENROUTER_RESULTS.md](OPENROUTER_RESULTS.md).** The 13 pilot training cases and all 1,000 `medium_validation` cases have been sent to OpenRouter. No test partition has been loaded. Facts marked *checked* were read from this repository or from OpenRouter's public model list and documentation on that date.

## 1. Goal and scope

Run the existing specialist, collaborative, verifier-off and single-agent methods against `deepseek/deepseek-v4.1-flash-1017` on OpenRouter, instead of `qwen3.5:9b` on local Ollama, with the same prompts, evidence views, schemas, verifier, arbiter, budgets and trace layout.

In scope:

- A second transport that speaks OpenRouter's chat-completions API.
- A preflight check that plays the role T02 plays for Ollama.
- Single-case entry points on `medium_train`.
- A later, gated batch integration for `medium_train` and `medium_validation`.

Out of scope:

- Test-split evaluation through the API. It needs its own frozen protocol and is a separate task.
- Any change to prompts, evidence tools, decision policy, scoring or the frozen T13 candidate.
- Retries, streaming, tool calling or prompt changes for the new model.

API results are a different model on different infrastructure. They must be labelled as such and never pooled with the Qwen GPU runs.

## 2. Constraints found in the code (*checked*)

| Constraint | Where | Consequence |
|---|---|---|
| Transport posts to `/api/chat` with no `Authorization` header | [ollama.py:69](iov_diagnosis/ollama.py:69) | A new transport is required. |
| Request payload is Ollama-shaped: `think`, `options`, `format` | [diagnose.py:48](iov_diagnosis/diagnose.py:48), [single.py:74](iov_diagnosis/single.py:74) | Translate at the transport, not in the request builders. |
| Response is read as `message.content`, `prompt_eval_count`, `eval_count`, `done`, `done_reason`, `model` | [ollama.py:94](iov_diagnosis/ollama.py:94), [workflow.py:96](iov_diagnosis/workflow.py:96) | The transport returns an Ollama-shaped dict so the budget and report code run unchanged. |
| Every runner takes `transport=` | `run_case`, `run_specialists`, `run_workflow`, `run_single` | Single-case runs need no edit to existing modules. |
| `validate_config` needs the exact Ollama key set and an origin-only `base_url` | [ollama.py:32](iov_diagnosis/ollama.py:32) | `https://openrouter.ai` with the DeepSeek model id passes unchanged (*checked by calling the validator*). |
| Batch has no transport parameter and requires an Ollama `inference_verified` record with a digest | [batch.py:98](iov_diagnosis/batch.py:98), [batch.py:150](iov_diagnosis/batch.py:150) | Batch runs need an edit to `batch.py`. |
| Protocol signatures hash every `iov_diagnosis/*.py` file | [batch.py:119](iov_diagnosis/batch.py:119) | Adding or editing any file in that package changes every protocol signature, including the prepared T13 v2 bundle and its matching validation runs. |
| The dependency lock is hashed into the protocol | [batch.py:117](iov_diagnosis/batch.py:117) | No new dependency; use the standard library as `ollama.py` does. |

The signature constraint drives the design. Phase 1 adds code only outside `iov_diagnosis/`, so every existing hash stays the same. Phase 2 edits `batch.py` and is gated (section 9).

## 3. Model and provider facts (*checked 23 November*)

| Item | Value |
|---|---|
| Model id | `deepseek/deepseek-v4.1-flash-1017` |
| Canonical slug | `deepseek/deepseek-v4.1-flash-20261017` |
| Context length | 1,048,576 tokens |
| Supported parameters | include `response_format`, `structured_outputs`, `seed`, `temperature`, `max_tokens`, `reasoning` |
| Reasoning | on by default at effort `high`; not mandatory; `none` is a supported effort |
| Hosted endpoints | 51, with quantization fp4, fp8, mxfp4 or undeclared |
| Endpoints lacking `structured_outputs` or `seed` | several, including the first-party `deepseek` endpoint (lacks both) |
| List price range | $0.025–$0.60 per million prompt tokens, $0.10–$2.40 per million completion tokens |

Three consequences:

- **Pin one endpoint.** Unpinned routing can serve consecutive calls from different quantizations and providers. That would make repetitions incomparable.
- **Disable reasoning explicitly.** Left at the default, reasoning tokens count against `max_tokens` (1,024 here) and can leave empty content with `finish_reason: "length"`.
- **Accept two model names.** The response may report either the id or the canonical slug; which one is returned is not yet observed.

Candidate pin: `deepinfra/fp8` (declared fp8, lists `structured_outputs` and `seed`, standard service tier, $0.098 / $0.294 per million tokens). Its data policy is not yet checked; see decision D2.

## 4. Architecture

```
iov_diagnosis/            unchanged in Phase 1
iov_openrouter/           new package, outside the hashed glob
  __init__.py
  transport.py            key loading, routing validation, request translation,
                          HTTP call, response normalization, call log
  check.py                preflight CLI (API counterpart of scripts/check_environment.py)
  run.py                  single-case CLI over the existing run_* functions
  batch.py                matched batches over the unchanged batch runner
  merge.py, compare.py    evaluation only: shard reconciliation, scoring, comparison
  synthetic_window.json   hand-written window for the preflight; not course data
configs/
  openrouter_diagnosis.json   new; same key set as diagnosis.json
  openrouter_routing.json     new; OpenRouter-only settings
tests/
  test_openrouter.py          new; no network; synthetic responses built inline
```

The transport is a callable with the `http_chat(config, payload)` signature. It accepts the Ollama-shaped payload that the existing builders produce and returns an Ollama-shaped response. Traces therefore keep the same `request` and `request_sha256` fields as GPU runs, and `Budget.invoke`, `response_content`, the verifier and the arbiter need no change.

## 5. Configuration

### 5.1 `configs/openrouter_diagnosis.json`

Same key set as [configs/diagnosis.json](configs/diagnosis.json), so `validate_config` is reused as is.

```json
{
  "version": 1,
  "base_url": "https://openrouter.ai",
  "model": "deepseek/deepseek-v4.1-flash-1017",
  "think": false,
  "options": {"temperature": 0, "seed": 42, "num_ctx": 8192, "num_predict": 1024},
  "timeout_s": 120,
  "max_request_bytes": 131072,
  "max_response_bytes": 262144,
  "max_calls": 1
}
```

`num_ctx` is not sent to OpenRouter. It stays as the local per-call prompt bound and budget reservation used by [workflow.py:60](iov_diagnosis/workflow.py:60). See section 8.3.

### 5.2 `configs/openrouter_routing.json`

```json
{
  "version": 1,
  "provider": "openrouter",
  "api_key_env": "OPENROUTER",
  "model": "deepseek/deepseek-v4.1-flash-1017",
  "accepted_returned_models": [
    "deepseek/deepseek-v4.1-flash-1017",
    "deepseek/deepseek-v4.1-flash-20261017"
  ],
  "expected_provider_name": "DeepInfra",
  "routing": {
    "order": ["deepinfra/fp8"],
    "allow_fallbacks": false,
    "require_parameters": true,
    "data_collection": "deny",
    "quantizations": ["fp8"]
  },
  "reasoning": {"effort": "none", "exclude": true},
  "structured_output": {"mode": "json_schema", "strict": true}
}
```

`validate_routing` must fail closed on:

- unknown or missing keys, or a version other than 1;
- `model` different from the diagnosis config's `model`;
- `allow_fallbacks` not `false`, `require_parameters` not `true`, or `order` not exactly one entry;
- `reasoning.effort` other than `"none"`;
- `structured_output.mode` outside `json_schema` / `json_object`;
- `api_key_env` that is not a plain identifier.

**Reasoning-on variant (T30, R47).** A routing file may set `reasoning.effort` to any gateway level other than `none` only together with `reasoning_token_allowance` (1 to 32,768); `exclude` must stay `true`. The wire `max_tokens` then becomes `num_predict` plus the allowance, the pipeline receives the visible answer length (completion minus reasoning tokens, or unknown if reasoning tokens are not reported), and the preflight requires observed reasoning tokens instead of zero. An effort the model does not list is recorded, not blocked, because OpenRouter maps it to the nearest supported level. The default routing file keeps reasoning off.

Both files are hashed into every run manifest. Any change to either is a new configuration and is recorded in [refinements.md](refinements.md).

## 6. API key handling

The key is in `.env` at the repository root under the name `OPENROUTER` (*checked: the name is present; `.env` is listed in `.gitignore` and is untracked*).

Requirements:

1. Read `os.environ["OPENROUTER"]` first. If absent, parse `<repo>/.env` with a small standard-library reader: `KEY=VALUE` lines, optional surrounding quotes, `#` comments. Take only the configured key; do not export the rest of the file into the environment.
2. A missing or empty key raises `ModelError("auth_error", …)` before any network call.
3. The key appears only in the `Authorization: Bearer …` header. It is never written to a trace, manifest, call log, preflight record, exception message or console line.
4. Send no `HTTP-Referer` or `X-Title` header, so no project name reaches the service.
5. HTTPS only, host exactly `openrouter.ai`, and redirects disabled, so the header cannot be forwarded to another host.
6. Tests use a sentinel key and assert it is absent from every written file and every raised message.

## 7. Transport behaviour

### 7.1 Request translation

Wire endpoint: `POST https://openrouter.ai/api/v1/chat/completions`.

| Ollama-shaped payload | OpenRouter body | Rule |
|---|---|---|
| `model` | `model` | Must equal the routing `model`. |
| `messages` | `messages` | Passed through unchanged. |
| `stream: false` | `stream: false` | Any other value is rejected. |
| `think: false` | `reasoning` | The routing file's `reasoning` object. `think` other than `false` is rejected. |
| `options.temperature` | `temperature` | |
| `options.seed` | `seed` | |
| `options.num_predict` | `max_tokens` | |
| `options.num_ctx` | not sent | Local bound only. |
| `format` (JSON schema) | `response_format` | `{"type": "json_schema", "json_schema": {"name": <snake_case schema title>, "strict": true, "schema": <format, unmodified>}}` |
| — | `provider` | The routing file's `routing` object. |

Any payload key outside this table is rejected. `max_request_bytes` applies to the encoded wire body. The effective timeout is the `timeout_s` of the config object passed in the call, because `Budget.invoke` lowers it to the remaining case deadline ([workflow.py:76](iov_diagnosis/workflow.py:76)).

The schema is sent unmodified. The existing schemas use `$defs`, `anyOf`, `const`, numeric and length bounds, and one optional field with a default (`Citation.stance`); strict modes on some providers reject or loosen these. If preflight shows the pinned endpoint rejects the schema, the fallbacks are, in order: `strict: false`, then `mode: "json_object"`. Each is a routing-file change with a refinement entry. The schema is never rewritten silently. Local validation (strict JSON, Pydantic, role, cause and coverage checks) stays the authority in every mode.

### 7.2 Response normalization

The transport returns this shape and nothing else:

```json
{"model": "...", "done": true, "done_reason": "stop",
 "message": {"role": "assistant", "content": "..."},
 "prompt_eval_count": 0, "eval_count": 0}
```

| OpenRouter response | Result |
|---|---|
| Returned `model` in `accepted_returned_models` | `model` set to the configured id. |
| Any other returned `model` | Raw value passed through; the existing check raises `model_mismatch`. |
| `finish_reason: "stop"` | `done: true`, `done_reason: "stop"`. |
| `finish_reason: "length"` | `done: true`, `done_reason: "length"`, empty string if content is null; the existing check raises `output_limit`. |
| `usage.prompt_tokens`, `usage.completion_tokens` | `prompt_eval_count`, `eval_count` when they are non-negative integers; otherwise omitted so usage stays unknown. |
| `usage.completion_tokens_details.reasoning_tokens > 0`, or non-empty reasoning in the message | `ModelError("reasoning_not_disabled")`. |
| Top-level `provider` differs from `expected_provider_name` | `ModelError("provider_mismatch")`. |
| Top-level `error`, `choices[0].error` or `finish_reason: "error"` on HTTP 200 | Mapped by the error's code as in 7.3. |
| `finish_reason: "content_filter"` | `ModelError("service_error")`. |
| Not exactly one choice, wrong role, non-string content, tool calls, non-object body, duplicate keys, non-finite numbers | `ModelError("invalid_service_response")`. |
| Raw body larger than `max_response_bytes` | `ModelError("response_limit")`. |

Reasoning text and message content are never stored by the transport.

### 7.3 Failure mapping

| Condition | Status | Existing or new |
|---|---|---|
| Missing key, HTTP 401, HTTP 403 | `auth_error` | new |
| HTTP 402 | `insufficient_credits` | new |
| HTTP 429 | `rate_limited` | new |
| HTTP 404 | `model_unavailable` | existing |
| HTTP 408, socket timeout | `timeout` | existing |
| HTTP 400, 5xx, any other status | `service_error` | existing |
| Connection failure | `service_unavailable` | existing |
| Unparseable or malformed body | `invalid_service_response` | existing |

There are no retries, matching `max_calls: 1`. A failed call is a retained failure, as on the GPU. The pilot measures the failure rate; adding a retry policy would be a versioned protocol change.

### 7.4 Call log

The transport appends one JSON line per HTTP attempt to `openrouter_calls.jsonl` in the run's output directory, under a lock, including failed and late calls.

Fields: sequence number, pinned endpoint, whether an HTTP attempt was made, start time (UTC), elapsed seconds, `request_sha256` of the Ollama-shaped payload (same value as the trace), `wire_request_sha256`, HTTP status, generation id, raw returned model, provider name, `finish_reason`, `native_finish_reason`, prompt / completion / reasoning / cached token counts, `usage.cost`, OpenRouter error code, `error_type`, `limit_source` and the provider's error message (first 300 characters, key redacted), and the mapped status.

Never logged: the key, headers, prompts, model output, reasoning text.

This log is needed because `response_content` keeps only model, completion flags and token counts. It carries the provider identity and cost that the Ollama digest and GPU timing carry for local runs. A call that returns after the local case deadline is still logged, so billed cost is complete even when the trace ignores the response.

## 8. Entry points

### 8.1 Preflight: `python -m iov_openrouter.check --output artifacts/local/openrouter-environment.json --inference`

Records, without sending course data:

1. Git revision, Python and package versions, and the hashes of both config files.
2. The model's public listing: id, canonical slug, supported parameters, reasoning flags, pricing.
3. The pinned endpoint's public listing: provider name, tag, quantization, pricing, supported parameters. Fails unless the endpoint lists every parameter the transport sends.
4. `GET /api/v1/key`: only `limit_remaining` and `is_free_tier`. Never the key or its label.
5. Smoke call A: the same `{"status": "ok"}` structured request T02 uses.
6. Smoke calls B and C: the real `run_case` (congestion role, `AgentReport` schema with its `const` fields) and the real `run_single` (`SingleReport` schema) over the hand-written window in `iov_openrouter/synthetic_window.json`. Both must end `completed`. This is the schema-acceptance check from 7.1.
7. For each smoke call: raw returned model, provider, finish reason, token counts including reasoning tokens (must be 0), cost and elapsed time.

`--inference` is opt-in because the three smoke calls are billed. Without it the record ends at `model_available`, which the runner does not accept. The smoke calls are skipped if a listing or key check fails. The output path must not already exist.

Output shape parallels the T02 record: top-level `status` (`ready` / `blocked`), `provider: "openrouter"`, and an `openrouter` object with `status: "inference_verified"`, `model`, `endpoint` and `smoke`.

### 8.2 Single-case runner: `python -m iov_openrouter.run <mode> …`

| Mode | Reuses | Output files |
|---|---|---|
| `specialist --role <role>` | `run_case` | `trace.json`, `reports.json`, `run_manifest.json` |
| `specialists` | `run_specialists` | as T07: `trace.json`, `roles/*.json`, `reports.json`, `run_manifest.json` |
| `collaborate [--verifier-off]` | `run_workflow` | as T09: `trace.json`, `prediction.json`, `reports.json`, `run_manifest.json` |
| `single` | `run_single` | `trace.json`, `prediction.json`, `run_manifest.json` |

Common flags: `--case-id`, `--output-dir`, `--environment`, `--config`, `--routing`, `--policy`, `--workflow`, `--archive`, `--allow-data-egress`.

Rules:

- `--split` accepts `medium_train` only, as the existing single-case CLIs do.
- A live run requires a preflight record with `status: ready` whose model id, endpoint tag and routing-file hash match the current files.
- A live run requires `--allow-data-egress`. Without it the CLI exits before loading the case and states that case observations would be sent to a third party.
- The output directory must be new or empty and must not overlap an input, as in the existing CLIs.
- `origin` is `"live"`. The manifest adds `provider: "openrouter"`, `task: "T27"`, a `T27-<UTC timestamp>` run id, the real command line, hashes of both config files, the preflight record, the prompts, the policy, the archive, every `iov_openrouter` and `iov_diagnosis` source file, plus call-log totals (`api_usage`) and `call_log_sha256`. `artifacts_sha256` lists the same files as the matching existing CLI.
- Mock runs stay with the existing CLIs; this runner has no mock mode.

### 8.3 Token and time bounds

- The case deadline (`max_seconds: 300`) and the 12-call limit in [configs/orchestration.json](configs/orchestration.json) apply unchanged.
- `Budget` stops a case with `token_limit` if a call's prompt exceeds `num_ctx` (8,192). On the GPU the largest single-agent prompt was 7,244 Qwen tokens (*checked in the T12 record*). DeepSeek counts tokens differently, so the pilot must report the largest prompt per method.
- If prompts exceed 8,192, raise `num_ctx` in a new diagnosis config version and add a matching orchestration config with `max_total_tokens = 12 × (num_ctx + num_predict)`. Record both as a refinement. Do not edit the existing files.

## 9. Phase 2: batch integration

**Implemented 24 November without editing `iov_diagnosis/batch.py`.** The original plan was an edit to `batch.py`, gated on decision D4. It was replaced by a wrapper that keeps every existing protocol signature valid, so the gate no longer applies.

`python -m iov_openrouter.batch` calls the unchanged `iov_diagnosis.batch.run_batch` and, for the duration of that one call, substitutes three of that module's bindings:

| Binding | Substitute | Why |
|---|---|---|
| `http_chat` | the OpenRouter transport | `Executor.predict` looks the transport up by this name. |
| `protocol_for` | a wrapper around the original | The original refuses live runs without an Ollama record. The wrapper calls it for the registry, archive, workflow, policy, source, prompt and CPU-baseline hashes, then adds the model, routing and preflight hashes and a `provider` block. |
| `execute_one` | a guard around the original | Stops before the next case once a call ends in `auth_error`, `insufficient_credits` or `rate_limited`. |

The bindings are restored in a `finally` block. Resume, single-writer locking, terminal records and failure accounting are the original runner's.

Rules:

- Splits are limited to `medium_train` and `medium_validation`. Test partitions are refused before any data is read.
- A live batch needs a passed preflight record and `--allow-data-egress`. There is no mock mode.
- The stop guard exists because the runner never re-executes a terminal record: without it a dead key or a rate limit would turn every remaining case into a permanent failure. The case in flight when the stop triggers stays a recorded failure. `--resume` continues with the untouched cases.
- Concurrency is by disjoint shards: one process and one output directory per case list.
- The substitution depends on `run_batch` resolving those three names at call time. A test asserts that the protocol's source and prompt hashes equal the unchanged runner's and that the bindings are restored.

Evaluation side, never imported by inference:

- `python -m iov_openrouter.merge` checks that every shard is complete, shares one protocol apart from its case list, and that shards are disjoint and cover the expected list. It verifies every terminal record against its manifest, then scores each method once over all cases with the project scorer. Shard metrics are never averaged.
- `python -m iov_openrouter.compare` adds paired correctness counts with an exact McNemar test, per-label outcomes and case-bootstrap intervals for macro-F1.

[scripts/demo.py](scripts/demo.py) live capture stays Ollama-only.

## 10. Tests (`tests/test_openrouter.py`, no network)

1. The new diagnosis config passes `validate_config`; `validate_routing` rejects each case in 5.2.
2. Request translation is exact for a `build_request` payload and a single-agent payload: every mapping in 7.1, `num_ctx` absent, schema and messages byte-identical, unknown key rejected.
3. Response normalization covers every row in 7.2, driving `run_case` to `completed`, `model_mismatch`, `output_limit`, `reasoning_not_disabled`, `provider_mismatch`, `invalid_service_response` and `response_limit`.
4. HTTP and connection failures map as in 7.3, and exactly one HTTP attempt is made per call.
5. Key handling: environment beats `.env`; `.env` parsing; missing key fails before any network call; redirect refused; sentinel key absent from all artifacts and messages.
6. `run_workflow` and `run_single` complete over the transport with OpenRouter-shaped synthetic responses, and the budget's `known_token_subtotal` is non-zero.
7. Call log: one line per attempt including failures, joins to the trace by `request_sha256`, contains no content.
8. Runner refuses: missing preflight record, mismatched routing hash, missing `--allow-data-egress`, non-empty output directory, a split other than `medium_train`.

Existing tests keep passing with `python -m unittest discover -s tests -v`.

## 11. Acceptance checks

Implementation (no key needed):

- [x] All new tests and the existing suite pass; the count is recorded. 10 new tests; 151 in total pass with a symlink-free temp directory (section 15).
- [x] `git diff --stat main -- iov_diagnosis prompts requirements.txt configs/diagnosis.json configs/orchestration.json configs/batch.json configs/decision_policy.json` prints nothing after Phase 1.
- [ ] The T13 v2 signature-compatibility check used for T19 (see `artifacts/demo/signature_compatibility.json`) still matches on the machine holding that bundle.

Live, `medium_train` only, after D1 is settled:

- [x] Preflight returns `ready`; returned model name, provider, zero reasoning tokens and schema acceptance are recorded.
- [x] `specialist` on `MEDIUM_01210`, role `congestion`: terminal status recorded; `python -m iov_diagnosis.review` replays the report without a server. The replay was run on the four-specialist bundle.
- [x] `specialists`, `collaborate`, `collaborate --verifier-off` and `single` on the same case each end in a recorded terminal status with a complete call log.
- [x] `scripts/demo.py` replay accepts the `collaborate` bundle, or the incompatibility is recorded. Recorded: its standalone replay requires `task == "T09"` and refuses T27 bundles; the demo tool was not changed.
- [x] One forced failure path is exercised live and its trace is saved. An unknown model id on the synthetic window returned HTTP 400, so the status was `service_error`, not `model_unavailable`; one attempt, no report.
- [x] Pilot (run with two repetitions and all five methods, mirroring the local T10/T12 run, instead of three): the 13 fixed T12 training windows (`case_selection` in [T10_T12_live_acceptance.json](artifacts/batch/T10_T12_live_acceptance.json)), three methods, three repetitions. Report failures by status, identical-diagnosis counts across repetitions, largest prompt per method, latency and cost.

Expected pilot cost is under $1 at the candidate pin's list price, using the GPU run's token counts (about 43,600 tokens per case across the three methods).

Prerequisites on the machine doing live runs: Python 3.11 with [requirements.txt](requirements.txt) installed, and the course archive at the repository root. *Checked: a `.venv` now exists in this checkout; the archive is still absent.*

## 12. Differences from the GPU runs that must be reported

| Aspect | Local GPU | OpenRouter |
|---|---|---|
| Model | Qwen3.5 9B, Q4_K_M, recorded digest | DeepSeek V4.1 Flash; provider-declared quantization; no digest |
| Identity evidence | Ollama digest in the T02 record | Returned model name, provider name and endpoint tag per call |
| Schema enforcement | Ollama `format` | Provider-dependent; may be a hint rather than a guarantee |
| Repeatability | 39/39 identical diagnoses in T12 | Seed is best-effort; unmeasured |
| Context bound | Enforced by the server at `num_ctx` | Local accounting only |
| Cost | GPU time | `usage.cost` per call |
| Data location | Stays on the GPU PC | Case observations sent to OpenRouter and the pinned provider |

## 13. Open decisions

| ID | Decision | Blocks | Default if undecided |
|---|---|---|---|
| D1 | *Settled 24 Nov for development data: the user approved `MEDIUM_01210`, then instructed running the whole pipeline; the 13 pilot training cases and the 1,000 validation cases were sent.* Whether other course case observations may be sent to a third-party API. The dataset is treated as restricted course material in [GPU_HANDOFF.md](GPU_HANDOFF.md). | Every live run on real cases. Not implementation or preflight. | Do not run real cases. |
| D2 | *Settled for now 24 Nov: `deepinfra/fp8` served every call with `data_collection: "deny"` in force.* Which endpoint to pin, confirmed against its data policy. | Preflight. | `deepinfra/fp8`; fall back to another fp8 endpoint listing `structured_outputs` and `seed` if `data_collection: "deny"` excludes it. |
| D3 | *Still open.* Whether API results enter the paper, for example as a substitute second model for E7 (currently Qwen3.5 9B vs Gemma 4 12B, deferred), or stay an exploratory check. | Phase 2 and any test-split work. | Exploratory; excluded from result tables. |
| D4 | *Closed 24 Nov: Phase 2 was implemented without editing `batch.py`, so no gate is needed.* | — | — |

## 14. Records to update when work is done

- [TASKS.md](TASKS.md): T27 status and evidence links.
- [PROJECT_LOG.md](PROJECT_LOG.md): one entry per run with the run fields, commands, failures and case lists.
- [refinements.md](refinements.md): R44 status; a new entry for any fallback taken in 7.1 or 8.3.
- [README.md](README.md): each command, once verified.
- `artifacts/openrouter/verification.json`: concise commands, run ids, statuses and hashes. Raw traces stay under `artifacts/local/`.

## 15. Implementation status

23 November 2026 (Dubai), `api` branch, uncommitted. Evidence: [artifacts/openrouter/verification.json](artifacts/openrouter/verification.json).

| Item | State |
|---|---|
| `iov_openrouter/transport.py`, `check.py`, `run.py`, both config files | Implemented as specified in sections 5–8. |
| `tests/test_openrouter.py` | 10 tests, all passing, simulated HTTP only. |
| Existing suite | 151 tests pass with a symlink-free temp directory. With macOS's default temp directory, 5 `test_protocol` tests error; the same 5 error at the base revision without any T27 file. |
| Existing sources, prompts, configs, scripts, dependency lock | Unchanged against `main`. |
| Preflight, listings and key status (no `--inference`) | Run once against OpenRouter: model listed, `deepinfra/fp8` listed as DeepInfra fp8 with every required parameter, key accepted. |
| Preflight smoke calls (`--inference`) | Run 24 November: `ready`, all 12 checks passed, three calls, $0.00098. |
| Five modes on `MEDIUM_01210` | Run 24 November: all `completed`; details below. |
| Server-free replay, forced failure | Run 24 November: both behaved as specified. |
| Pilot (13 windows, two repetitions) | Run 24 November: 104/104 predictions, 0 failures, 37/39 repeated verdicts identical, $0.05. |
| Phase 2 batch wrapper, merge, compare | Implemented 24 November without editing `iov_diagnosis`; section 9. |
| Validation pass (1,000 cases, five methods) | Run 24 November: 5,000/5,000 predictions, 0 failures, 13,470 calls, $2.99, about 39 minutes in 20 shards. Results: [OPENROUTER_RESULTS.md](OPENROUTER_RESULTS.md). |
| T13 v2 signature recheck on the bundle machine | Not run; no hashed file changed against `main`. |

### Live observations, 24 November (Dubai)

The four questions left open by the listing check are answered for `deepinfra/fp8`:

- The unmodified `AgentReport` and `SingleReport` schemas are accepted in strict mode.
- The response reports model `deepseek/deepseek-v4.1-flash-1017` and provider `DeepInfra`.
- Reasoning tokens were 0 on all 21 successful calls.
- `data_collection: "deny"` leaves the endpoint eligible.

Runs on `medium_train` / `MEDIUM_01210`, one per mode:

| Mode | Run ID | Status | Diagnosis | Calls | Prompt / completion tokens | Seconds | Cost (USD) |
|---|---|---|---|---:|---:|---:|---:|
| `specialist` (congestion) | T27-20261123T200005043855Z | completed | — | 1 | 1,978 / 307 | 4.7 | 0.000187 |
| `specialists` | T27-20261123T200012621070Z | completed | — | 4 | 10,438 / 1,254 | 15.5 | 0.001209 |
| `collaborate` | T27-20261123T200031024074Z | completed | benign | 8 | 23,578 / 2,478 | 33.2 | 0.001737 |
| `collaborate --verifier-off` | T27-20261123T200107381957Z | completed | benign | 4 | 10,490 / 1,280 | 17.5 | 0.000431 |
| `single` | T27-20261123T200127798722Z | completed | insufficient_evidence | 1 | 6,955 / 834 | 9.2 | 0.000878 |

Notes:

- These are structural acceptance runs: one case, one run each. They measure nothing about accuracy, repeatability or typical latency, and no label or scorer was consulted.
- Every cited value passed the own-view citation check on the first attempt, so no correction call was made. The collaborative run held one debate round and accepted all four re-verified revisions.
- The single-agent prompt was 6,955 tokens against the 8,192 local bound, and its reply 834 against 1,024. Larger windows could hit either limit; the pilot must report the maxima (section 8.3).
- Costs vary with provider-side prompt caching (0 to 13,696 cached tokens per run), so per-case cost is not yet a stable figure.
- The archive was re-zipped from the extracted folder. Its members match the audited partition hashes; the zip's own hash does not match the audited archive hash, and the run manifests record the re-zipped hash.
- Total spend including the smoke calls: about $0.0054.

Commands (macOS/Linux paths; use `.venv\Scripts\python.exe` on Windows):

```bash
.venv/bin/python -m unittest discover -s tests -p test_openrouter.py
.venv/bin/python -m iov_openrouter.check --output artifacts/local/openrouter-listing.json
.venv/bin/python -m iov_openrouter.check --output artifacts/local/openrouter-environment.json --inference
.venv/bin/python -m iov_openrouter.run collaborate --case-id MEDIUM_01210 --environment artifacts/local/openrouter-environment.json --allow-data-egress --output-dir artifacts/local/T27-collaborate-MEDIUM_01210
```

All four forms were run here; the case runs also passed `--archive artifacts/local/Monitoring-Dataset-rezipped.zip`. Exact commands are in the verification record and each run manifest.
