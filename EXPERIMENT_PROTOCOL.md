# T13 validation preparation and configuration freeze

16 November 2026. Damjan's laptop tooling prepares the core E1/E4 experiment; **the current candidate is not frozen**. Osama completes T10 acceptance, T12 timing/forecast and GPU validation independently. Damjan supplies the final configuration/manifest deliverable after that evidence exists. This is a dependency on actual work, with no separate approval step for Osama's later runs.

## Candidate scope

Configs/experiment_plan.json defines one complete medium_validation pass and five proposed LLM repetitions on each supplied test partition. Each split has two jobs: saved threshold/RF once, and single-agent/collaborative/verifier-off at the requested repetitions. The medium test comparison has priority. Other supplied test splits are reported separately. E2/E3/E5/E6/E7 require separate implemented definitions; the preparation does not pretend those extensions are ready or completed.

| Partition | Cases | CPU terminal records | LLM terminal records |
|---|---:|---:|---:|
| medium_validation | 1,000 | 2,000 | 3,000 (one repetition) |
| medium_test | 1,000 | 2,000 | 15,000 (five repetitions) |
| easy_test | 500 | 1,000 | 7,500 |
| hard_stress_test | 1,000 | 2,000 | 15,000 |
| case_heldout_test | 500 | 1,000 | 7,500 |

These are planned counts, not executed predictions or a GPU feasibility claim. T12 must show a feasible budget. The same configured seed is recorded for each repetition. CPU baselines retain the selected 0.75 threshold and full-feature T26 forest (200 trees, minimum leaf size 2, 37 numeric features plus 13 training-fitted missing indicators), without fitting or feature selection. Current model/decoding, policy, limits, actual prompts and scoring implementation are fingerprinted rather than silently changed.

The initial validation candidate is the existing configuration, not a declared parameter search. If validation motivates another candidate, version it and preserve all earlier runs. Test outcomes never guide selection. Current open decisions include B3's domain-threshold guidance versus the specialist v2 guidance, policy/witness behavior and benign-assessment coverage, the retained feature/RF choice, and runtime limits/repetition budget. The live T09 smoke (4/9 training-label agreement) is development evidence, not sufficient validation or a benchmark.

## Prepare locally, with no inference

Run from the repository root on a fixed checkout:

```powershell
.\.venv\Scripts\python.exe scripts/prepare_protocol.py prepare --output-dir artifacts/local/T13-preparation
```

Use a new destination if it already exists. Preparation reads sample_id from each original JSONL envelope and verifies raw partition hashes, counts and ordered-ID hashes against artifacts/data/dataset_manifest.json. It records all six lists, including training, without projecting telemetry, inspecting truth fields, calling a model, refitting RF or scoring. Reading test identity metadata is not test evaluation; no official test observations are projected by this command.

