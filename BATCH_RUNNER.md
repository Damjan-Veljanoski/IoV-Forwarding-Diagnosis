# Matched comparator and resumable batch runner (T10)

`python -m iov_diagnosis.batch` runs a fixed case list through any of the five registered methods; `python -m iov_diagnosis.batch_score` scores a run separately.

## Methods

| Method | Description |
|---|---|
| threshold (B1) | Fitted threshold config; see [BASELINE_EVALUATION.md](BASELINE_EVALUATION.md). |
| random_forest (B2) | Fitted model directory; see [RANDOM_FOREST.md](RANDOM_FOREST.md). |
| single_agent (B3) | One structured call over the union of the four evidence views, shared loss context and citation index ([prompts/single_agent.txt](prompts/single_agent.txt)). No verifier, correction or arbiter; the model decides its own label. |
| collaborative | The full workflow in [ORCHESTRATION.md](ORCHESTRATION.md). |
| verifier_off (E4) | The workflow with verification and correction disabled (below). |

All LLM methods share the model tag, decoding settings, seed and case IDs from [configs/diagnosis.json](configs/diagnosis.json); each repetition uses the same seed. CPU baselines run once per case at repetition 0; LLM methods run once per requested repetition. The runner does no feature selection or threshold search. Live LLM batches require a T02 environment record reporting verified inference for the configured model.

## Verifier-off definition

Report citation filtering, discounting and the correction loop are disabled; active reports use verification weight 1. Schema, role/cause, coverage, unavailable-data abstention, the witness gate and the benign-assessment requirement remain. Peer passed-citation lists are empty. The own-view check still decides rollback of changed debate scores.

When collaborative and verifier_off run in the same batch (collaborative listed first), verifier_off replays collaborative's committed first-round responses for the same case and repetition from its trace, all four roles or none. If they are unavailable the record is `shared_first_round_unavailable` (no fresh fallback); a differing request gives `shared_first_round_mismatch`. Both stay in every denominator. Reused durations are debited from the case deadline; records keep `runtime_s`, `reused_debit_s` and `effective_runtime_s` separately, and report shared tokens separately. A verifier_off batch without collaborative runs its own first round and records `first_round_source: independent`.

## Concurrency

`concurrency` in [configs/batch.json](configs/batch.json) sets how many keys one batch writer runs at once and is bound into every protocol. Start the Ollama server fresh with a matching `OLLAMA_NUM_PARALLEL`. A timeout with unknown remote state stops new dispatches and drains running keys. A crash marks in-flight keys interrupted; none is re-executed.

## Resume and accounting

Each case/split/method/repetition has a SHA-256 key and one attempt directory. Trace checkpoints precede calls; `outcome.json` is committed before the terminal record, so resume recovers committed outcomes without new inference. Completed terminals, including failures, never rerun. A key that died before a durable outcome becomes an interrupted failure with partial costs. `--max-new N` bounds new executions and leaves the run resumable; `--resume` continues it.

The protocol binds ordered cases, methods, repetitions, origin, source files, prompts, configs, archive, contract, fitted-model bytes, dependency lock and runtime versions, and the environment or mock-spec identity. Resume rejects drift, unexpected keys, record/outcome disagreement and changed traces. Keep the checkout unchanged while a batch runs. Exit 0 means complete accounting, 2 an intentionally incomplete run, 1 a preflight or integrity error. Failed executions have a null diagnosis; unknown measurements stay null.

## Scoring and the test gate

Inference imports no scorer and reads no ground truth. `batch_score` checks terminal and trace integrity and archive identity, loads scoring-only labels, and scores every method and repetition with three-class accounting; missing predictions count as failures. Each scoring creates a new timestamped result set.

Before any test partition is loaded, the runner requires a freeze marker (version 1, status frozen) whose `protocol_sha256` equals the exact planned protocol; see [EXPERIMENT_PROTOCOL.md](EXPERIMENT_PROTOCOL.md).

## Commands

```powershell
Set-Content -LiteralPath artifacts/local/cases.json -Value '["<CASE_ID>"]' -Encoding utf8
.\.venv\Scripts\python.exe -m iov_diagnosis.batch --cases artifacts/local/cases.json --methods single_agent collaborative verifier_off --repeats 2 --environment artifacts/setup/environment.json --output-dir artifacts/local/batch-run
.\.venv\Scripts\python.exe -m iov_diagnosis.batch --cases artifacts/local/cases.json --methods single_agent collaborative verifier_off --repeats 2 --environment artifacts/setup/environment.json --output-dir artifacts/local/batch-run --resume
.\.venv\Scripts\python.exe -m iov_diagnosis.batch_score --run-dir artifacts/local/batch-run
```

## Tests

`tests/test_batch.py` covers single-agent behaviour, neutral verifier weights with the retained debate guard, the shared first round and its failure modes, matched repeats, CPU-once policy, committed-outcome recovery, interrupted and failure retention, config and trace drift, missing-prediction denominators, lock exclusion, concurrency, timeout halt, the freeze guard and separate scoring.
