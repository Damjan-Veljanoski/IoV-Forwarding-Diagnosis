# Study partitions

The study uses six partitions of the course monitoring dataset. Their membership is fixed and identified by the hashes in [artifacts/split_study/relay_split_v1/materialization_audit.json](artifacts/split_study/relay_split_v1/materialization_audit.json).

| Partition | Windows | Purpose |
|---|---:|---|
| relay_train | 6,308 | Development, prompt design, rule design and model fitting |
| relay_validation | 1,322 | Declared configuration selection only; from 19 Nov 2026 also failure analysis that may inform development (Amendment 1) |
| relay_test | 1,370 | Final evaluation, once, after freeze |
| easy_test | 500 | Final challenge evaluation, after freeze |
| hard_stress_test | 1,000 | Final challenge evaluation, after freeze |
| case_heldout_test | 500 | Final challenge evaluation, after freeze |

relay_train, relay_validation and relay_test are grouped by relay: every window of a relay falls in one of the three. The three challenge sets are the course-supplied partitions, unchanged.

## Access

- The development archive in this repository, `artifacts/local/relay-data-v1/relay-split-v1.zip`, holds relay_train only.
- The operator supplies the complete archive (all six partitions, matching the audit hash) only after the candidate is committed and the validation selection procedure is declared in `configs/experiment_plan_relay.json`. It was supplied on 17 Nov 2026 and now replaces the train-only archive at the same path, so test partitions are physically readable (Amendment 1).
- Test partitions are opened only through the batch runner with a matching frozen protocol. The runner refuses them otherwise.

## Rules

- Develop and fit on relay_train. Labels are available there for development analysis.
- Select on relay_validation using only the procedure declared before validation inference.
- Freeze the configuration and case manifests before any test partition is loaded. Do not change the candidate after seeing test results; report any post-freeze change as a new, disclosed run.
- Ground truth, metadata and reference answers stay on the scoring side; the inference path never reads them.

## Amendment 1 (19 November 2026)

The rules above are kept as written. This amendment changes how relay_validation may be used, and nothing else.

**Context.**
- The first validation pass is complete: run T10-20261117T102505625054Z on 17 Nov 2026, all 3,966 LLM predictions, with the selection declared in advance (artifacts/validation/policy_selection).
- The submission deadline was extended to about 6 Dec 2026, and the operator reopened development to improve the system.
- The course specification requires separate development and test partitions when tuning, and tuning on development data only. It does not require a partition that development never sees.
- The proposal (section 8.1) used validation only to tune decision thresholds. This amendment departs from that, and the report will say so.

**Changes.**
1. relay_validation may inform development. Labelled failure analysis on it is allowed: per-label outcomes, traces and counterfactual replays of saved reports.
   - Each such analysis gets a PROJECT_LOG entry marked validation-informed.
   - Each change it motivates gets a refinements.md entry marked validation-informed.
2. Fitting and screening stay on relay_train.
   - B2 is fitted on relay_train.
   - Prompt, evidence-view, rule and model changes are screened there first, by declared matched comparisons, before any further validation pass.
3. Final selection is made on a new validation pass of the final candidate. Its procedure is declared in `configs/experiment_plan_relay.json` before that pass.
   - The objective stays three-class macro-F1.
   - The false-accusation cap stays fixed at 0.05.
   - The 17 Nov selection is kept as a record and is not adopted.
   - Every validation pass is listed in the plan and reported.
4. Validation results from here on are development estimates and optimistic. They are never reported as held-out performance. Held-out claims come only from the test partitions.
5. Test partitions are unchanged: they are loaded once, through the batch runner, after the freeze. Analysis scripts must refuse every test partition.
6. Disclosure: before this amendment was written, these validation analyses had already been made:
   - the per-label breakdown (PROJECT_LOG, 17 Nov);
   - the missed-attack breakdown and the gate-forced-open counterfactual (PROJECT_LOG, 19 Nov).

**Unchanged.**
- Labels, metadata and reference answers stay out of the inference path.
- The false-accusation cap does not change.
- No selection or revision is made from test results.
- Configuration and case manifests are frozen before any test partition is loaded.
