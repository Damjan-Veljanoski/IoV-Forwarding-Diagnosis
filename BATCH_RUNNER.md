# T10 matched comparator and resumable batch runner

15 November 2026. Damjan's laptop implementation is verified. **T10 stays open for Osama's live matched-model, timing and token acceptance.** Mock comparisons below are integration checks, not measured LLM performance. All **114 tests pass**.

**16 November execution policy:** Osama validates and records his own live acceptance evidence, marks T10 Done when all checks pass and continues to T12 without waiting for Damjan approval. He can prepare fixed training acceptance/pilot case lists and compute the timing forecast himself. Damjan supplies genuine missing implementation/configuration deliverables, including the T13 frozen protocol/case manifests before tests. A later cross-check by Damjan is nonblocking. See GPU_HANDOFF.md for the dependency map.

## Methods and matching

The registered methods are threshold (B1), random_forest (B2), single_agent (B3), collaborative, and verifier_off (E4). Configs/batch.json versions their definitions and repeat/resume policy. RF uses the saved full-feature T26 model (200 trees, minimum leaf size 2), without retraining. Threshold uses the saved 0.75 validation-selected configuration. The runner does no feature selection or threshold search.

B3 makes one structured model call with the union of the same four permitted evidence views, shared loss context and citation index. It outputs diagnosis, confidence, citations and a short rationale. It has no citation verifier, correction or deterministic arbiter; the model decides its label. Structural response checks, usage limits and failure handling remain. Prompts/single_agent_v1.txt versions its instructions. References remain unverified output, not authenticated evidence.

All LLM methods use the identical model tag, temperature, seed, context/output settings and selected case IDs from configs/diagnosis.json. Each repetition uses that same seed; it does not silently increment it. Cases/methods run in the explicitly recorded order, so cold/warm runtime effects should be assessed during T12. B3 receives all source views in one request; the collaborative method receives them through scoped requests. Equal available observations do not mean equal call counts or identical prompts. Osama must check actual context fit/truncation and usage during the real pilot; no tokenizer/GPU check is claimed here.

CPU baselines run **once per case at repetition 0**. LLM methods run once per requested repetition. For one case, all five methods and two repetitions therefore produce eight terminal records: two CPU records and six LLM records. Per-method/per-repetition scoring preserves matched denominators. CPU-only and GPU-only batches can use the same case list; their protocol signatures differ by selected methods/environment, and later analysis must join explicit IDs/run IDs rather than conflate signatures.

## Verifier-off definition

The E4 variant disables report citation filtering/discounting and the entire correction/retry loop. Schema, dispatched role/cause, computed coverage, unavailable-data abstention, deterministic witness gate and benign-assessment requirements remain. Active reports use **verification weight 1**, retaining confidence x coverage x own score. No citation is falsely marked passed: peer passed-citation lists are empty in this condition.

The mandatory own-view safeguard for **changed debate scores** remains: that narrow guard runs the own-view checker to decide rollback, without using its verification fraction as the ablated fusion weight or adding corrections. Debate trigger, frozen score snapshot, budgets and final deterministic arbitration otherwise remain. This operational definition is explicit because the project's instructions preserve own-view debate checks. The ablation is not a claim that every evidence check in the program is removed. Osama checks live E4 results against this definition and records discrepancies for T13; no separate approval is needed.

## CPU-only command: usable before GPU setup

Create an explicit JSON list of case IDs; the demo remains medium_train/MEDIUM_01210:

```powershell
New-Item -ItemType Directory -Force artifacts/local | Out-Null
Set-Content -LiteralPath artifacts/local/T10-cases.json -Value '["MEDIUM_01210"]' -Encoding utf8
.\.venv\Scripts\python.exe -m iov_diagnosis.batch --cases artifacts/local/T10-cases.json --methods threshold random_forest --output-dir artifacts/local/T10-cpu
.\.venv\Scripts\python.exe -m iov_diagnosis.batch_score --run-dir artifacts/local/T10-cpu
```

An equivalent CPU-only smoke completed two predictions without a GPU. This is one-case development execution, not a new baseline benchmark. To reproduce the all-method mock integration, run:

```powershell
.\.venv\Scripts\python.exe scripts/verify_batch.py
```

The verifier generates explicit mock inputs under artifacts/local and records exact CLI commands in [verification](artifacts/batch/verification.json). It runs all five methods/two repetitions, stops after three new results, resumes, confirms unchanged prior bytes/no repeated work, scores separately, rejects seed drift and unfrozen test execution, and checks a failed single-agent result remains failed on resume. The threshold/RF outputs independently match their existing inference functions. The mocks do not derive labels from truth.

## Pending command for Osama

After the passed T02 environment and T05/T07/T09 live checks, use the same recorded training case-list file across methods. Osama can prepare it directly:

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.batch --cases artifacts/local/T10-cases.json --methods single_agent collaborative verifier_off --environment artifacts/local/gpu-environment.json --output-dir artifacts/local/T10-live
.\.venv\Scripts\python.exe -m iov_diagnosis.batch_score --run-dir artifacts/local/T10-live
```

Executed 16 November on 13 fixed training cases with all five methods and two repetitions, including a resume test; see [T10/T12 live record](artifacts/batch/T10_T12_live_acceptance.json). Live LLM batches require a ready T02 record reporting verified inference, the configured tag and a nonempty model digest. That is a linked provenance check, not server/hardware attestation. Record actual machine/model identity. Use `--repeats` under the versioned pilot/evaluation plan; five is the proposed main-run target, not a measured compute guarantee. Default repeats is one. Osama records and validates run/score manifests, predictions, raw case traces and failures, then continues without an approval wait. Real-model correctness, throughput, context fit and cancellation remain pending.

## Resume and durable accounting

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.batch --cases artifacts/local/T10-cases.json --methods threshold random_forest --output-dir artifacts/local/T10-cpu --resume
```

