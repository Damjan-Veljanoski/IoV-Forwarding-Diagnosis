# IoV forwarding diagnosis

COSC 630/788 Track 1 project: evidence-based diagnosis of packet-forwarding failures by IoV relay vehicles, following the final Assignment 2 proposal (revised 29 October 2026) in [Assignment 2/](Assignment%202/Assignment2_Report_Full.pdf). The course brief is `Final_Project_Specifications.pdf` (kept local, not versioned).

Four LLM specialists (link, congestion, mobility, witness) each score one cause from their own evidence view. A deterministic verifier checks every citation, an arbiter applies the proposal's asymmetric decision rule, and one bounded correction and one debate round are allowed. Baselines: B1 threshold watchdog, B2 random forest and B3 single LLM agent.

## Starting point

This repository contains working, tested infrastructure and **no development results**. The diagnostic design decisions are yours to make from the proposal and relay_train:

- [configs/decision_policy.json](configs/decision_policy.json) ships with every threshold unset; the code refuses to run until they are set.
- [INHERITED_DESIGN.md](INHERITED_DESIGN.md) lists the design choices embedded in the infrastructure. They are unvalidated: keep, change or replace each one, and record the decision.
- The prompts in [prompts/](prompts) are minimal base texts.
- No fitted baselines are included. B1 and B2 are fitted on relay_train and selected on relay_validation once that partition is released.
- The validation selection procedure in [configs/experiment_plan_relay.json](configs/experiment_plan_relay.json) must be declared before any validation inference.

Work only from this repository, the proposal, the course brief and relay_train. Do not consult other copies of this project or their results.

## Setup

```powershell
.\scripts\setup.ps1
.\.venv\Scripts\python.exe scripts/check_environment.py --output artifacts/setup/environment.json
.\.venv\Scripts\python.exe scripts/check_environment.py --inference --output artifacts/setup/environment.json
```

Live runs use a local Ollama server with the model in [configs/diagnosis.json](configs/diagnosis.json). Start the server fresh with `OLLAMA_NUM_PARALLEL` equal to the batch concurrency in [configs/batch.json](configs/batch.json).

## Data

[SPLIT_PROTOCOL.md](SPLIT_PROTOCOL.md) defines the partitions and access rules. The local development archive `artifacts/local/relay-data-v1/relay-split-v1.zip` holds relay_train only. [DATA_CONTRACT.md](DATA_CONTRACT.md) documents the evidence allowlist and the runtime evidence API.

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The suite uses synthetic stand-ins for the decision policy and baselines (tests/fixtures). Their values are arbitrary. CLI tests need a git checkout with at least one commit.

## Commands

All commands default to the development archive and relay_train. Use a fresh output folder per run.

```powershell
# Evidence views for one case, no model call
.\.venv\Scripts\python.exe -m iov_diagnosis --split relay_train --case-id <CASE_ID> --output artifacts/local/<CASE_ID>-evidence.json
# One specialist (mock or live)
.\.venv\Scripts\python.exe -m iov_diagnosis.diagnose --case-id <CASE_ID> --role congestion --mock-response tests/fixtures/ollama_abstain.json --output-dir artifacts/local/diagnose-mock
.\.venv\Scripts\python.exe -m iov_diagnosis.diagnose --case-id <CASE_ID> --role congestion --environment artifacts/setup/environment.json --output-dir artifacts/local/diagnose-live
# Four specialists, first round
.\.venv\Scripts\python.exe -m iov_diagnosis.specialists --case-id <CASE_ID> --environment artifacts/setup/environment.json --output-dir artifacts/local/specialists-live
# Full collaborative workflow (mock with --mock-reports or --mock-script)
.\.venv\Scripts\python.exe -m iov_diagnosis.collaborate --case-id <CASE_ID> --environment artifacts/setup/environment.json --output-dir artifacts/local/collaborate-live
# Review externally supplied reports deterministically
.\.venv\Scripts\python.exe -m iov_diagnosis.review --case-id <CASE_ID> --reports <reports.json> --output artifacts/local/review.json
# Matched batch over a JSON list of case IDs, then separate scoring
.\.venv\Scripts\python.exe -m iov_diagnosis.batch --cases <cases.json> --methods single_agent collaborative verifier_off --repeats 2 --environment artifacts/setup/environment.json --output-dir artifacts/local/batch-run
.\.venv\Scripts\python.exe -m iov_diagnosis.batch_score --run-dir artifacts/local/batch-run
# Baselines (need relay_validation)
.\.venv\Scripts\python.exe -m iov_diagnosis.baseline tune --max-far 0.05 --output-dir artifacts/baseline/relay_validation
.\.venv\Scripts\python.exe -m iov_diagnosis.rf_regularization --output-dir artifacts/random_forest/relay_regularization
# Protocol preparation and freeze (need the complete archive)
.\.venv\Scripts\python.exe scripts/prepare_protocol.py prepare --output-dir artifacts/local/preparation
```

