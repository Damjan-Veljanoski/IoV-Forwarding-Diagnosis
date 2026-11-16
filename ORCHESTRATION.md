# T09 bounded collaborative diagnosis

15 November 2026. Damjan's laptop implementation is mock-verified. **T09 remains open for Osama's real-model integration acceptance.** No real LLM/GPU performance or final-test results were measured.

## Implemented graph

The installed, locked LangGraph runtime executes conditional nodes: first reports, optional correction, deterministic arbitration, optional debate, and finalization. It uses the T05 scoped request/report adapter and existing verifier, arbiter, witness gate and simulated ledger.

```mermaid
flowchart LR
    A[Four first-round reports] -->|Repair needed| C[At most one correction per role]
    A -->|No repair needed| V[Deterministic arbitration]
    C --> V
    V -->|Malicious versus leading benign gap below 0.15| D[One debate round]
    V -->|Otherwise| F[Finalize]
    D --> F
```

The saved [actual graph](artifacts/orchestration/workflow.mmd) includes the failure/deadline route from the initial node. Raw attempts, actions, corrections, arbitrations, accepted/discarded revisions and final state are checkpointed in trace.json. Finalization invokes the simulated ledger once; failed executions defer reward without punitive loss. No scorer or hidden truth is consulted.

## Correction and debate contract

Each role receives its own observations plus common loss context. After first calls, schema/transport failures or the verifier's correction request allow one correction per affected role, capped at four total. Feedback contains only that role's prior valid report and validation results; invalid raw text/hidden thinking is not echoed. A failed correction retains any prior valid report; a role with no structurally valid report after repair prevents a substantive case verdict. A schema-valid but citation-deficient report remains unassessed/discounted under existing deterministic rules.

First arbitration compares malicious support against the highest benign support using **strict gap < 0.15**. Equality does not trigger; a benign/benign tie alone is irrelevant. T09 removes a pre-existing 1e-12 equality suppression that incorrectly skipped some gaps just below the boundary. Full-precision support calculations remain unchanged.

Debate context is frozen after correction. Each other specialist contributes only its own cause, own score and passed citations. No confidence, coverage, rationale, failed citations or later revisions are shared. All revisions therefore see the same pre-debate snapshot, independent of execution order. These peer facts are context, not permission to cite another role's evidence. Each role may revise once and every revision passes the original own-view schema/coverage/citation checks.

**A changed score without a passed own-view causal citation is discarded, retaining the pre-debate report.** A malformed/failed optional revision likewise retains the existing valid report; its failed attempt and cost remain in the trace. An unchanged score with weaker citations is still reverified/discounted; it does not inherit prior verification. There is no new correction loop after debate. Only the deterministic arbiter recomputes the disputed verdict, once; an unresolved small gap never starts another debate.

## Limits and failure semantics

Configs/orchestration.json versions default limits: 12 admitted model calls, 12 model turns, four corrections, one debate, 300 seconds and 110,592 reserved tokens. Prompts/correction_v1.txt and prompts/debate_v1.txt version the additional instructions. The base model config remains configs/diagnosis.json.

Before each call, reserve **num_ctx + num_predict** (8192 + 1024 = 9216) without refund. This is conservative allocation, not a measured token count, and assumes the server respects its configured context/output caps. Known response counts are checked against per-call and total bounds. Missing usage remains unmeasured, with a known subtotal and unknown-call count; zero known tokens is not a zero-cost claim. Each admitted call is one model turn. Denied admission consumes no model call, though its attempted tool/request preparation remains visible.

The case clock covers graph execution including evidence preparation/checkpoints, not CLI archive/provenance preflight. Deadline checks occur at stage/call boundaries and before finalization. Each request's socket timeout is reduced to the remaining case time, and local waiting is also bounded by that deadline. Transport runs in one isolated daemon worker per call; after local deadline expiry no further calls start, and late responses cannot mutate reports, budget or ledger. **Local timeout cannot certify remote GPU cancellation.** Osama must validate server behavior during live integration. Local serialization/checkpoint overhead can slightly exceed the nominal deadline; this is not a real-time scheduler.

Unresolved structural/service failure, invalid input or any exhausted case budget produces diagnosis null with an explicit failure status. It is not converted to completed insufficient evidence, and cannot create reputation/payment withholding. A completed insufficient-evidence verdict is reserved for a successfully executed but evidentially inconclusive decision. Optional failed debate revisions may fall back to valid prior reports, but a case-wide budget failure aborts even if a prior provisional verdict existed.

