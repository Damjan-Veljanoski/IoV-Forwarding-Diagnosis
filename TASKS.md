# Task board

Status values: **Ready**, **Active**, **Waiting** (a required artifact or check is outstanding), **Blocked** (record the gap and next check), **Done**. One operator owns all tasks. Tasks T01–T23 come from the project plan; T01–T13 describe infrastructure imported with this repository, and their Done status covers implementation and synthetic tests only.

| ID | Owner | Status | Depends on | Task and evidence needed for Done |
|---|---|---|---|---|
| T01 | Operator | Waiting | - | Record the actual submission deadline (date, time, timezone) from the course portal. The brief says "Monday 22nd Nov. 2026", but 22 November 2026 is a Sunday. The operator confirmed Sunday 22 November 2026 (17 Nov); the time and timezone are still unrecorded. |
| T02 | Operator | Done | - | Environment recorded with a real inference check in artifacts/setup/environment.json (Python 3.11.9, RTX 3090 24 GB, Ollama 0.40.16, qwen3.5:9b Q4_K_M, smoke call 3.2 s). The server was not started with OLLAMA_NUM_PARALLEL=2; batch timing waits for a restart. |
| T03 | Operator | Done | - | Evidence allowlist and label mapping defined in configs/evidence_contract.json and configs/label_mapping.json; see DATA_CONTRACT.md. |
| T04 | Operator | Done | T03 | Streaming loader and four role evidence tools with provenance, missingness and coverage; unit tests pass. |
| T05 | Operator | Done | T04 | Bounded Ollama adapter, one-specialist CLI, durable traces and replay guard; mock unit tests pass. Live check pending T02. |
| T06 | Operator | Done | T04 | B1 threshold rule, validation-only cutoff search and three-class scoring with failures, coverage and cost; unit tests pass. Fit pending relay_validation. |
| T07 | Operator | Done | T05 | Four scoped first-round specialist calls with strict role, cause and coverage checks; mock unit tests pass. Live check pending T02. |
| T08 | Operator | Done | T04 | Report schema, own-view verifier, arbiter, witness gate proxy and simulated ledger implemented; unit tests pass against a synthetic policy. Policy settings are unset (T24). |
| T09 | Operator | Done | T07, T08 | Bounded workflow: one correction, strict-margin debate, re-verified revisions and rollback, final arbitration; mock unit tests pass. |
| T10 | Operator | Done | T05, T06, T09, T11 | Five-method matched batch runner with resume, failure accounting, verifier-off and shared first round, and separate scoring; mock unit tests pass. Live acceptance: pilot v2 on relay_train, 90/90 terminal predictions, 0 failures (run T10-20261117T084639578317Z). |
| T11 | Operator | Done | T04 | B2 random forest pipeline and declared-configuration search; unit tests pass. Fit and selection pending relay_validation. |
| T12 | Operator | Done | T10, T24 | Measure timing on at least ten fixed relay_train cases per LLM method and forecast validation and test compute. Evidence: pilot v2 (30 windows per LLM method), artifacts/dev/pilot_v2/forecast.json: 38.4 GPU hours for full partitions with a 25% allowance. |
| T13 | Operator | Waiting | T12, T25, T26, T27, T28 | Complete readiness, prepare protocols and case manifests, and freeze the configuration. |
| T14 | Operator | Waiting | T13 | Run E1/E4 on relay_test under the frozen protocol. |
| T15 | Operator | Waiting | T13 | Run the three challenge sets under the frozen protocol and report each separately. |
| T16 | Operator | Waiting | T13 | Define, freeze and run any extensions (E2, E3, E5, E6 with debate-off, E7). |
| T17 | Operator | Waiting | T14, T15 | Produce metric tables with denominators, variation, timing, wrongful ledger loss and scenario breakdowns; select three illustrative cases. |
| T18 | Operator | Waiting | T17 | Reproducibility package: exact commands, versions, hardware records and limitations; reproduce one table from a fresh checkout. |
| T19 | Operator | Waiting | T14 | Demo and replay of the full pipeline, including uncertain and failure behaviour. |
| T20 | Operator | Waiting | T17 | Final paper against the proposal, linking tables to run IDs and explaining changes and limitations. |
| T21 | Operator | Waiting | T18, T20 | Assemble and check the release against the course rubric. |
| T22 | Operator | Waiting | T21 | Submit through the course portal and record the receipt. |
| T23 | Operator | Done | - | Final Assignment 2 report and deck are in Assignment 2/; the implementation follows its single-cause reports, shared loss context, decision rule and debate contract. |
| T24 | Operator | Done | T08, T09 | Develop the candidate on relay_train from the proposal: choose policy settings, prompts and any rule changes, decide each item in INHERITED_DESIGN.md, and record decisions and evidence in refinements.md. |
| T25 | Operator | Done | T24 | Declare the validation selection procedure, commit the candidate, then obtain relay_validation; fit B1/B2 and run validation under the declared procedure. Evidence: run T10-20261117T102505625054Z (3,966/3,966, 0 failures); declared selection in artifacts/validation/policy_selection (cap met; recorded, not adopted under Amendment 1); B1/B2 in artifacts/baseline/relay_validation and artifacts/random_forest/relay_regularization. |
| T26 | Operator | Done | T25 | Protocol Amendment 1: allow validation failure analysis to inform development. Done when SPLIT_PROTOCOL.md, configs/experiment_plan_relay.json (protocol_amendments, validation_passes), AGENTS.md, CLAUDE.md and refinements.md B19 agree, and the full test suite passes. Evidence: commit with this row; 145 tests pass. |
| T27 | Operator | Done | T26 | CPU evidence and rule audit of selective forwarding and honest link degradation. Done when the declaration (artifacts/dev/evidence_audit/declaration.json) is committed before the run and the report gives: a deterministic layer on all of relay_train (evidence availability, rule outcomes, support ceilings); a trace layer on the validation traces and relay_train pilot traces (first failing step, with the model's reading as a residual category); and two-class B2 importance on the relay_train halves. No threshold or prompt is changed. Evidence: artifacts/dev/evidence_audit/report.json (replay mismatches 0 on both runs; every focus case placed in one category, 0 unexplained); PROJECT_LOG 19 Nov. |
| T28 | Operator | Waiting | T26 | API model adapter and a model-only matched pilot on relay_train, comparing collaborative and B3 on the same cases. Waiting for the team's choice of provider, model and spending cap. Done when the declaration lists the model version, reasoning setting, per-call output and call limits, retry policy, case list, acceptance criteria and budget; the adapter passes recovery and failure-accounting tests; and the pilot reports per-class results with every billable attempt counted. |
