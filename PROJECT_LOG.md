# Project log

Dated history of checks and outcomes, including negative results. Keep predictions and large traces in run artifacts; link them here.

This repository was created on 17 November 2026 from the infrastructure of an earlier implementation of the same proposal. Results, case-level findings and data-driven design decisions from that implementation were withheld. Nothing below reports diagnostic performance.

## Work log

| Dubai date | Task | Work completed and evidence | Next action |
|---|---|---|---|
| 2026-11-17 | T03, T04 | Imported the evidence contract, loader and four role evidence tools. Check: unit tests for allowlist, provenance, missingness, coverage and role isolation pass. | None. |
| 2026-11-17 | T05, T07 | Imported the model adapter, single-specialist CLI and four-specialist first round, with base prompts. Check: mock transport, schema, coverage, failure and replay unit tests pass. | Live checks after T02. |
| 2026-11-17 | T06, T11 | Imported the B1 threshold rule and B2 random forest pipeline with scoring. No fitted baselines are included. Check: unit tests pass with synthetic baseline stand-ins. | Fit and select after relay_validation is released (T25). |
| 2026-11-17 | T08 | Imported the verifier, arbiter, witness gate proxy and simulated ledger. Decision policy settings ship unset and the loader refuses them. Check: unit tests pass against a synthetic test policy. | Choose settings in T24. |
| 2026-11-17 | T09, T10 | Imported the bounded collaborative workflow and the matched, resumable batch runner with separate scoring. Check: mock workflow and batch unit tests pass. | Live acceptance and timing (T12). |
| 2026-11-17 | T13 | Imported protocol preparation, readiness and freeze tooling. Check: unit tests on a synthetic archive pass. | Use after T25. |
| 2026-11-17 | Setup | Development archive holds relay_train only, byte-identical to that partition of the complete study archive (hash in the split audit). Test suite: 132 tests pass in a committed checkout. | T02 environment record; T24 development. |
| 2026-11-17 | Setup, T02 | Created .venv (Python 3.11.9) with scripts/setup.ps1; installed packages match requirements.txt exactly and pip check passes. Environment record artifacts/local/environment.json: RTX 3090 24 GB, Ollama CLI present, Ollama server not running, so there was no inference check. Initialised git and committed the imported tree (13ce771). Test suite on this machine: 120/132 before the commit (all 12 failures were `git rev-parse HEAD` in a non-repository); 132/132 pass after the commit. Note: check_environment.py defaults to configs/local.json (num_predict 512), not configs/diagnosis.json (1024). | T02: start Ollama with OLLAMA_NUM_PARALLEL=2, pull qwen3.5:9b, then run check_environment.py --inference --config configs/diagnosis.json --output artifacts/setup/environment.json. |