## Verified mock command

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.collaborate --split medium_train --case-id MEDIUM_01210 --mock-reports artifacts/decision/controlled_reports.json --output-dir artifacts/local/T09-mock
.\.venv\Scripts\python.exe scripts/verify_orchestration.py
```

The controlled scores are synthetic; the evidence tools execute on a real training window. Mock transport repeats those reports across phases and supplies no measured token counts. No hidden truth, actual model, GPU throughput or diagnostic accuracy is inferred from this run. Use a fresh/empty destination per attempt. `--mock-script` instead accepts per-phase report/response/error entries for explicit failure/correction scenarios; unspecified correction/debate entries repeat their first-round entry. The verifier retains actual scripts/configs next to local traces.

The CLI saves trace.json, prediction.json, reports.json and run_manifest.json. Provenance includes revision, exact command, source/config/prompt/policy/contract/archive identifiers and optional T02 environment-record hash. Raw observations and peer citations stay in ignored artifacts/local. The environment hash links a record; it does not authenticate its contents. Failed bundles remain rejected by deterministic replay.

## Osama's pending live command

After real T02/T05/T07 checks:

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.collaborate --split medium_train --case-id MEDIUM_01210 --environment artifacts/local/gpu-environment.json --output-dir artifacts/local/T09-live
```

Executed 16 November on three training cases: correction, limits, failure semantics and replay pass live; with prompt v1, debate/rollback and substantive verdicts were not reachable because link/witness citations never verified ([v1 record](artifacts/orchestration/T09_live_acceptance.json)). Prompt v2 (refinements R36: policy-rendered citation rules and per-citation repair guidance) fixed this; T09 was accepted on nine training cases, see [v2 live acceptance](artifacts/orchestration/T09_v2_live_acceptance.json). Return all artifacts, the actual environment/model identity and failures. Additional training traces must exercise correction/debate and unavailable evidence as encountered; naturally occurring model mistakes are not guaranteed on the first case. Osama validates the live integration against these requirements, records evidence and closes T09 when acceptance passes; no Damjan approval is required under the 16 November policy. He then proceeds to T10. The CLI permits medium_train only; validation selection/freeze and final tests remain later tasks. Missing laptop fixes can block the dependent check, while unrelated ready work continues.

## Evidence and next step

All **100 tests pass**, including strict/equal/near-margin checks, peer-snapshot filtering, supported revisions and unsupported-score rollback, malformed JSON/truncation, service loss, bounded correction/debate, call/turn/token/deadline failures, late-response isolation and CLI preservation. An additional end-to-end synthetic malicious case checks the benign-assessment gate, witness corroboration and simulated penalty; abstaining a benign role blocks accusation. The verifier runs five MEDIUM_01210 mock CLI scenarios: direct arbitration, debate, correction/rollback, service failure and call-limit exhaustion. Successful results independently match the deterministic arbiter; failures have no verdict/penalty. [Verification](artifacts/orchestration/verification.json) records commands, run IDs, hashes and mock durations. Earlier T05/T07 source/verification snapshots are retained under artifacts/orchestration/prior; their compatible default CLI checks are refreshed for the shared adapter hook.

The initial test run had one fixture assertion failure: an unspecified debate response repeated an intentionally invalid first-round citation. The fixture now explicitly supplies the repaired debate report. No runtime rule was weakened. Prior baseline/RF/feature-study metrics are unchanged. The strict-margin fix affects only the previously suppressed near-boundary interval; no frozen model evaluation has occurred. New runtime defaults remain provisional until Osama's timing/model checks and T13 freeze.

## T10 integration checkpoint

The default verified workflow is now covered by the 114-test suite. T10 adds an optional verifier_enabled flag (default true) and a corresponding verification callback in the adapter. The verifier-off condition uses neutral weights, no correction loop and no passed peer citations; it retains the mandatory own-view check solely for rollback of changed debate scores. Structural/coverage/witness and benign-assessment rules remain. [BATCH_RUNNER.md](BATCH_RUNNER.md) versions this precise ablation and the durable runner/scorer interfaces. Original T05/T07/T09 verification/source snapshots remain under artifacts/batch/prior and describe their historical source versions; [T10 verification](artifacts/batch/verification.json) records current shared source hashes. Real-model acceptance still belongs to Osama.
