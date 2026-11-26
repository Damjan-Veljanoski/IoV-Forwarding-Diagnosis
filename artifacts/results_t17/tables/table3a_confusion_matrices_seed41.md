# Table 3a: 3x3+Failure Confusion Matrices & Per-Class Precision/Recall/F1 (Seed 41)

Exact three-truth-row by three-prediction-column (+ failure) confusion tables across `relay_test`, `hard_stress_test`, and `case_heldout_test` (`0` failures everywhere).

| Split | Method | True Class (n) | Pred Benign | Pred Insuff | Pred Malicious | Pred Failed | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|---|---|
| relay_test | B1 Threshold | benign (691) | 658 | 0 | 33 | 0 | 0.6388 | 0.9522 | 0.7647 |
| relay_test | B1 Threshold | insufficient_evidence (234) | 188 | 0 | 46 | 0 | 0.0000 | 0.0000 | 0.0000 |
| relay_test | B1 Threshold | malicious (445) | 184 | 0 | 261 | 0 | 0.7676 | 0.5865 | 0.6650 |
| relay_test | B2 Plain RF (142) | benign (691) | 679 | 2 | 10 | 0 | 0.9314 | 0.9826 | 0.9563 |
| relay_test | B2 Plain RF (142) | insufficient_evidence (234) | 23 | 198 | 13 | 0 | 0.9706 | 0.8462 | 0.9041 |
| relay_test | B2 Plain RF (142) | malicious (445) | 27 | 4 | 414 | 0 | 0.9474 | 0.9303 | 0.9388 |
| relay_test | B2 Strong RF (142) | benign (691) | 676 | 3 | 12 | 0 | 0.9363 | 0.9783 | 0.9568 |
| relay_test | B2 Strong RF (142) | insufficient_evidence (234) | 27 | 192 | 15 | 0 | 0.9697 | 0.8205 | 0.8889 |
| relay_test | B2 Strong RF (142) | malicious (445) | 19 | 3 | 423 | 0 | 0.9400 | 0.9506 | 0.9453 |
| relay_test | B3 Single-Agent (cal) | benign (691) | 674 | 5 | 12 | 0 | 0.9480 | 0.9754 | 0.9615 |
| relay_test | B3 Single-Agent (cal) | insufficient_evidence (234) | 19 | 199 | 16 | 0 | 0.9660 | 0.8504 | 0.9045 |
| relay_test | B3 Single-Agent (cal) | malicious (445) | 18 | 2 | 425 | 0 | 0.9382 | 0.9551 | 0.9465 |
| relay_test | MA_R1 Multi-Agent | benign (691) | 676 | 2 | 13 | 0 | 0.9521 | 0.9783 | 0.9650 |
| relay_test | MA_R1 Multi-Agent | insufficient_evidence (234) | 19 | 204 | 11 | 0 | 0.9488 | 0.8718 | 0.9087 |
| relay_test | MA_R1 Multi-Agent | malicious (445) | 15 | 9 | 421 | 0 | 0.9461 | 0.9461 | 0.9461 |
| hard_stress_test | B1 Threshold | benign (450) | 354 | 0 | 96 | 0 | 0.5463 | 0.7867 | 0.6448 |
| hard_stress_test | B1 Threshold | insufficient_evidence (210) | 163 | 0 | 47 | 0 | 0.0000 | 0.0000 | 0.0000 |
| hard_stress_test | B1 Threshold | malicious (340) | 131 | 0 | 209 | 0 | 0.5938 | 0.6147 | 0.6040 |
| hard_stress_test | B2 Plain RF (142) | benign (450) | 369 | 49 | 32 | 0 | 0.9202 | 0.8200 | 0.8672 |
| hard_stress_test | B2 Plain RF (142) | insufficient_evidence (210) | 15 | 184 | 11 | 0 | 0.5576 | 0.8762 | 0.6815 |
| hard_stress_test | B2 Plain RF (142) | malicious (340) | 17 | 97 | 226 | 0 | 0.8401 | 0.6647 | 0.7422 |
| hard_stress_test | B2 Strong RF (142) | benign (450) | 382 | 39 | 29 | 0 | 0.9009 | 0.8489 | 0.8741 |
| hard_stress_test | B2 Strong RF (142) | insufficient_evidence (210) | 13 | 190 | 7 | 0 | 0.6291 | 0.9048 | 0.7422 |
| hard_stress_test | B2 Strong RF (142) | malicious (340) | 29 | 73 | 238 | 0 | 0.8686 | 0.7000 | 0.7752 |
| hard_stress_test | B3 Single-Agent (cal) | benign (450) | 313 | 103 | 34 | 0 | 0.9343 | 0.6956 | 0.7975 |
| hard_stress_test | B3 Single-Agent (cal) | insufficient_evidence (210) | 5 | 195 | 10 | 0 | 0.4827 | 0.9286 | 0.6352 |
| hard_stress_test | B3 Single-Agent (cal) | malicious (340) | 17 | 106 | 217 | 0 | 0.8314 | 0.6382 | 0.7221 |
| hard_stress_test | MA_R1 Multi-Agent | benign (450) | 331 | 90 | 29 | 0 | 0.9019 | 0.7356 | 0.8103 |
| hard_stress_test | MA_R1 Multi-Agent | insufficient_evidence (210) | 14 | 189 | 7 | 0 | 0.4610 | 0.9000 | 0.6097 |
| hard_stress_test | MA_R1 Multi-Agent | malicious (340) | 22 | 131 | 187 | 0 | 0.8386 | 0.5500 | 0.6643 |
| case_heldout_test | B1 Threshold | benign (235) | 179 | 0 | 56 | 0 | 0.5665 | 0.7617 | 0.6497 |
| case_heldout_test | B1 Threshold | insufficient_evidence (95) | 72 | 0 | 23 | 0 | 0.0000 | 0.0000 | 0.0000 |
| case_heldout_test | B1 Threshold | malicious (170) | 65 | 0 | 105 | 0 | 0.5707 | 0.6176 | 0.5932 |
| case_heldout_test | B2 Plain RF (142) | benign (235) | 180 | 8 | 47 | 0 | 0.9626 | 0.7660 | 0.8531 |
| case_heldout_test | B2 Plain RF (142) | insufficient_evidence (95) | 5 | 84 | 6 | 0 | 0.5185 | 0.8842 | 0.6537 |
| case_heldout_test | B2 Plain RF (142) | malicious (170) | 2 | 70 | 98 | 0 | 0.6490 | 0.5765 | 0.6106 |
| case_heldout_test | B2 Strong RF (142) | benign (235) | 186 | 5 | 44 | 0 | 0.8378 | 0.7915 | 0.8140 |
| case_heldout_test | B2 Strong RF (142) | insufficient_evidence (95) | 6 | 84 | 5 | 0 | 0.6720 | 0.8842 | 0.7636 |
| case_heldout_test | B2 Strong RF (142) | malicious (170) | 30 | 36 | 104 | 0 | 0.6797 | 0.6118 | 0.6440 |
| case_heldout_test | B3 Single-Agent (cal) | benign (235) | 175 | 20 | 40 | 0 | 0.9563 | 0.7447 | 0.8373 |
| case_heldout_test | B3 Single-Agent (cal) | insufficient_evidence (95) | 4 | 87 | 4 | 0 | 0.4971 | 0.9158 | 0.6444 |
| case_heldout_test | B3 Single-Agent (cal) | malicious (170) | 4 | 68 | 98 | 0 | 0.6901 | 0.5765 | 0.6282 |
| case_heldout_test | MA_R1 Multi-Agent | benign (235) | 164 | 40 | 31 | 0 | 0.9318 | 0.6979 | 0.7981 |
| case_heldout_test | MA_R1 Multi-Agent | insufficient_evidence (95) | 4 | 87 | 4 | 0 | 0.4028 | 0.9158 | 0.5595 |
| case_heldout_test | MA_R1 Multi-Agent | malicious (170) | 8 | 89 | 73 | 0 | 0.6759 | 0.4294 | 0.5252 |
