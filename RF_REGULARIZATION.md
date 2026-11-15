# Full-feature RF regularization follow-up

T26, 15 November 2026. Owner Damjan; Codex assisted implementation and experiments. The user requested fewer trees and other settings to reduce overfitting while improving validation quality. All 37 numeric features and training-fitted missing indicators are retained.

## Predeclared search

The versioned configs/rf_regularization.json defines 66 candidates, with no result-driven expansion: the original reference, 17 controls changing one setting at a time, and 48 combinations sampled without replacement using ParameterSampler seed 42. Equivalent bootstrap settings (max_samples=None and 1.0) can behave identically despite different parameter representations. The reference uses 200 trees, unlimited depth, leaf size 1, minimum split size 2, sqrt feature sampling, full-size bootstrap sampling, no cost-complexity pruning or class weighting, seed 42 and one CPU worker.

| Setting | One-parameter controls | Seeded combination options |
|---|---|---|
| Trees | 25, 50, 100 | 25, 50, 100, 200 |
| Maximum depth | 6, 10, 14 | 6, 10, 14, unlimited |
| Minimum leaf size | 2, 4, 8 | 1, 2, 4, 8, 16 |
| Minimum split size | 10, 20 | 2, 10, 20 |
| Features considered per split | 0.5, 1.0 | sqrt, 0.5, 1.0 |
| Bootstrap row fraction | 0.5, 0.75 | 0.5, 0.75, 1.0 |
| Cost-complexity pruning alpha | 0.0001, 0.0005 | 0, 0.0001, 0.0005 |

Every candidate fits only the unchanged 7,000 medium training cases. Median imputation and missing indicators fit only that training partition; the unchanged 1,000 medium validation cases are used for selection. Class weighting remains disabled following the prior search; seed and worker count are fixed. No other parameters are tuned.

The selection objective is validation three-class macro-F1 with FAR <= 5%; ties prefer lower FAR, a smaller training-minus-validation accuracy gap, fewer trees, then earlier index. Training accuracy and gap are diagnostics, not the primary objective. The reference remains eligible, so a worse-F1 model will not replace it merely because its training accuracy is lower. Fewer trees alone can increase ensemble variance; depth, leaves, sampling and pruning alter tree complexity. Mean fitted depth/node count is recorded to inspect the resulting complexity.

This reuses validation already consulted in T11. Any improvement is a development selection outcome with selection optimism, not independent evidence of better generalization. No final test partition is loaded. A small accuracy gap can also mean underfitting; compare absolute quality and fairness as well. T13 must freeze the chosen configuration before final scoring.

## Reproduce and verify

```powershell
.\.venv\Scripts\python.exe -u -m iov_diagnosis.rf_regularization --config configs/rf_regularization.json --output-dir artifacts/random_forest/regularization
.\.venv\Scripts\python.exe scripts/verify_rf_regularization.py
```

The search requires an empty/new output directory. It checkpoints candidate plans, results, raw per-candidate validation predictions and any candidate failures. A complete/failed manifest records the exact command, archive/config/source hashes, counts, elapsed time and environment. All result artifacts are separate from the original T11 directory. The selected fitted pipeline uses the same model loader and inference feature contract, with its own rf_config.json and model.joblib. The verifier independently rescores every candidate, checks selected-model replay and training-only imputation/accuracy, validates the prior reference outputs, and exercises an invalid-budget CLI failure before data access.

## Measured results

Run **T26-20261115T165440366915Z** completed all **66 candidates** without failed candidates or predictions, in **489.25 seconds** on the laptop CPU. The incumbent's validation labels and probabilities were reproduced exactly; no original T11 artifact was overwritten. All candidates retained the complete feature set.

| Setting | Train accuracy | Validation accuracy | Accuracy gap (percentage points) | Validation macro-F1 | False accusations | Malicious detected |
|---|---:|---:|---:|---:|---:|---:|
| Original reference | 100.000% | 91.90% | 8.100 | 0.909656 | 12/501 | 298/334 |
| Minimum leaf size 2 (macro-F1 selected) | 99.886% | 92.00% | 7.886 | 0.911633 | 12/501 | 298/334 |
| Minimum split size 20 (alternative) | 97.586% | 92.00% | 5.586 | 0.910007 | 11/501 | 300/334 |

The macro-F1-selected candidate changes **only min_samples_leaf from 1 to 2**: 200 trees, unlimited maximum depth, minimum split size 2, sqrt feature sampling, full-size bootstrap samples, no class weighting/pruning, seed 42. Its mean fitted depth decreased from 26.165 to 24.560 and mean node count from 1,167.19 to 977.15. Training accuracy is 6,992/7,000; validation is 920/1,000. The gap improved by only 0.214 percentage points. This is mild regularization and a small selected validation gain, not a resolution of overfitting.

The alternative changes **only min_samples_split from 2 to 20**, retaining leaf size 1 and the other reference settings. Training accuracy is 6,831/7,000 and validation 920/1,000. Its mean node count is 508.8 and its accuracy gap is 2.514 percentage points smaller than the reference. It has slightly lower macro-F1 than the selected candidate but fewer false accusations (11 rather than 12) and more malicious detections (300 rather than 298). Its per-candidate outputs are saved even though only the macro-F1-selected fitted model is persisted. Consider this trade-off when recording the final RF choice under T13; do not silently substitute it for the declared macro-F1 selection.

The tree-count-only controls gave macro-F1 **0.897122 (25 trees)**, **0.897878 (50)** and **0.905861 (100)**, below the 200-tree reference. No seeded combination surpassed leaf size 2. Strong depth/leaf constraints commonly reduced both training and validation quality, illustrating underfitting.

The probability measures were not uniformly better: the selected model's validation log loss is **0.296627** versus **0.288183** for the reference, and multiclass Brier sum is **0.156132** versus **0.150586** (lower is better). Mean entropy increased from 0.647939 to 0.662641 bits. The candidate was selected for the predeclared macro-F1/FAR objective, not calibration. Validation accuracy gains amount to only one additional correct case; repeated validation selection can be optimistic.

The saved model and loader-compatible configuration are under artifacts/random_forest/regularization. This is a development selection pending final freeze. Original T11 results and T25 importance results remain valid for their original reference settings; T25 was not rerun on this candidate. All 62 suite tests, all-candidate common rescoring, selected model replay/training-accuracy checks, train-only medians, original-reference matching, hash checks and invalid-budget failure checks passed.

[Full ranked candidates](artifacts/random_forest/regularization/RESULTS.md) · [Search plan](configs/rf_regularization.json) · [Summary](artifacts/random_forest/regularization/summary.json) · [Selected model configuration](artifacts/random_forest/regularization/rf_config.json) · [Verification](artifacts/random_forest/regularization/verification.json).
