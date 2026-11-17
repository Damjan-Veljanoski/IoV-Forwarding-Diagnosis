# Study partitions

The study uses six partitions of the course monitoring dataset. Their membership is fixed and identified by the hashes in [artifacts/split_study/relay_split_v1/materialization_audit.json](artifacts/split_study/relay_split_v1/materialization_audit.json).

| Partition | Windows | Purpose |
|---|---:|---|
| relay_train | 6,308 | Development, prompt design, rule design and model fitting |
| relay_validation | 1,322 | Declared configuration selection only |
| relay_test | 1,370 | Final evaluation, once, after freeze |
| easy_test | 500 | Final challenge evaluation, after freeze |
| hard_stress_test | 1,000 | Final challenge evaluation, after freeze |
| case_heldout_test | 500 | Final challenge evaluation, after freeze |

relay_train, relay_validation and relay_test are grouped by relay: every window of a relay falls in one of the three. The three challenge sets are the course-supplied partitions, unchanged.

## Access

- The development archive in this repository, `artifacts/local/relay-data-v1/relay-split-v1.zip`, holds relay_train only.
- The operator supplies the complete archive (all six partitions, matching the audit hash) only after the candidate is committed and the validation selection procedure is declared in `configs/experiment_plan_relay.json`.
- Test partitions are opened only through the batch runner with a matching frozen protocol. The runner refuses them otherwise.

## Rules

- Develop and fit on relay_train. Labels are available there for development analysis.
- Select on relay_validation using only the procedure declared before validation inference.
- Freeze the configuration and case manifests before any test partition is loaded. Do not change the candidate after seeing test results; report any post-freeze change as a new, disclosed run.
- Ground truth, metadata and reference answers stay on the scoring side; the inference path never reads them.
