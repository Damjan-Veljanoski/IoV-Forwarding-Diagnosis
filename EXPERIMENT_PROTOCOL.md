# Protocol preparation, readiness and freeze (T13)

`scripts/prepare_protocol.py` prepares validation and test protocols from [configs/experiment_plan_relay.json](configs/experiment_plan_relay.json), checks a readiness receipt, and publishes freeze markers. It never runs inference. It needs the complete study archive, whose identity is checked against [the split audit](artifacts/split_study/relay_split_v1/materialization_audit.json).

## Planned jobs

Each partition has a CPU job (threshold and random_forest, once) and a GPU job (single_agent, collaborative and verifier_off at the planned repetitions): one repetition on relay_validation, `llm_repetitions` on relay_test, and the per-split counts on the challenge sets. Extensions (E2, E3, E5–E7) need their own definitions before execution.

## Prepare

```powershell
.\.venv\Scripts\python.exe scripts/prepare_protocol.py prepare --output-dir artifacts/local/preparation
```

Preparation reads only `sample_id` from each row, verifies partition hashes, counts and ordered-ID hashes against the audit, and writes `plan.json`, `cases/*.json`, `protocols/*.json`, `preparation.json`, `commands.json` and `readiness.template.json`. Validation commands are runnable after T10/T12 evidence; test commands contain a `PUBLISHED_FREEZE_DIR` placeholder. Any change to model, configs, archive, source, prompts or runtime produces different protocols. Use a new destination each time.

## Readiness receipt

Copy `readiness.template.json` to `readiness.json` and fill it with actual evidence:

- `operator`, and the matching `preparation_sha256` and `configuration_sha256`.
- `T10` and `T12`: status passed, the path and SHA-256 of a saved evidence report, and a conclusion for this candidate. `T12` also records repetitions, estimated and available GPU hours, concurrency and pilot cases per LLM method (at least ten each, with a feasible forecast).
- `validation_runs`: the CPU and GPU relay_validation run directories and their score directories. The checker verifies exact protocols, every terminal and trace hash, complete accounting and score hashes.
- Each required decision in the plan: status resolved and a rationale.

```powershell
.\.venv\Scripts\python.exe scripts/prepare_protocol.py check --prepared artifacts/local/preparation --readiness artifacts/local/preparation/readiness.json
```

Exit 0 means readiness passes, 2 lists outstanding evidence, 1 is an invalid bundle or drift.

## Freeze

```powershell
.\.venv\Scripts\python.exe scripts/prepare_protocol.py freeze --prepared artifacts/local/preparation --readiness artifacts/local/preparation/readiness.json --output-dir artifacts/local/freeze
```

Refuses pending evidence without creating output. On success it writes one batch-compatible freeze marker per test job and a `freeze_manifest.json` linked to the preparation, receipt and evidence hashes. Existing destinations are never overwritten. Substitute the published marker path into each test command; the batch runner checks the exact protocol hash before loading test data. Rerun the check before execution; any drift requires a new version.

## Tests

`tests/test_protocol.py` exercises preparation on a synthetic archive, ID-only reading, pending and stale refusal, evidence binding, budget checks and marker compatibility with the runner.
