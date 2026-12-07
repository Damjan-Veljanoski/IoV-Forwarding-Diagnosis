# Table 2b: Pre-Registered 3-Tier Decision Rule Verdicts

Exact evaluation of the pre-registered 3-tier decision rules locked in `configs/experiment_plan_relay.json` (`c6fc435`) before opening any test split. Tie band `|dF1| <= 0.002`; pooled bootstrap clusters by unique `(split, relay)` unit (`n_boot = 2,000`).

| Decision Rule | Comparison (A vs B) | s41 Wins (Non-Sat / 4) | All-3 Seeds (Val & Test) | s41 Per-Split dF1 (val / test / hard / heldout ; easy) | Pooled 3 Non-Sat Test dF1 (95% CI, n=2,870, 494 clusters) | Pooled All-4 Test dF1 (95% CI, n=3,370) | Final Verdict |
|---|---|---|---|---|---|---|---|
| primary_decision_rule | T41_MA_R1 vs B2_RF_strong_142 | 2/4 | True | +0.0082 / +0.0096 / -0.1024 / -0.1130 ; +0.0285 | -0.0564 [-0.0718, -0.0430] (McNemar p=0.00e+00) | -0.0457 [-0.0591, -0.0332] | **Not_supported** |
| secondary_declared_rule_MA_vs_B3 | T41_MA_R1 vs T41_B3_recalibrated | 1/4 | False | -0.0008 / +0.0024 / -0.0235 / -0.0758 ; +0.0042 | -0.0209 [-0.0323, -0.0096] (McNemar p=1.23e-03) | -0.0178 [-0.0280, -0.0077] | **Not_supported** |
| supplemental_plain_proposal_B2_142 | T41_MA_R1 vs B2_RF_142 | 1/4 | False | +0.0009 / +0.0069 / -0.0689 / -0.0782 ; +0.0362 | -0.0360 [-0.0491, -0.0234] (McNemar p=0.00e+00) | -0.0266 [-0.0379, -0.0153] | **Not_supported** |
| supplemental_plain_proposal_B2_177 | T41_MA_R1 vs B2_RF_177 | 1/4 | False | -0.0018 / +0.0125 / -0.0591 / -0.0734 ; +0.0358 | -0.0287 [-0.0415, -0.0163] (McNemar p=1.00e-06) | -0.0203 [-0.0317, -0.0098] | **Not_supported** |
