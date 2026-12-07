# Final presentation

`IoV_Forwarding_Diagnosis_Final.pptx` is the 16-slide final-project deck that goes with the demo. `IoV_Forwarding_Diagnosis_Final.pdf` is a PowerPoint export of the same slides; it has no speaker notes. `build_deck.js` generates the deck, so edit the script and rebuild rather than editing the .pptx by hand.

```bash
cd presentation && npm install && node build_deck.js
```

The Assignment 2 proposal deck (`Assignment 2/IoV_Forwarding_Diagnosis.pptx`) is unchanged. It describes the proposed design, including zero-shot Ollama specialists, the hand-weighted arbiter, debate, five runs on an RTX 5070 and a 70/15/15 split. The final system differs on all of these, so present this deck instead.

## Where each slide's numbers come from

All results are seed 41 on the sealed test splits unless a slide says "3-seed mean". Tables are in `artifacts/results_t17/tables/`.

| Slide | Content | Source |
|---|---|---|
| 2 | Six behaviours mapped to three verdicts; B1 catches 17.9% of selective forwarders | `configs/label_mapping.json`; table3b |
| 3 | 0.941 relay_test Macro-F1 (3-seed); 13.2% benign FA on case_heldout_test; 8.4% benign FA at 50% masking | table1, table2a, table4 |
| 4–6 | Architecture, specialist views, arbiter rule, t_mal 0.40/0.41/0.50, ledger | final report §3; `artifacts/dev/t41_final_142_35/seed_*/val_pass2/selected_thresholds_relay_validation.json`; `scripts/t41_train_cal.py` (rank 16, alpha 32) |
| 7 | Model in equations (replaced the "changes from the proposal" table on 7 Dec; that table's content is in the slide notes): six codes and their verdict groups, LoRA r 16 / alpha 32, first-token softmax and 0.2 citation-loss weight, 48-input L2 logistic arbiter (144 weights + 3 biases), accusation gate and t_mal 0.40/0.41/0.50, 1e-6 citation check, macro-F1 | `scripts/t41_train_cal.py`, `scripts/slurm_t41_train_ma.sh`, `scripts/t41_fit_arbiters.py`, `scripts/t41_views.py`; `configs/label_mapping.json`; proposal changes: PROJECT_LOG 19 Nov (T32) and 25 Nov (T40), refinements.md |
| 8 | Partitions, baselines, B1 cutoff 0.73, sealed run (6,110 inferences, 0 failures, 02:08:36) | table2a; final report Table 3; table7a |
| 9 | relay_test comparison, 3-seed mean, FA and uncertain-accused counts | table1; table7b (matched-recall CIs) |
| 10 | Macro-F1 and benign FA across the four test splits | table2a |
| 11 | E2 masking at 0/25/50% | table4 |
| 12 | E5 arbiter ablation, E3 role removal, E4 1,796/1,800, E6 debate | table5c, table5a, table5b, refinements.md |
| 13 | Case MEDIUM_03328: evidence, specialist probabilities, MA vs B2-Strong verdicts; 35 vs 25 disagreement counts | `artifacts/results_t17/worked_traces.json`; `artifacts/test_frozen/seed_41/eval_relay_test/headline_predictions_relay_test.jsonl` |
| 14 | Cost per window and training GPU-hours; limitations | table7a; final report §8 |
| 15 | Demo views | `demo/README.md` |

The deck does not present the pre-registered pooled superiority verdict (Not supported vs B2-Strong, table2b); the operator asked for it to be left out on 2 Dec. The final report still states it, and slides 3, 10 and 16 show the shift losses it rests on.
