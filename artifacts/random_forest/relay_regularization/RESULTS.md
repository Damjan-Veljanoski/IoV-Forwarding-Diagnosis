# Random forest baseline search

Run: T25-20261117T102421809941Z. Selection uses the declared validation partition; no test cases scored.

All 43 numeric features (37 contract + 6 derived shortfall, B18) and training-fitted missing indicators retained. Models fit only the declared training partition. Selection maximizes three-class macro-F1 under 5% FAR, then lower FAR, smaller accuracy gap, fewer trees and earlier candidate. Gap is training minus validation accuracy.

Selected candidate: 0. Parameters: `{"bootstrap": true, "ccp_alpha": 0.0, "class_weight": null, "max_depth": null, "max_features": "sqrt", "max_samples": null, "min_samples_leaf": 1, "min_samples_split": 2, "n_estimators": 200, "n_jobs": 1, "random_state": 42}`.

Repeated validation selection is optimistic; only a frozen test evaluation can establish generalization.

| Index | Origin | Train accuracy | Val accuracy | Accuracy gap pp | Val macro-F1 | FAR | Recall | Parameters |
|---|---|---:|---:|---:|---:|---:|---:|---|
| 0 | reference | 100.0000% | 93.3434% | 6.657 | 0.923532 | 2.3529% | 91.9431% | {"bootstrap": true, "ccp_alpha": 0.0, "class_weight": null, "max_depth": null, "max_features": "sqrt", "max_samples": null, "min_samples_leaf": 1, "min_samples_split": 2, "n_estimators": 200, "n_jobs": 1, "random_state": 42} |
| 5 | control:class_weight=balanced | 100.0000% | 92.6626% | 7.337 | 0.919118 | 5.2941% | 93.8389% | {"bootstrap": true, "ccp_alpha": 0.0, "class_weight": "balanced", "max_depth": null, "max_features": "sqrt", "max_samples": null, "min_samples_leaf": 1, "min_samples_split": 2, "n_estimators": 200, "n_jobs": 1, "random_state": 42} |
| 3 | control:min_samples_leaf=5 | 97.9867% | 92.8896% | 5.097 | 0.918421 | 2.6471% | 91.9431% | {"bootstrap": true, "ccp_alpha": 0.0, "class_weight": null, "max_depth": null, "max_features": "sqrt", "max_samples": null, "min_samples_leaf": 5, "min_samples_split": 2, "n_estimators": 200, "n_jobs": 1, "random_state": 42} |
| 2 | control:max_depth=16 | 99.1439% | 92.6626% | 6.481 | 0.916701 | 3.2353% | 91.9431% | {"bootstrap": true, "ccp_alpha": 0.0, "class_weight": null, "max_depth": 16, "max_features": "sqrt", "max_samples": null, "min_samples_leaf": 1, "min_samples_split": 2, "n_estimators": 200, "n_jobs": 1, "random_state": 42} |
| 4 | control:min_samples_leaf=20 | 94.2771% | 90.9985% | 3.279 | 0.888414 | 3.0882% | 91.9431% | {"bootstrap": true, "ccp_alpha": 0.0, "class_weight": null, "max_depth": null, "max_features": "sqrt", "max_samples": null, "min_samples_leaf": 20, "min_samples_split": 2, "n_estimators": 200, "n_jobs": 1, "random_state": 42} |
| 1 | control:max_depth=8 | 92.4857% | 90.0151% | 2.471 | 0.884384 | 4.8529% | 90.5213% | {"bootstrap": true, "ccp_alpha": 0.0, "class_weight": null, "max_depth": 8, "max_features": "sqrt", "max_samples": null, "min_samples_leaf": 1, "min_samples_split": 2, "n_estimators": 200, "n_jobs": 1, "random_state": 42} |
