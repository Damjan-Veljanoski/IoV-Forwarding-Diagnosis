# Table 5a: E3 Individual Specialist Removal Ablation (Seed 41 Across All 4 Sealed Test Splits)

Each row removes one specialist from the calibrated arbiter (using a 3-specialist arbiter fitted identically on `Cal_R` with locked validation thresholds).

| Split | Full MA_R1 F1 | Drop Link (dF1) | Drop Congestion (dF1) | Drop Mobility (dF1) | Drop Witness (dF1) | Interpretation |
|---|---|---|---|---|---|---|
| relay_test | 0.9399 | 0.9282 (-0.0117) | 0.8098 (-0.1301) | 0.9205 (-0.0194) | 0.9252 (-0.0147) | All 4 roles positive (3-seed mean: L -0.011, C -0.129, M -0.020, W -0.013) |
| easy_test | 0.9233 | 0.9074 (-0.0159) | 0.7905 (-0.1328) | 0.9129 (-0.0104) | 0.8973 (-0.0260) | All 4 roles positive under clean conditions |
| hard_stress_test | 0.6948 | 0.7058 (+0.0110) | 0.5905 (-0.1043) | 0.7198 (+0.0250) | 0.7136 (+0.0188) | OOD shift: dropping L/M/W raises F1 (isolated-role miscalibration) |
| case_heldout_test | 0.6276 | 0.6693 (+0.0417) | 0.5892 (-0.0384) | 0.6231 (-0.0045) | 0.6275 (-0.0001) | Severe OOD shift: dropping Link raises F1 by +0.0417 |
