# Four-specialist first round (T07)

`python -m iov_diagnosis.specialists` dispatches link, congestion, mobility and witness in canonical order, each through the T05 adapter once. Link scores link, congestion scores congestion, mobility scores mobility, and witness scores malicious.

## Behaviour

- Each request holds the shared loss summary plus only that role's evidence view and citation index. No other specialist's report, score or citations enter it.
- Schema, role/cause mapping, tool-computed coverage and the citation verifier apply separately to every report. Zero causal coverage requires a neutral abstention, which is a valid report whose cause remains unassessed.
- [configs/specialists.json](configs/specialists.json) fixes one round, four roles, at most four model calls and no retries. Dispatch is sequential, and every tool, model and validation event checkpoints the combined trace.
- A failed role keeps an explicit status while the other roles still run. A partial execution is never presented as completed and cannot be replayed as a verdict.
- Citation failures are recorded and flagged for correction; no correction, debate, peer sharing, ledger update or final verdict happens here. [ORCHESTRATION.md](ORCHESTRATION.md) adds those steps.

## Commands

```powershell
# Mock: a JSON file with four controlled reports (no model call)
.\.venv\Scripts\python.exe -m iov_diagnosis.specialists --case-id <CASE_ID> --mock-reports <reports.json> --output-dir artifacts/local/specialists-mock
# Live
.\.venv\Scripts\python.exe -m iov_diagnosis.specialists --case-id <CASE_ID> --environment artifacts/setup/environment.json --output-dir artifacts/local/specialists-live
```

Each run writes `trace.json`, `roles/<role>.json`, `reports.json` and `run_manifest.json` (revision, config/workflow/prompt/policy/contract/archive/source hashes, command, origin, counts, runtime and file hashes). The CLI accepts relay_train only; validation and test inference go through the batch runner.

## Tests

`tests/test_specialists.py` covers distinct role scopes and common loss context, supported own-view claims, coverage and cause mapping, cross-role citation rejection without retries, missing-data abstention, partial and service failure checkpoints, unknown usage, workflow limits, invalid input, output preservation and failed replay.
