# Table 3b: Error Analysis by 6 Detailed Ground-Truth Behaviors (Seed 41)

Counts show correct matches for the 3-way target class followed by the exact `Benign / Insufficient / Malicious` prediction split (`B/I/M`) on each of the six generator behaviors.

| Split | Detailed Behavior (n) | B1 Acc/Mal% | B2_RF_142 | B2_RF_strong_142 | T41_B3_recalibrated | T41_MA_R1 |
|---|---|---|---|---|---|---|
| relay_test | honest_congestion_full_queue (215) | ok 182/215 (84.7%) ; 182B/0I/33M | ok 215/215 (100.0%) ; 215B/0I/0M | ok 215/215 (100.0%) ; 215B/0I/0M | ok 215/215 (100.0%) ; 215B/0I/0M | ok 215/215 (100.0%) ; 215B/0I/0M |
| relay_test | honest_link_degradation (209) | ok 209/209 (100.0%) ; 209B/0I/0M | ok 197/209 (94.3%) ; 197B/2I/10M | ok 194/209 (92.8%) ; 194B/3I/12M | ok 192/209 (91.9%) ; 192B/5I/12M | ok 194/209 (92.8%) ; 194B/2I/13M |
| relay_test | honest_normal (267) | ok 267/267 (100.0%) ; 267B/0I/0M | ok 267/267 (100.0%) ; 267B/0I/0M | ok 267/267 (100.0%) ; 267B/0I/0M | ok 267/267 (100.0%) ; 267B/0I/0M | ok 267/267 (100.0%) ; 267B/0I/0M |
| relay_test | malicious_blackhole (221) | ok 221/221 (100.0%) ; 0B/0I/221M | ok 221/221 (100.0%) ; 0B/0I/221M | ok 221/221 (100.0%) ; 0B/0I/221M | ok 221/221 (100.0%) ; 0B/0I/221M | ok 220/221 (99.5%) ; 0B/1I/220M |
| relay_test | malicious_selective_forwarding (224) | ok 40/224 (17.9%) ; 184B/0I/40M | ok 193/224 (86.2%) ; 27B/4I/193M | ok 202/224 (90.2%) ; 19B/3I/202M | ok 204/224 (91.1%) ; 18B/2I/204M | ok 201/224 (89.7%) ; 15B/8I/201M |
| relay_test | uncertain_needs_more_evidence (234) | ok 0/234 (0.0%) ; 188B/0I/46M | ok 198/234 (84.6%) ; 23B/198I/13M | ok 192/234 (82.1%) ; 27B/192I/15M | ok 199/234 (85.0%) ; 19B/199I/16M | ok 204/234 (87.2%) ; 19B/204I/11M |
| hard_stress_test | honest_congestion_full_queue (150) | ok 66/150 (44.0%) ; 66B/0I/84M | ok 150/150 (100.0%) ; 150B/0I/0M | ok 148/150 (98.7%) ; 148B/2I/0M | ok 149/150 (99.3%) ; 149B/1I/0M | ok 150/150 (100.0%) ; 150B/0I/0M |
| hard_stress_test | honest_link_degradation (150) | ok 138/150 (92.0%) ; 138B/0I/12M | ok 70/150 (46.7%) ; 70B/48I/32M | ok 84/150 (56.0%) ; 84B/37I/29M | ok 50/150 (33.3%) ; 50B/66I/34M | ok 72/150 (48.0%) ; 72B/49I/29M |
| hard_stress_test | honest_normal (150) | ok 150/150 (100.0%) ; 150B/0I/0M | ok 149/150 (99.3%) ; 149B/1I/0M | ok 150/150 (100.0%) ; 150B/0I/0M | ok 114/150 (76.0%) ; 114B/36I/0M | ok 109/150 (72.7%) ; 109B/41I/0M |
| hard_stress_test | malicious_blackhole (170) | ok 169/170 (99.4%) ; 1B/0I/169M | ok 164/170 (96.5%) ; 0B/6I/164M | ok 168/170 (98.8%) ; 0B/2I/168M | ok 152/170 (89.4%) ; 0B/18I/152M | ok 137/170 (80.6%) ; 0B/33I/137M |
| hard_stress_test | malicious_selective_forwarding (170) | ok 40/170 (23.5%) ; 130B/0I/40M | ok 62/170 (36.5%) ; 17B/91I/62M | ok 70/170 (41.2%) ; 29B/71I/70M | ok 65/170 (38.2%) ; 17B/88I/65M | ok 50/170 (29.4%) ; 22B/98I/50M |
| hard_stress_test | uncertain_needs_more_evidence (210) | ok 0/210 (0.0%) ; 163B/0I/47M | ok 184/210 (87.6%) ; 15B/184I/11M | ok 190/210 (90.5%) ; 13B/190I/7M | ok 195/210 (92.9%) ; 5B/195I/10M | ok 189/210 (90.0%) ; 14B/189I/7M |
| case_heldout_test | honest_congestion_full_queue (75) | ok 33/75 (44.0%) ; 33B/0I/42M | ok 75/75 (100.0%) ; 75B/0I/0M | ok 75/75 (100.0%) ; 75B/0I/0M | ok 75/75 (100.0%) ; 75B/0I/0M | ok 75/75 (100.0%) ; 75B/0I/0M |
| case_heldout_test | honest_link_degradation (80) | ok 66/80 (82.5%) ; 66B/0I/14M | ok 25/80 (31.2%) ; 25B/8I/47M | ok 31/80 (38.8%) ; 31B/5I/44M | ok 24/80 (30.0%) ; 24B/16I/40M | ok 31/80 (38.8%) ; 31B/18I/31M |
| case_heldout_test | honest_normal (80) | ok 80/80 (100.0%) ; 80B/0I/0M | ok 80/80 (100.0%) ; 80B/0I/0M | ok 80/80 (100.0%) ; 80B/0I/0M | ok 76/80 (95.0%) ; 76B/4I/0M | ok 58/80 (72.5%) ; 58B/22I/0M |
| case_heldout_test | malicious_blackhole (85) | ok 85/85 (100.0%) ; 0B/0I/85M | ok 77/85 (90.6%) ; 0B/8I/77M | ok 83/85 (97.6%) ; 0B/2I/83M | ok 78/85 (91.8%) ; 0B/7I/78M | ok 57/85 (67.1%) ; 0B/28I/57M |
| case_heldout_test | malicious_selective_forwarding (85) | ok 20/85 (23.5%) ; 65B/0I/20M | ok 21/85 (24.7%) ; 2B/62I/21M | ok 21/85 (24.7%) ; 30B/34I/21M | ok 20/85 (23.5%) ; 4B/61I/20M | ok 16/85 (18.8%) ; 8B/61I/16M |
| case_heldout_test | uncertain_needs_more_evidence (95) | ok 0/95 (0.0%) ; 72B/0I/23M | ok 84/95 (88.4%) ; 5B/84I/6M | ok 84/95 (88.4%) ; 6B/84I/5M | ok 87/95 (91.6%) ; 4B/87I/4M | ok 87/95 (91.6%) ; 4B/87I/4M |
