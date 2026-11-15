# Random forest baseline (B2)



T11, 15 November 2026. Damjan owns this task; Codex assisted implementation and checks. B2 is the supervised comparator in E1. Results are development selections; T13 must freeze the configuration before final evaluation.



## Features and missingness



The fixed feature specification uses all 18 paths in configs/evidence_contract.json, including window duration. Scalars retain their measured values. Numeric series use mean, minimum and maximum; heading uses circular mean and observed total wrapped heading change. Neighbor fields use mean/minimum/maximum across uniquely identified monitors. Duplicate and unidentified monitor reports are excluded from those aggregates. Identifiers, absolute timestamps, hidden truth, reference responses, ledger history and willingness are excluded. The ordered source paths, units and provenance are saved in rf_config.json. No features are selected using test data. These numeric summaries share the permitted evidence boundary, but do not expose full temporal sequences; record this representation limit when comparing with agents.



Unavailable/invalid fields become NaN, distinct from measured zero. A training-fitted median imputer adds missing indicators for columns with training missingness. Entirely empty training columns retain their position and fill with zero plus an indicator. New missingness at inference is still imputed but adds no new indicator. Source observations continue to preserve their distinct missingness statuses; the RF encoding combines missing, null, empty and invalid states. Invalid case envelopes produce execution failures. No imputer or forest is refitted on validation or inference.



## Predeclared development search



Train on the unchanged 7,000 medium training cases. Evaluate eight candidates on the unchanged 1,000 medium validation cases: max_depth in [None, 12], min_samples_leaf in [1, 5], class_weight in [None, balanced], in that iteration order. All candidates use 200 trees, max_features=sqrt, random_state=42 and n_jobs=1. Select maximum three-class macro-F1 subject to FAR <= 0.05, then lower FAR, then earlier candidate index. Reject selection if none is feasible. The provisional FAR cap matches T06; no probability cutoff is tuned.



The classifier learns benign, malicious and insufficient_evidence using the supplied mapping. This explicitly refines section 8.3's statement that baselines cannot abstain: B2 can predict the uncertain class, without an extra confidence rejection rule. Argmax probability decides; sorted scikit-learn class order breaks exact ties. Probabilities are uncalibrated. Scoring retains all three classes and failures under the T06 accounting rules.



## Commands



```powershell

.\.venv\Scripts\python.exe -m iov_diagnosis.rf_baseline tune --max-far 0.05 --output-dir artifacts/random_forest/validation

.\.venv\Scripts\python.exe -m iov_diagnosis.rf_baseline run --split medium_validation --model-dir artifacts/random_forest/validation --output-dir artifacts/local/rf-validation-replay

.\.venv\Scripts\python.exe -m unittest discover -s tests -v

```



The run command is B2's entry point for the future E1 runner (T10/T14). Model inference is in iov_diagnosis/random_forest.py and imports neither scoring nor truth. Training/selection and scoring are in rf_baseline.py. Training labels are joined by case ID on the supervised side. Raw predictions are written before run scoring loads truth. Tune only loads train and validation. The run command supports the original splits, but final test commands have not been executed.



The fitted pipeline is model.joblib; load only trusted project-generated joblib files. Loading checks feature specification, evidence-contract hash, scikit-learn version and model hash. Run manifests record commands, environment, source/config/archive hashes, case counts and timing. The selected forest is retained as trained on medium train; it is not refitted on combined train and validation. Each destination represents one run; use a fresh output directory to preserve prior runs. Common resume/checkpointing remains T10. The seeded fitted configuration needs one run; stochastic agent repeats remain a separate protocol.



## Measured validation result



Run **T11-medium_validation-20261115T152752671487Z** selected candidate 0: 200 trees, unlimited depth, minimum leaf size 1, no class weighting, square-root feature sampling, seed 42. There are 37 numeric features before missing indicators. The eight-candidate loading/training/selection/persistence stage took 61.72 seconds; the subsequent saved validation run took 45.04 seconds including loading, output writing and scoring. Per-case measured inference averaged 0.04172 seconds on the laptop CPU; no LLM calls or tokens were used. These timings are measured for this implementation and hardware, not a GPU forecast.



| Validation measure | Result |

|---|---:|

| Cases / failures | 1,000 / 0 |

| Accuracy | 919/1,000 = 91.90% |

| Three-class macro-F1 | 0.909656 |

| False accusations | 12/501 = 2.40% |

| Malicious recall | 298/334 = 89.22% |

| Missed detection | 36/334 = 10.78% |

| Decided coverage | 858/1,000 = 85.80% |

| Predicted insufficient evidence | 142/1,000 = 14.20% |



| Truth | Benign | Malicious | Insufficient evidence |

|---|---:|---:|---:|

| Benign | 485 | 12 | 4 |

| Malicious | 34 | 298 | 2 |

| Insufficient evidence | 15 | 14 | 136 |



The RF and B1 have the same validation FAR, while RF macro-F1 exceeds B1's 0.480979. This is a development comparison after model selection, not held-out evidence of generalization or a matched-coverage comparison. Agent comparisons and final test measurements remain pending.



[Configuration and case lists](artifacts/random_forest/validation/rf_config.json), [candidate search](artifacts/random_forest/validation/candidate_search.json), [metrics](artifacts/random_forest/validation/metrics.json), [run manifest](artifacts/random_forest/validation/run_manifest.json), and [verification](artifacts/random_forest/verification.json) preserve the contributing run. Re-run `python scripts/verify_random_forest.py` after the tune command for the suite, saved-model replay, independent metric check, training-only median check, and failure/integrity paths.


## Follow-up feature study

Completed T25 assesses MI, held-out permutation and evidence removal/retraining using three internal folds within medium_train. [Findings](FEATURE_IMPORTANCE.md) and [verification](artifacts/feature_importance/verification.json) link all results to their run. The original T11 model and validation metrics remain unchanged. The shortlist/retain decision is recorded as a requirement for T13.

## Subsequent full-feature regularization search

Completed T26 compared 66 settings without pruning features. Its development selection changes only minimum leaf size to 2, with macro-F1 0.911633 and accuracy 92.0% on validation. Original T11 results above remain historical reference measurements; [T26 findings](RF_REGULARIZATION.md) document the selected candidate and smaller-gap alternative. No final-test scores were inspected; final model/config freeze remains T13.
