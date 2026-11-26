# Table 5b: E4 Exact 1e-6 Provenance Citation Verification Across All Sealed Test Splits

60 label-free shuffled windows per model (`max_new_tokens=300`, tolerance `1e-6`). Truncated or unparseable outputs count as failures. Note: verifies exact provenance copying from `CITABLE_EXACT`, not causal reasoning.

| Split & Seed | Link | Congestion | Mobility | Witness | Single-Agent (B3) | Total Verified (1e-6) | Token-0 Match |
|---|---|---|---|---|---|---|---|
| relay_test (s41) | 60/60 | 60/60 | 60/60 | 59/60 (trunc=1) | 60/60 | 299/300 (99.67%) | 299/300 |
| relay_test (s42) | 60/60 | 60/60 | 60/60 | 60/60 | 60/60 | 300/300 (100.00%) | 299/300 |
| relay_test (s43) | 60/60 | 60/60 | 59/60 | 60/60 | 60/60 | 299/300 (99.67%) | 297/300 |
| easy_test (s41) | 60/60 | 60/60 | 60/60 | 60/60 | 60/60 | 300/300 (100.00%) | 296/300 |
| hard_stress_test (s41) | 60/60 | 60/60 | 60/60 | 58/60 (trunc=2) | 60/60 | 298/300 (99.33%) | 297/300 |
| case_heldout_test (s41) | 60/60 | 60/60 | 60/60 | 60/60 | 60/60 | 300/300 (100.00%) | 295/300 |
| **Grand Total (30 model runs)** | - | - | - | - | - | **1796/1800 (99.78%)** | - |