Each case/split/method/repetition gets a SHA-256 key and one attempt directory. Atomic trace checkpoints precede calls. Outcome.json is committed before the terminal-record cache, so resume can recover a committed outcome without another inference. Completed terminals, **including failures**, never rerun in that run. If the process died before a durable outcome, resume records the interrupted key as a failure with unknown final cost and known partial costs; it does not silently allocate a new inference budget. Other unprocessed keys continue. To deliberately repeat a failed experiment, register a new run/protocol and preserve both results rather than selectively replacing failures.

Kernel byte/flock locking permits one local writer and releases on process death; the small lock file can remain. `--max-new N` bounds new executions and leaves an incomplete run for resume. Per-case deadline expiry that cannot confirm remote completion halts the batch; check the GPU service is idle/recovered before explicitly resuming. The runner does not certify cancellation or coordinate multiple machines sharing one output filesystem.

Protocol identity binds ordered cases/methods/repetitions/origin, source/prompts, configs, archive, contract, fitted-model bytes, dependency lock and runtime versions, plus the environment or mock-spec identity. Resume rejects drift, unexpected terminal keys, record/outcome disagreement and changed traces. Keep the code/config/data checkout unchanged while a batch is running; source files are fingerprinted at startup/resume, not continuously sandboxed or snapshotted. Transfer a fixed revision to Osama, not an actively edited shared working tree.

Predictions.jsonl is a rebuildable cache of authoritative records. A complete batch means all expected keys are terminal, not that every prediction succeeded: check successful_predictions/failed_predictions and each execution_status. CLI exit 0 means complete accounting; 2 means intentionally incomplete/stopped; 1 means preflight/integrity error. Failed executions have diagnosis null. Unknown token/runtime measurements remain null and are never filled with zero. Interrupted attempts retain partial costs but cannot claim a complete cost total. Traces include the exact requests, responses accepted by schema, budget data and simulated ledger outcomes; raw course observations stay in ignored artifacts/local in the documented commands.

## Scoring and test freeze

**17 November v2:** the preparation now emits twelve evaluation markers: four unsharded CPU jobs and eight GPU halves. Main E1/E4 has three repetitions; secondary E1 has one exploratory pass. Validation jobs stay unsplit with unchanged protocol hashes. Concurrency/server state is a separate execution contract; the batch runner still checks its exact inference protocol and has no new worker threads or server-setting enforcement. After both halves finish, scripts/merge_protocol_runs.py validates the group receipt and every frozen shard and optionally scores the full split. Do not average per-shard F1 or treat shards as repetitions. [Current contract](EXPERIMENT_PROTOCOL.md), [132-test verification](artifacts/protocol/sharding/verification.json).

[T13 preparation tooling](EXPERIMENT_PROTOCOL.md) now generates the explicit case lists, candidate protocol hashes and readiness template used by the freeze workflow. It uses this runner's existing protocol_for/hashed/expected_keys helpers and does not modify the runner or its test guard. The current expanded suite passes 125 tests; the original T10 verification above is a historical 114-test checkpoint.

Inference imports no scorer and reads no ground truth. `python -m iov_diagnosis.batch_score` is a separate evaluation command: it checks terminal/trace integrity and archive identity, loads scoring-only labels, then scores every expected group using the existing three-class accounting. Partial runs keep missing predictions as failures. Wrongful simulated ledger loss is computed on the evaluation side; missing ledger events are counted as unmeasured. Each score invocation creates a new timestamped result set with contributing terminal hashes; scores/latest.json is only a pointer. Scoring never launches inference or edits raw results.

Training/validation runs are development. Before any test partition is projected, the runner requires the published T13 freeze JSON with version 1, status frozen, and protocol_sha256 equal to the exact planned protocol. That binds its case list, model/configs/source/runtime and methods. Damjan produces this configuration/manifest deliverable; Osama checks the published identity and starts when it matches, without another approval. T13 can use batch.protocol_for(...) and batch.hashed(...) to prepare/check this identity without inference; T10 does not manufacture an official freeze. The marker is a versioned process gate, not a cryptographic approval authority. All actual supplied test partitions remain unmeasured; tests use only a separately generated synthetic test-named archive to exercise the gate.

## Acceptance evidence

The expanded suite covers single-agent union/options/one-call behavior, neutral verifier weights/no corrections/retained debate guard, matched repeats, CPU-once policy, committed-outcome recovery without repeated calls, interrupted/failure retention, output/config/trace drift, missing-prediction denominators, lock exclusion, timeout batch halt, freeze guards, and separate CLI scoring. Prior T05/T07/T09 default behavior is covered by the same full suite. Their earlier source/verification snapshots are retained under artifacts/batch/prior; those historical run records describe their original source versions.

[Verification](artifacts/batch/verification.json) records the all-method integration run, separate failure run, exact commands, hashes and source versions. These mock result tables must not enter measured LLM comparison tables. Original RF/threshold selections and T25 feature conclusions are unchanged. Dependencies were not installed or changed. T10 stays Waiting for Osama's real matched acceptance. The next shared milestone is T12's timing pilot and T13 configuration/experiment freeze; Damjan can prepare manifests, analysis/reproduction tools and documentation while Osama runs the GPU checks.
