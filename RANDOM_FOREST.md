# Random forest baseline (B2)

Implements the B2 random forest (Assignment 2 section 8.2) in `iov_diagnosis.random_forest` and `iov_diagnosis.rf_regularization`. B2 fits on relay_train and selects its configuration on relay_validation. No fitted model is included.

## Features and missingness

The feature specification uses the 18 paths in [configs/evidence_contract.json](configs/evidence_contract.json), including window duration. Scalars keep their measured values. Numeric series use mean, minimum and maximum; heading uses circular mean and observed total wrapped change. Neighbor fields use mean, minimum and maximum across uniquely identified monitors; duplicate and unidentified reports are excluded. Identifiers, absolute timestamps, hidden truth, reference responses, ledger history and willingness are excluded. The ordered source paths, units and provenance are saved in `rf_config.json`. These summaries do not expose full temporal sequences; note this when comparing with the agents.

Unavailable or invalid fields become NaN, distinct from measured zero. A training-fitted median imputer adds missing indicators for columns with training missingness; entirely empty training columns keep their position and fill with zero plus an indicator. Nothing is refitted on validation or at inference. Invalid case envelopes produce execution failures.

## Search and selection

`rf_regularization` evaluates the reference parameters in [configs/rf_regularization.json](configs/rf_regularization.json) plus any one-parameter `controls` and `random_candidates` sampled from `random_space` with the configured seed. The shipped configuration contains the reference forest only. Selection maximizes validation macro-F1 under the configured false-accusation cap, then prefers lower false accusations, a smaller train–validation accuracy gap, fewer trees and the earlier candidate. Declare any search space before running it.

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.rf_regularization --output-dir artifacts/random_forest/relay_regularization
```

The output directory holds the selected `model.joblib`, `rf_config.json`, per-candidate predictions and metrics, and a run manifest. The batch runner refuses models whose contract hash, feature list or scikit-learn version differ.

## Tests

`tests/test_random_forest.py` and `tests/test_rf_regularization.py` cover feature extraction and missingness, model integrity checks, reproducible candidate generation, the false-accusation cap and tie-breaks.
