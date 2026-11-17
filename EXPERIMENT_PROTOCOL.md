# T13 validation, execution scope and frozen shard protocols

17 November 2026. The v2 candidate implements Osama's measured T12 fallback. **No official freeze or final test run is created by this preparation.** Osama validates and closes his GPU milestones independently; Damjan supplies the actual final configuration/freeze deliverable after the remaining evidence and decisions exist.

## Scope and budget

Configs/experiment_plan.json now distinguishes the main comparison from exploratory secondary checks:

| Partition | Cases | CPU terminals (once) | LLM terminals | LLM repetitions/methods |
|---|---:|---:|---:|---|
| medium_validation | 1,000 | 2,000 | 3,000 | Once, single/full/verifier-off |
| medium_test | 1,000 | 2,000 | 9,000 | Three, single/full/verifier-off (E1/E4) |
| easy_test | 500 | 1,000 | 1,000 | Once, single/full (E1) |
| hard_stress_test | 1,000 | 2,000 | 2,000 | Once, single/full (E1) |
| case_heldout_test | 500 | 1,000 | 1,000 | Once, single/full (E1) |

All original cases/partitions remain intact. The [course brief, section 6](Final_Project_Specifications.pdf#page=3) requires three repetitions of the main stochastic comparisons; it does not impose three repeats on every exploratory secondary split. Main variation is reported across its three runs even when nearly identical. Secondary results are single-pass descriptive evaluations without repetition variance. Temperature zero and a fixed seed do not establish deterministic execution.

This is a documented reduction from Assignment 2's five repetitions. Secondary E4, E7 and optional E6 variants are deferred for compute; other extensions still need separate implementations/definitions. Do not claim their results or silently treat them as completed. Primary E1/E4 has priority over secondary runs.

Forecast.json uses the measured T12 method means, the measured 1.576x two-worker speedup, 20% allowance and two fixed hours for setup/reproduction. Remaining frozen test work is about 33.6 hours before allowance, **42.4 hours including allowance/overhead**. A planning proxy formed from method p90 sums gives about 59.0 hours with those allowances; it is not a statistical upper/confidence bound. These are extrapolations from thirteen training windows, not measured final runtime or a schedule guarantee. Completed validation is excluded because both validation jobs must be complete before freezing. The operator must refresh actual available GPU hours in readiness; historical 65/78-hour windows are not reused automatically.

Saved threshold/RF and all features remain unchanged (threshold 0.75; T26 forest, 200 trees/leaf size 2; 37 numeric features and 13 training-fitted missing indicators). B3 guidance fairness, policy/witness/benign assessment and final validation decisions remain T13 work. No prompt or inference-source change is made by this tooling.

## Prepare v2 without changing the validation candidate

```powershell
.\.venv\Scripts\python.exe scripts/prepare_protocol.py prepare --output-dir artifacts/local/T13-v2
```

Use a fresh destination. Preparation reads only top-level case IDs, verifying all six original byte/count/order hashes against the audit. It does not project telemetry, access truth fields, fit RF, call a model or score official cases. Test IDs are metadata for registration, not test evaluation.

The bundle has six full case lists, eight GPU shard lists, fourteen physical jobs, ten logical groups, command arrays, execution_schedule.json, forecast.json, a v2 readiness template and per-evaluation-group execution receipt templates. Twelve test-job markers can ultimately be produced: four CPU plus eight GPU shard markers. Validation remains two unsplit concurrency-1 jobs with the **same exact batch protocol hashes** as v1. The inference configuration ID remains ecfc663a2e8853a4942dc85ff993108927ff3029734cde8cb0f64d2edb0c5988 when current inputs/runtime match. Existing matching validation results can therefore be reused; do not stop or rerun them merely for this plan/tool update.

A new execution_sha256 separately binds methods/repetitions, shard grouping, concurrency, server-state policy and the exact merge implementation. Merge-code changes are refused against an existing execution identity. V1 preparations/receipts are historical; regenerate a fresh v2 bundle and transfer matching evidence references into its receipt. The old preparation hash cannot be used as a new receipt. Do not overwrite the GPU's old preparation or raw runs. Published input bytes, environment and runtime must match; default commands use project-relative paths. Changing any prompts/*.txt or iov_diagnosis/*.py still changes every batch protocol, CPU included, and invalidates matching validation. Keep fixed checkout/config inputs while runs execute.

## Two-worker execution contract

Validation jobs stay unsplit at concurrency 1. The move to parallel-2 evaluation is an explicit runtime change supported by the small T12 pilot, which observed some output changes; unchanged signatures do not assert equal model quality across server settings. Record this limitation in the final limits/repetitions decision. Each frozen CPU split is unsharded and may run independently. Each frozen GPU logical group has two nonempty contiguous source-order halves, one batch process per half. The two parts are disjoint and concatenate to the original split exactly; sharding never changes split membership. Each shard has its own case list, run ID, output directory and exact freeze marker. Main shards use three repeats; secondary shards use one repeat and omit verifier-off.

Execution_schedule.json fixes GPU group order: medium, easy, stress, held-out. For each GPU group:

1. Finish the prior GPU group and check the server is idle. Restart Ollama **once for the group**, using the existing configured base_url and OLLAMA_NUM_PARALLEL=2. Do not change to the pilot's temporary port by editing the model config; that would change the validation candidate.
2. Send one fixed warm-up using the configured model/context and the plan's warmup: prompt `Reply OK.`, thinking off, temperature 0, seed 42, output limit 4. Capture the server setting/start/warm-up evidence in the local server log.
3. Start the two argv arrays from commands.json for that group concurrently. Run at most those two GPU batch processes; do not overlap GPU groups or restart the server between its shards. CPU work can proceed separately. Existing batch --resume semantics retain failures/interrupted attempts; inspect remote state before resuming after a local timeout.
4. Copy receipts/<group>.template.json to a completed receipt. Identify the operator, exact shard run directories, concurrency 2, OLLAMA_NUM_PARALLEL=2, restart timestamp, fixed warm-up and its single request, and server-log path/SHA-256. Record actual wall time/cancellation/other runtime limitations as available. Keep logs/traces with course observations under ignored artifacts/local.

The preparation and batch runner do not configure the server or remotely attest its environment. Concurrency/server state is a published execution contract plus operator-recorded hash-linked evidence. Marker metadata binds that contract; the existing batch guard itself checks exact inference protocol identity. The merge checker additionally refuses missing/mismatched execution receipts/log hashes. This is reproducibility accounting, not proof that remote settings were honestly reported.

## Readiness and final freeze

After T10/T12 and matching full validation complete, copy readiness.template.json to readiness.json. Preserve its version 2, preparation/configuration/execution identities. Supply operator, hash-linked JSON T10/T12 evidence and substantive conclusions for this candidate, pilot case counts for all three LLM methods, repetitions_by_split, concurrency 2, server_state_policy, and a refreshed feasible declared budget. The estimate must cover at least forecast.json's buffered mean; assess the slower planning proxy and remaining calendar margin explicitly.

Validation_runs still requires the original two complete medium_validation_cpu/gpu run directories and their score directories. All expected terminals, traces and scored artifacts must match, including failed predictions in denominators. Exact matching validation from the old preparation is accepted. Do not reuse stale evidence hashes if a published JSON report was later amended; inspect the actual report and record its exact current bytes. T10/T12 evidence and budget values are accountable owner declarations, not automatic remote verification.

Resolve all four candidate decisions with rationale: B3 guidance fairness; policy/witness/benign validation; retained features/RF; limits/repetitions. The budget/scope choice above is now concrete, while remaining model-quality decisions require actual validation evidence. Any actual changed inference inputs require corresponding new validation.

```powershell
.\.venv\Scripts\python.exe scripts/prepare_protocol.py check --prepared artifacts/local/T13-v2 --readiness artifacts/local/T13-v2/readiness.json
.\.venv\Scripts\python.exe scripts/prepare_protocol.py freeze --prepared artifacts/local/T13-v2 --readiness artifacts/local/T13-v2/readiness.json --output-dir artifacts/local/T13-freeze-v2
```

Check exits 0 for ready, 2 for pending evidence/decisions, 1 for invalid inputs/drift. Freeze refuses pending evidence without creating its destination, never overwrites an existing freeze, and launches no inference. Publish the twelve markers, freeze_manifest.json, matching preparation/case lists and fixed revision. Osama checks matching inputs and starts without another approval. The final official freeze remains pending; a working freeze path in synthetic tests does not freeze this project.

## Reconcile and score complete groups

After both GPU shards finish (or the CPU job finishes), complete the group's execution receipt and run:

```powershell
.\.venv\Scripts\python.exe scripts/merge_protocol_runs.py --prepared artifacts/local/T13-v2 --freeze-dir artifacts/local/T13-freeze-v2 --receipt artifacts/local/main-gpu-execution.json --output-dir artifacts/local/T17-main-gpu --score
```

The receipt must list every expected shard exactly once. The checker verifies the preparation/freeze, marker hashes, each run's exact protocol, terminal/outcome/trace hashes, complete record sets, exact full-split union and GPU runtime declarations/log hash. It refuses missing/duplicate/partial/extra or mismatched inputs before creating output. It does not rerun inference or replace failed terminals.

Predictions keep original run IDs/protocols. Merge_manifest.json links all contributing run IDs and record hashes. With --score, the evaluator loads truth only after reconciliation and computes each method/repetition's metrics on the **entire original split**, retaining failures. It never averages shard F1 or treats halves as independent repetitions. CPU and GPU groups remain separate artifacts for T17's matched comparisons. Without --score, reconciliation does not load truth. Each destination must be new. Summed per-case runtime is not two-worker wall time; retain actual group timings separately.

The v2 checks exercise successful freezing and merged scoring only on isolated synthetic archives. Official verification performs metadata preparation, checks/refusal and unchanged-validation-signature checks without model calls or test projection. [V2 verification](artifacts/protocol/sharding/verification.json) and tests.log supersede the [v1 preparation checkpoint](artifacts/protocol/verification.json) for this tooling, while preserving all historical runs.