Batch runs are resumable (`--resume`, `--max-new`), fingerprint every source, prompt and config file, and refuse test partitions without a matching frozen protocol.

## Final `T41` System & Verified Reproduction Commands (`osama`)

The final frozen collaborative system (`T41_MA_R1`: four strictly role-isolated `Qwen/Qwen3.5-9B` `bf16` LoRA specialists + `Cal_R` logistic arbiter) and all baselines (`B1`, plain/summary/20-seed `B2_RF_strong`, and symmetrically calibrated `T41_B3_recalibrated`) were locked at freeze commit `c6fc435` ([artifacts/freeze/t13_freeze_manifest.json](artifacts/freeze/t13_freeze_manifest.json)) and evaluated once on all four sealed test partitions (`Slurm Job 1036`, commit `1efe2c6`, [artifacts/test_frozen/](artifacts/test_frozen/)).

```powershell
# Verified: full unit test suite (archive-free, CPU-only)
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# Verified: reproduce all 12 final publication tables byte-for-byte from a fresh checkout (archive-free)
.\.venv\Scripts\python.exe scripts/t17_generate_results.py --tables-only --output-dir artifacts/local/repro_t17

# Verified: regenerate tables + Figures 1-4 (plus Figure 5 & worked traces when course archive and seed-41 models are present)
.\.venv\Scripts\python.exe scripts/t17_generate_results.py --output-dir artifacts/local/repro_t17
```

See [REPRODUCIBILITY.md](REPRODUCIBILITY.md) for the complete hardware/software records (`2x NVIDIA H100 NVL` cluster + local workstation), Slurm job ledger, end-to-end GPU training/validation/test commands, fresh-checkout verification receipt ([artifacts/reproducibility/fresh_checkout_verification.json](artifacts/reproducibility/fresh_checkout_verification.json)), limitations, and course-data distribution terms (course data archives are kept local under `artifacts/local/` and excluded from shared releases).

## Documentation

- [presentation/](presentation/README.md): final slides (`IoV_Forwarding_Diagnosis_Final.pptx`, 16 slides) and their generator (`cd presentation && npm install && node build_deck.js`, verified 2 Dec), with the source of every number.
- [REPRODUCIBILITY.md](REPRODUCIBILITY.md): verified commands, hardware/software versions, Slurm run ledger, fresh-checkout verification and limitations.
- [PLAN.md](PLAN.md): research question, components, experiments, metrics and rubric.
- [ASSIGNMENT2_CHANGES.md](ASSIGNMENT2_CHANGES.md): how the final proposal's design is implemented.
- [DATA_CONTRACT.md](DATA_CONTRACT.md) and [SPLIT_PROTOCOL.md](SPLIT_PROTOCOL.md): evidence boundary and partitions.
- [MODEL_ADAPTER.md](MODEL_ADAPTER.md), [SPECIALISTS.md](SPECIALISTS.md), [DECISION_RULES.md](DECISION_RULES.md), [ORCHESTRATION.md](ORCHESTRATION.md): the diagnosis pipeline.
- [BASELINE_EVALUATION.md](BASELINE_EVALUATION.md), [RANDOM_FOREST.md](RANDOM_FOREST.md): B1, B2 and scoring.
- [BATCH_RUNNER.md](BATCH_RUNNER.md), [EXPERIMENT_PROTOCOL.md](EXPERIMENT_PROTOCOL.md), [GPU_HANDOFF.md](GPU_HANDOFF.md): runs, protocols, freeze and GPU execution.

## Records

- [TASKS.md](TASKS.md): task board.
- [PROJECT_LOG.md](PROJECT_LOG.md): dated work log with checks and evidence.
- [refinements.md](refinements.md): every implementation choice or deviation from the proposal, with reasons and evidence.
- [AGENTS.md](AGENTS.md): contributor protocol.
