# Working in IoV-Forwarding-Diagnosis

This repository implements the COSC 630/788 Track 1 project. Read [README.md](README.md) for context, [PLAN.md](PLAN.md) for the design and [TASKS.md](TASKS.md) for the next compatible task. The course brief and the user's fixed-split decision govern the implementation.

## During a task

Use the Assignment 2 report revised 29 October 2026 in Assignment 2/ as the design source. The final deck has 15 slides. Read [the revision comparison](ASSIGNMENT2_CHANGES.md) before implementing specialist reports, verification, arbitration or debate. Each specialist scores one assigned cause. Cause support is confidence x verification x coverage x own score. Accusation requires every benign cause to have been assessed with adequate coverage. Debate compares malicious support with leading benign support using a strict 0.15 margin and preserves own-view citation checks.

1. Select the relevant task ID, identify its owner and dependencies, and mark it Active when work starts. Record any added work with an acceptance check.
2. Keep all six supplied partitions intact. Develop on medium train, tune on medium validation, then freeze before measuring final test performance. Use an explicit observable-field allowlist. Keep the scorer and hidden reference data outside the inference path.
3. Preserve observation provenance and missingness. Cite actual source paths and measured values. Distinguish a relay claim from a watchdog observation. Use window counts only for claims the counts support.
4. Exercise the normal entry point and the relevant failure path. Keep prompts, configuration, limits and dependencies versioned. Save concise decisions and tool actions. Keep credentials and restricted course data out of shared release artifacts.
5. For an experiment, use the run fields in [PROJECT_LOG.md](PROJECT_LOG.md). Save failures, case lists and commands. Link generated tables to the contributing runs; distinguish measured results, pilots, mocks and plans.

## Handoff

Maintain [refinements.md](refinements.md) for every implementation choice or deviation from the final Assignment 2 proposal. Include reasons, evidence and whether validation is pending.

Update the task row and add a dated log entry with the check, outcome, artifact and next step. Close a task when the acceptance evidence is available. If blocked, record the owner, reason and next check. Record material scope or protocol changes and identify affected results. Update the README when an installation step or CLI command becomes verified. Keep common instructions here so every contributor follows the same protocol.

## Current execution ownership

Updated 15 November 2026: Damjan owns laptop code, mocks, CPU baselines, analysis and integration; the GPU team (friends, individual names pending) owns all real-model/GPU execution. Use TASKS.md and GPU_HANDOFF.md for mixed-task acceptance. Laptop implementation can proceed with mocks before GPU setup; keep live-run acceptance open and label mocks explicitly. Return raw runs with versioned revision/config/case lists and real environment/model/cost records. Do not evaluate test splits before the shared T13 freeze. Record actual operator contributions, not just assigned ownership.
