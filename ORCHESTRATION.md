# Bounded collaborative diagnosis (T09)

`python -m iov_diagnosis.collaborate` runs a LangGraph workflow over one case using the T05 adapter, the verifier, arbiter, witness gate and simulated ledger.

```mermaid
flowchart LR
    A[Four first-round reports] -->|Repair needed| C[At most one correction per role]
    A -->|No repair needed| V[Deterministic arbitration]
    C --> V
    V -->|Malicious vs leading benign gap below the debate margin| D[One debate round]
    V -->|Otherwise| F[Finalize]
    D --> F
```

Attempts, actions, corrections, arbitrations, accepted and discarded revisions and the final state are checkpointed in `trace.json`. Finalization applies the simulated ledger once. No scorer or hidden truth is consulted.

## Correction and debate

- Schema or transport failures, or the verifier's correction request, allow one correction per affected role. Feedback holds only that role's prior valid report, its validation results and per-citation repair reasons ([prompts/correction.txt](prompts/correction.txt)). A failed correction keeps any prior valid report. A role with no structurally valid report prevents a substantive verdict.
- First arbitration requests a debate when |malicious support − highest benign support| < the debate margin (strict). A tie between benign causes alone never triggers it.
- Debate context is frozen after correction: each other specialist contributes only its own cause, own score and passed citations ([prompts/debate.txt](prompts/debate.txt)). Peer facts are context, not permission to cite another role's evidence.
- Each role may revise once. Every revision is re-verified against its own view. **A changed score without a passed own-view citation is discarded and the pre-debate report kept.** An unchanged score with weaker citations is re-verified and discounted.
- Only the arbiter recomputes the verdict, once. There is no second debate and no correction after debate.

## Limits and failures

[configs/orchestration.json](configs/orchestration.json) versions the case-wide limits: admitted model calls, model turns, corrections, debate rounds, wall time and reserved tokens. Each call reserves num_ctx + num_predict without refund. Known response counts are checked against per-call and total bounds; missing usage stays unmeasured. The case clock covers graph execution. Each request's socket timeout is reduced to the remaining case time; after local expiry no further calls start and late responses cannot change reports, budget or ledger. A local timeout cannot certify remote cancellation.

Unresolved structural or service failure, invalid input or an exhausted case budget produces a null diagnosis with an explicit failure status. It is never converted into a completed insufficient-evidence verdict and never creates a penalty.

## Commands

```powershell
# Mock: controlled reports repeated in every phase, or a per-phase script of responses and failures
.\.venv\Scripts\python.exe -m iov_diagnosis.collaborate --case-id <CASE_ID> --mock-reports <reports.json> --output-dir artifacts/local/collaborate-mock
.\.venv\Scripts\python.exe -m iov_diagnosis.collaborate --case-id <CASE_ID> --mock-script <script.json> --output-dir artifacts/local/collaborate-script
# Live
.\.venv\Scripts\python.exe -m iov_diagnosis.collaborate --case-id <CASE_ID> --environment artifacts/setup/environment.json --output-dir artifacts/local/collaborate-live
```

The CLI writes `trace.json`, `prediction.json`, `reports.json` and `run_manifest.json`. It accepts relay_train only.

## Verifier-off variant

The workflow accepts `verifier_enabled=False` for experiment E4: neutral verification weights, no correction loop and empty passed-citation peer lists. The own-view check is kept only to decide rollback of changed debate scores. See [BATCH_RUNNER.md](BATCH_RUNNER.md).

## Tests

`tests/test_workflow.py` covers strict, equal and near-margin debate triggers, peer-snapshot filtering, supported revisions and unsupported-score rollback, malformed JSON and truncation, service loss, bounded correction and debate, call/turn/token/deadline failures, late-response isolation, the benign-assessment requirement and CLI output preservation.
