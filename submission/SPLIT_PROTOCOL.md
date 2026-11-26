# Study Partitions and Anti-Leakage Protocol

The evaluation uses six fixed partitions of the course IoV monitoring dataset, locked by SHA-256 and ordered case-ID digests in [results/split_audit/materialization_audit.json](results/split_audit/materialization_audit.json) and [results/freeze/freeze_manifest.json](results/freeze/freeze_manifest.json).

| Partition | Windows | Disjoint Relays | Role |
|---|---:|---:|---|
| `relay_train` (`142 Train_R` + `35 Cal_R`) | 6,308 (`5,055` + `1,253`) | 177 (`142` + `35`) | Specialist/baseline fitting (`Train_R`) and arbiter/recalibrator calibration (`Cal_R`) |
| `relay_validation` | 1,322 | 35 | Scalar accusation threshold (`t_mal`, `FAR <= 5%`) selection and development failure analysis (Protocol Amendment 1) |
| `relay_test` | 1,370 | 38 | Sealed primary unseen-relay test evaluation (single pass, 3 training seeds) |
| `easy_test` | 500 | 219 | Sealed clean challenge evaluation (single pass, primary seed 41) |
| `hard_stress_test` | 1,000 | 245 | Sealed hard-stress OOD challenge evaluation (single pass, primary seed 41) |
| `case_heldout_test` | 500 | 211 | Sealed case-heldout OOD challenge evaluation (single pass, primary seed 41) |

## Governance Rules

1. **Relay-level disjointness:** `relay_train`, `relay_validation`, and `relay_test` are grouped strictly by relay vehicle ID so every window of a relay falls in exactly one split. Within `relay_train`, the `142 Train_R` / `35 Cal_R` calibration split (`results/calibration/split_manifest.json`) is likewise relay-disjoint. The three challenge partitions are the unmodified course-supplied challenge splits.
2. **Strict inference-vs-scoring separation:** Labels, metadata, and reference answers stay strictly on the scoring side; inference scripts execute label-free `--phase infer` before separate `--phase score`.
3. **Validation usage disclosure (Protocol Amendment 1):** Early zero-shot validation failure analysis on `relay_validation` informed the move to native `bf16` LoRA specialists with `Cal_R` logistic arbitration. Accordingly, all `relay_validation` numbers are reported explicitly as optimistic development references; no held-out claims rely on `relay_validation`.
4. **Pre-test cryptographic freeze:** All adapter weights, fitted arbiters, Random Forest ensembles, code, configs, decision rules, and scalar `t_mal` thresholds (`FAR <= 5%`) were cryptographically hashed in `results/freeze/freeze_manifest.json` before any test partition was opened. Every test evaluation script refuses to open a test split unless a valid freeze record and `--threshold-mode fixed_from_json` are provided.
5. **Single-shot sealed test evaluation:** All four test partitions were evaluated once under the locked freeze manifest with zero post-test tuning, candidate switching, or seed selection (`seed 41` was fixed in advance as primary).
