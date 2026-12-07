# Table 5c: E5 Arbiter Ablation (`relay_test`, All 3 Frozen Seeds)

All variants consume the exact same four isolated specialists' probability outputs on `relay_test` (1,370 windows).

| Arbiter Variant | Seed 41 F1 (FA / Rec) | Seed 42 F1 (FA / Rec) | Seed 43 F1 (FA / Rec) | 3-Seed Mean F1 +/- SD | Delta vs Learned |
|---|---|---|---|---|---|
| Learned Cal_R Logistic Arbiter (T41_MA_R1) | 0.9399 (1.88% / 94.6%) | 0.9371 (2.03% / 94.4%) | 0.9450 (2.31% / 95.3%) | 0.9407 +/- 0.0033 | Reference |
| Equal-Weight 4-Role Mean Prob (val t_mal) | 0.8640 (1.45% / 84.9%) | 0.8735 (1.30% / 85.2%) | 0.8670 (1.16% / 84.9%) | 0.8682 +/- 0.0040 | -0.0725 |
| Equal-Weight 4-Role Mean Prob (argmax) | 0.8625 (1.45% / 84.9%) | 0.8704 (1.30% / 86.1%) | 0.8622 (1.16% / 85.4%) | 0.8650 +/- 0.0038 | -0.0756 |
| Discrete 4-Role Majority Vote (ties->Insuff) | 0.7730 (2.17% / 75.7%) | 0.7617 (1.88% / 74.8%) | 0.7733 (2.03% / 75.3%) | 0.7693 +/- 0.0054 | -0.1713 |
| Unlearned Proposal-Style Asymmetric Veto | 0.6475 (0.14% / 60.4%) | 0.6588 (0.14% / 59.8%) | 0.6377 (0.14% / 59.8%) | 0.6480 +/- 0.0086 | -0.2927 |
