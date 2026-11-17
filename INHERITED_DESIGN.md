# Inherited design inventory

This repository's infrastructure was imported from an earlier implementation of the same Assignment 2 proposal. The items below are design choices embedded in that infrastructure. None has been validated in this repository. Each may be kept, changed or replaced; record the decision and its relay_train evidence in [refinements.md](refinements.md).

Numeric decision settings are **unset**: [configs/decision_policy.json](configs/decision_policy.json) ships with null values and `load_policy` refuses to run until they are chosen. Only the proposal's debate margin (0.15, section 5.8) and a numeric citation tolerance are set.

| # | Item | Where | Note |
|---|---|---|---|
| 1 | Evidence allowlist and role assignment of each field | configs/evidence_contract.json, iov_diagnosis/evidence.py | Proposal 5.1 maps fields after dataset release. |
| 2 | Series summaries (count, mean, min, max; circular heading change) | iov_diagnosis/evidence.py | Determines which statistics can be cited. |
| 3 | Shared loss summary from local window counts | iov_diagnosis/evidence.py | Proposal 5.1; timing and packet identity are unavailable in the data. |
| 4 | Role scope sentences | iov_diagnosis/diagnose.py (SCOPES) | Inserted into each specialist prompt. |
| 5 | Direction rule table: which references carry a rule for each role, and the direction of each | iov_diagnosis/decision.py (DIRECTION_RULES, supports_cause) | Proposal 5.4 requires a rule table; thresholds are unset. |
| 6 | Request schema limiting citation fields to references with a direction rule | iov_diagnosis/decision.py (eligible_citations), iov_diagnosis/diagnose.py | The model still chooses value and stance. |
| 7 | Rendering the rule table into the specialist prompt and the single-agent prompt | decision.citation_rules / domain_rules; prompts/specialist.txt ($RULES), prompts/single_agent.txt ($THRESHOLDS) | |
| 8 | Correction context with per-citation repair reasons | decision.repair_guidance, prompts/correction.txt | Proposal 5.4 passes failure reasons on re-query. |
| 9 | Witness gate proxy: per-monitor window shortfall, RSSI as visibility, report age within the window, contradiction by a reliable low-shortfall report, shortfall spread bound, duplicate-monitor handling | iov_diagnosis/decision.py (witness_gate) | Proposal 5.6 conditions approximated from window counts. Whether the local watchdog counts as one of the monitors is the required setting `allow_local_monitor`; the proposal requires "at least two independent monitors". |
| 10 | Verifier details: verification fraction, "assessed" requires a verified citation whose stance matches the score side, re-query condition | iov_diagnosis/decision.py (verify_report) | |
| 11 | Arbiter decision rule | iov_diagnosis/decision.py (arbitrate) | Implements proposal 5.5 as written; its thresholds are unset. |
| 12 | Prompt base texts | prompts/*.txt | One file per slot. |
| 13 | Workflow limits: calls, turns, corrections, debate rounds, time and token budgets | configs/orchestration.json | |
| 14 | Model and decoding settings | configs/diagnosis.json | Proposal section 7: local model, temperature 0, thinking disabled. |
| 15 | Single-agent comparator: union of the four views, one call, own verdict | iov_diagnosis/single.py | B3 in the proposal. |
| 16 | Verifier-off definition and shared first round for E4 | configs/batch.json, iov_diagnosis/batch.py | |
| 17 | Batch concurrency | configs/batch.json | Must match OLLAMA_NUM_PARALLEL on a freshly started server. |
| 18 | B1 rule: local shortfall strictly above a cutoff; undefined ratio gives insufficient evidence | iov_diagnosis/threshold.py | Proposal 8.2; cutoff selected on relay_validation. |
| 19 | B2 feature set, imputation and reference forest parameters | iov_diagnosis/random_forest.py, configs/rf_regularization.json | No search grid is supplied. |
| 20 | Simulated ledger penalty | configs/decision_policy.json (unset) | Proposal 5.9 leaves update sizes open. |
| 21 | Experiment plan structure and repetition counts | configs/experiment_plan_relay.json | The validation selection procedure is left to be declared. |

The test suite runs against synthetic stand-ins: [tests/fixtures/decision_policy_test.json](tests/fixtures/decision_policy_test.json) and [tests/fixtures/baselines](tests/fixtures/baselines). Their values are arbitrary and carry no recommendation.
