# Table 7b: Matched-Recall Benign False-Accusation Differences (`relay_test`, Seed 41)

Relay-clustered bootstrap (`2,000` resamples over 38 unseen relays) re-selecting thresholds inside each resample to match target malicious recall. Negative values favor Method A (lower FA).

| Comparison (A - B) | Recall >= 88% | Recall >= 90% | Recall >= 91% | Recall >= 92% |
|---|---|---|---|---|
| T41_MA_R1_minus_B2_RF_142 | -0.29pp [-1.18, +0.71] (p_lower=0.56) | -0.29pp [-1.03, +0.76] (p_lower=0.49) | +0.14pp [-0.95, +0.85] (p_lower=0.41) | +0.14pp [-0.87, +0.99] (p_lower=0.37) |
| T41_MA_R1_minus_B2_RF_strong_142 | -0.14pp [-1.21, +0.91] (p_lower=0.58) | +0.00pp [-1.17, +1.02] (p_lower=0.57) | -0.29pp [-1.21, +1.02] (p_lower=0.61) | -0.29pp [-1.16, +0.90] (p_lower=0.62) |
| T41_MA_R1_minus_T41_B3_recalibrated | +0.00pp [-0.75, +0.85] (p_lower=0.40) | +0.00pp [-0.72, +1.01] (p_lower=0.28) | +0.43pp [-0.57, +1.04] (p_lower=0.17) | +0.43pp [-0.30, +1.18] (p_lower=0.09) |
| T41_B3_recalibrated_minus_B2_RF_strong_142 | -0.14pp [-1.31, +0.89] (p_lower=0.59) | +0.00pp [-1.45, +0.91] (p_lower=0.67) | -0.72pp [-1.58, +0.74] (p_lower=0.78) | -0.72pp [-1.63, +0.46] (p_lower=0.86) |
