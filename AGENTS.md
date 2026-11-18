# Working in this repository

This repository implements the COSC 630/788 Track 1 project from the final Assignment 2 proposal in [Assignment 2/](Assignment%202/Assignment2_Report_Full.pdf). Read [README.md](README.md) first, then [TASKS.md](TASKS.md) for the next task.

## Independence

- Develop only from this repository, the proposal, the course brief and relay_train.
- Do not consult other copies of this project, earlier results, or recommendations from people or agents who have seen them.
- Treat everything in [INHERITED_DESIGN.md](INHERITED_DESIGN.md) as unvalidated. Decide each item yourself and record why.

## Data boundaries

[SPLIT_PROTOCOL.md](SPLIT_PROTOCOL.md) governs partition use.

1. Fit models on relay_train only. Design rules and prompts on relay_train. Under Amendment 1 of SPLIT_PROTOCOL.md (19 Nov 2026), relay_validation failure analysis may inform development; log each validation-informed analysis and change.
2. Before each relay_validation pass, commit the candidate and declare the validation selection procedure in configs/experiment_plan_relay.json: what is tuned, candidate values, objective, and a false-accusation cap fixed in advance.
3. Freeze the configuration and exact case manifests before any test partition is loaded. Never select or revise from test results.
4. Keep labels, metadata and reference answers out of the inference path. Use an explicit observable-field allowlist.

## During a task

1. Select the task in TASKS.md, mark it Active, and record any added work with an acceptance check.
2. Preserve observation provenance and missingness. Cite actual source paths and measured values. Distinguish a relay's own claim from a watchdog observation.
3. Declare acceptance criteria before each comparison. Keep cases and execution settings matched between compared variants. Do not accept a change only because a score increases; report attack recall, false accusations, insufficient-evidence outcomes, citation correctness and cost.
4. Exercise the normal entry point and the relevant failure path. Keep prompts, configuration, limits and dependencies versioned.
5. For an experiment, save commands, case lists, failures and run IDs. Keep failed runs. Distinguish measured results, pilots and mocks.

## Changes during execution

Keep source, prompts, configuration, data and fitted models fixed during an active run; batch runs fingerprint them. Changed inference inputs need new protocols and repeated affected checks.

## Records

- Add a dated entry to [PROJECT_LOG.md](PROJECT_LOG.md) for each check, with outcome, artifact and next step.
- Record every implementation choice or deviation from the proposal in [refinements.md](refinements.md), with reasons, evidence and whether validation is pending.
- Update the task row when acceptance evidence exists. Update the README when a command becomes verified.
- Never fabricate evidence or mark an unpassed check complete.