The directory contains plan.json, cases/*.json, ten protocols/*.json, preparation.json, commands.json and an editable readiness.template.json. Raw course observations are absent; generated case lists remain under ignored artifacts/local. Commands.json stores exact argument arrays and prerequisites. Validation jobs require T10/T12 evidence; test commands contain a literal PUBLISHED_FREEZE_DIR placeholder and cannot be used as frozen runs until a real freeze is published.

Osama can generate the same bundle himself from the versioned plan and matching environment. The default environment is the committed copy artifacts/setup/gpu-pc-inference.json; passing --environment artifacts/local/gpu-environment.json is equivalent only if its bytes match. Model/config/archive/source/prompt/runtime differences produce different protocols. Paths in default commands are relative to the project root, so a different Windows user directory does not change identity. Custom paths outside the checkout are machine-specific. Keep the fixed checkout/configs unchanged during a batch.

The implementation lives under scripts/, so this tooling does not change inference-source fingerprints or invalidate Osama's existing T10/T12 run solely by being added. Existing prompt/config changes still require the appropriate new candidate and evidence. Prepare and execute validation against the same actual candidate. Configuration IDs bind CPU/GPU inputs, dependency/runtime versions, prompts/source, evidence contract and scoring label mapping. Protocols additionally bind split, ordered cases, methods, origin and repetition count.

## Validation and the readiness record

After Osama passes T10/T12, execute the two medium_validation argument arrays in commands.json and separately run `python -m iov_diagnosis.batch_score --run-dir <run-directory>` for each. Preserve failed predictions and all scored denominators; complete accounting can include inference failures. No freeze is needed for validation. No validation inference has been executed by the laptop preparation.

Copy readiness.template.json to readiness.json and fill it with actual evidence, not placeholder success claims:

- operator identifies the person recording the evidence. preparation_sha256 and configuration_sha256 must remain the matching generated identities.
- T10 and T12 need status passed, artifact (a real saved JSON evidence report path, relative to the project root or absolute), sha256 of its exact bytes and a substantive conclusion for this candidate. Osama may validate and record these himself. The hash establishes the linked artifact's identity; it does not authenticate remote hardware or automatically prove the report's conclusions.
- T12 also records llm_repetitions, estimated_gpu_hours, available_gpu_hours, concurrency and pilot_cases_per_method for all three LLM methods. At least ten cases per method and a feasible forecast for the planned repetitions are required. Include all jobs sharing the GPU, with loading/retry/reproduction allowances. The tool checks the declared forecast's consistency, not the truth of self-reported timing measurements.
- validation_runs contains two entries: job_id medium_validation_cpu or medium_validation_gpu, run_dir, and score_directory relative to that run directory (for example scores/score_...). The checker verifies exact prepared protocols, every terminal/trace hash, complete case/method accounting and matching scored-artifact hashes. Mock, partial, different-candidate or stale scores are refused. Only synthetic test fixtures exercise successful freezing in automated tests.
- Each of the four decisions needs status resolved and a rationale explaining the actual selection/limitations. In particular, document the B3 guidance/fairness disposition and policy/witness/benign coverage findings rather than interpreting the few T09 training outcomes as validation.

To obtain an evidence file hash in PowerShell, use `(Get-FileHash -LiteralPath <path> -Algorithm SHA256).Hash.ToLowerInvariant()`. Paths are data in the JSON receipt, not commands executed by the tool.

```powershell
.\.venv\Scripts\python.exe scripts/prepare_protocol.py check --prepared artifacts/local/T13-preparation --readiness artifacts/local/T13-preparation/readiness.json
```

Exit 0 means readiness checks pass, 2 lists outstanding evidence/decisions, and 1 is an invalid bundle/input or drift. The initial template intentionally returns 2. No stage launches inference. If T12 requires a documented fallback within PLAN.md/course requirements, update the versioned plan and create a new preparation/receipt. Unchanged validation protocols can reference preserved matching validation runs; changed inference inputs require corresponding new validation. The minimum remains three stochastic main runs; five is the proposed target.

## Publish a freeze only when readiness passes

```powershell
.\.venv\Scripts\python.exe scripts/prepare_protocol.py freeze --prepared artifacts/local/T13-preparation --readiness artifacts/local/T13-preparation/readiness.json --output-dir artifacts/local/T13-freeze
```

This command refuses pending evidence and creates no output on that refusal. A successful invocation creates eight exact batch-compatible freeze markers and freeze_manifest.json linked to the preparation, receipt and evidence hashes. Existing destinations are never overwritten. It does not run tests or models. The marker is a versioned process record, not a cryptographic approval authority; the batch runner still checks its exact protocol hash before projecting test observations.

Publish the fixed code/config revision, preparation/case lists, completed readiness/evidence references and freeze package through the project handoff while keeping restricted observations local. The freeze JSON files refer to the exact prepared protocol hashes; transfer the accompanying preparation rather than renaming or selectively editing its contents. Osama checks matching inputs and substitutes the published marker path for each job's placeholder. He then starts T14/T15 without a new approval or waiting for independent CPU scoring. Both sides retain the frozen scorer/label mapping for later scoring. Run the preparation check again before execution/scoring; drift requires a new version and identification of affected runs.

T13 remains Waiting until actual readiness/validation/selection evidence exists and the final freeze is produced. No official freeze is created by the preparation verification. [Verification](artifacts/protocol/verification.json) and tests.log distinguish ID-only checks from synthetic fixtures and live measurements.
