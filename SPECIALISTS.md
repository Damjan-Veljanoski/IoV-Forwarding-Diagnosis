# T07 four-specialist first round

15 November 2026. Damjan's laptop implementation is verified with mocks. **T07 remains open for Osama's real-model acceptance after T02/T05.** No real LLM/GPU performance is measured here.

## Behavior and boundaries

`python -m iov_diagnosis.specialists` dispatches link, congestion, mobility and witness in canonical order. Each uses the T05 adapter once with the versioned common prompt and its own role scope. It receives the same shared loss summary plus only its assigned evidence view and citation index. No other specialist's report, score or citations enter its request. Link scores link, congestion scores congestion, mobility scores mobility, and witness scores malicious.

The existing strict schema, role/cause mapping, tool-computed coverage and citation verifier apply separately to every report. The four prompts differ by assigned role/cause/scope; their source is prompts/specialist_v1.txt plus SCOPES in diagnose.py. Source/prompt hashes are recorded. Coverage-zero evidence requires neutral abstention. Abstention with unavailable data is a structurally valid report, not an execution failure; its cause remains unassessed.

Configs/specialists.json fixes one round, four roles, at most four model calls and no retries. Dispatch is sequential. Every inner tool/model/validation event checkpoints the combined trace, including current call counts. Failed roles retain explicit statuses and other roles still run; their valid reports are preserved. A partial execution is not presented as completed and cannot be replayed as a substantive verdict. Unknown token counts remain null; known subtotals and unmeasured-call counts are separate.

Citation failures are retained in verification and flagged in correction_requested. A schema-valid first round can therefore complete with unresolved citations; it is not proof of cause support or correctness. No correction, debate, peer sharing, payment/reputation update or final relay verdict is executed here. **T09 implements those integrated workflow steps and case-wide time/token limits.** Each call retains T05's socket/payload/output limits; there is no strict case-wide wall-time deadline at this stage.

## Verified mock command

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.specialists --split medium_train --case-id MEDIUM_01210 --mock-reports artifacts/decision/controlled_reports.json --output-dir artifacts/local/T07-mock
.\.venv\Scripts\python.exe scripts/verify_specialists.py
```

The controlled fixture predates T07 and contains synthetic specialist scores with actual training-case citations. Mock transport returns those reports without consulting hidden truth or manufacturing a verdict from the evidence. The four evidence tools really execute, but no network/model call occurs. Token usage is unknown, not invented. Integration timing is CPU/mock timing, not inference throughput. Use a new/empty destination for each attempt.

The verifier exercises this supported-report path, a separate synthetic case with all causal evidence unavailable, and a controlled coverage failure on congestion. Supported reports all pass their own-view citation checks. The missing-data case has four neutral abstentions. Failure yields three retained valid reports, one explicit invalid_report and overall partial_failure. A separate deterministic review of the complete controlled reports is checked as T08 integration; this is not a real diagnostic result or T09 execution. Replay of the failed attempt is rejected.

## Osama's pending real-model command

After the real T02 environment check and T05 single-role acceptance:

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.specialists --split medium_train --case-id MEDIUM_01210 --environment artifacts/local/gpu-environment.json --output-dir artifacts/local/T07-live
```

Executed and accepted 16 November on three training cases, with recorded limitations; see [live acceptance](artifacts/specialists/T07_live_acceptance.json). Return the full trace, four role traces, reports, run manifest, T02 environment/model identity and failures. Check that scopes and citations reflect each role, coverage matches the tools, and unavailable causal evidence causes abstention in suitable additional training cases. A mock pass does not establish the model obeys these requirements. The environment record is linked by hash, not authenticated by this adapter. The CLI permits medium_train only; validation/test inference uses the versioned batch runner with the required configuration/freeze.

Under the 16 November independent completion policy, Osama chooses and records suitable training checks, validates this evidence, closes T07 when acceptance passes and continues to T09 without Damjan approval. Wait only for an actual missing implementation/configuration prerequisite. See GPU_HANDOFF.md.

## Artifacts and verification

Each run writes trace.json, roles/link.json, roles/congestion.json, roles/mobility.json, roles/witness.json, reports.json and run_manifest.json. The manifest records revision, config/workflow/prompt/policy/contract/archive/source hashes, exact command, origin, counts, runtime and file hashes. Reports carry case/split and execution status for safe deterministic replay. Raw traces include course observations and stay under ignored artifacts/local in the documented commands.

All **82 suite tests passed**. Tests cover distinct role scopes/common loss, supported own-view claims, coverage and cause mapping, cross-role citation rejection without retries, missing-data abstention, partial/service failure checkpoints, unknown usage, workflow limits, invalid input, CLI output preservation and failed replay. [Verification](artifacts/specialists/verification.json) retains concise commands, run IDs, case types, statuses, timings and hashes; raw traces remain local. No validation/test cases or real model calls were used. Dependencies, T05 source code and baseline/RF/feature-study results are unchanged.

Damjan's next laptop task is T09 correction/debate orchestration. T07 stays Waiting for Osama's live acceptance; it is not marked Done.

T09 laptop integration is now implemented and mock-verified with 100 passing tests; see [ORCHESTRATION.md](ORCHESTRATION.md). The standalone T07 first-round CLI and its real-model acceptance requirements remain unchanged.
