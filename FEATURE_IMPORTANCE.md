# B2 feature importance and removal uncertainty

T25, requested 15 November 2026; owner Damjan, implementation and experiment assistance by Codex. This extends E1/B2 development before T13. It does not replace T11 or change specialist evidence views.

## Questions and protocol

1. **What is individually informative?** Estimate mutual information (MI) between each numeric feature or missing indicator and the three-way target. Use each internal fold's training portion, a median imputer fitted there, three estimator seeds, and one shuffled-label reference per fold. Report bits, fold variability and shuffled-label values. MI is marginal, can reflect redundant evidence and finite-sample/cardinality bias, and cannot be summed across features. The shuffled-label reference is not a significance test or an exact bias correction.
2. **What does the fitted model depend on?** Jointly permute all summaries of a source field, including their missingness, on held-out fold rows. Use five seeded repeats per group. The shared permutation preserves the group's internal relationships but can create combinations inconsistent with other sources. This is fixed-model dependence, not causal importance.
3. **What information can other evidence replace?** Remove the entire source field and retrain the forest and imputer on the same fold-training rows. Its missing indicators disappear with it. Evaluate on exactly the same held-out cases. Also remove five broader bundles to expose redundancy across source fields.
4. **How does removal change uncertainty?** Compare per-case probability entropy and aggregate entropy, log loss, multiclass Brier loss, probability of the insufficient-evidence class and the frequency of that predicted class. These measure model behavior, not the intrinsic uncertainty of the event. Forest probabilities are uncalibrated; lower entropy can accompany worse predictions.

Use three seeded, row-stratified folds wholly inside the original 7,000-case medium_train partition. Fit 24 conditions per fold: full evidence, 18 source removals and five bundle removals (72 forests). Each of 23 groups receives five permutation repeats per fold (345 evaluations). All numeric features and preprocessing match T11; estimator settings are fixed to its 200-tree reference, seed 42, one CPU worker. There is no new hyperparameter search and this run never loads validation or test cases. The reference settings were previously selected on validation, so this is exploratory analysis conditional on those settings, not a nested selection estimate.

The five bundles are all forwarding counters (local, queried and neighboring), all RSSI fields, all queue fields, all mobility fields, and all neighbor-report fields. Groups overlap; their effects cannot be summed. The 18 source groups and 37 input features, source paths, units and provenance are recorded in feature_groups.json.

## Reproduce

```powershell
.\.venv\Scripts\python.exe -u -m iov_diagnosis.feature_study --config configs/feature_study.json --output-dir artifacts/feature_importance/training_cv
.\.venv\Scripts\python.exe scripts/verify_feature_study.py
.\.venv\Scripts\python.exe scripts/plot_feature_study.py
```

The main CLI requires a new or empty destination to preserve earlier runs. A nontraining split in the configuration is rejected before the archive is read. It records an active manifest first, checkpoint metrics and per-fold predictions during execution, and a complete or failed manifest at the end. An interrupted run is retained; this study does not implement resume. For a new run, use a fresh destination and adjust the report/verification scripts' folder constant accordingly.

Saved artifacts include the configuration, seeded fold membership for every case, individual/fold MI, per-repeat permutation metrics, fold removal metrics, all 24 sets of out-of-fold probabilities and labels, pooled metrics, rankings, source/archive hashes, command, timing and hardware. Reports and figures point to their contributing run. No model from this study is promoted to the inference path.

## Interpretation limits and next decision

Use macro-F1, FAR, malicious recall, coverage and probability-quality measures together. Positive macro-F1 loss means removal/permutation harmed predictive quality; positive entropy change means increased predictive uncertainty. Preserve negative effects. Fold and permutation standard deviations describe this experiment, not independent confidence intervals. Row-stratified internal folds do not measure performance on previously unseen relays.

Retraining changes the feature count and consequently the forest's square-root feature sampling and random split sequence, even with the same seed. Small removal effects can reflect these changes as well as evidence content. The fitted-model permutation comparison helps separate this behavior from dependence; neither is causal evidence. A feature with weak marginal MI may still help through interactions, and correlated features can have small individual removal effects while their bundle matters substantially.

T13 must explicitly decide whether to compare a small feature shortlist on medium validation before freezing. This study alone does not remove evidence, change the model or establish a better feature subset. T11 remains the full-feature comparator; any selected subset must be versioned and matched across affected comparisons.

## Measured findings and handoff

Run **T25-20261115T154833023580Z** completed all 72 forests and 345 permutations in **582.11 seconds** on the laptop CPU. All 7,000 training cases have exactly one held-out prediction in each of 24 conditions. The baseline out-of-fold accuracy is **91.14%**, macro-F1 **0.901847**, FAR **152/3,500 = 4.34%**, malicious recall **2,101/2,334 = 90.02%**, decided coverage **85.93%** and mean predictive entropy **0.682060 bits**. These differ from T11 validation metrics because this is a different assessment: internal training CV, with each model fitted to approximately two-thirds of medium_train.

| Removed evidence, then retrained | Macro-F1 loss (percentage points) | Mean entropy change (bits) | Resulting FAR |
|---|---:|---:|---:|
| Queue occupancy summaries | +3.636 | +0.092954 | 5.429% |
| Queue-drop percentage | +3.120 | +0.057144 | 4.743% |
| Forwarding delay | +2.702 | +0.053594 | 4.886% |
| Both queue fields | +9.745 | +0.175852 | 5.514% |
| All forwarding counters | +2.754 | +0.093297 | 13.000% |
| All mobility evidence | +2.203 | +0.015372 | 4.714% |
| All neighbor-report summaries | -0.517 | -0.076439 | 4.171% |

The strongest marginal MI features are queue-drop percentage (**0.4143 bits**), local forwarded count (**0.3941**), maximum queue occupancy (**0.3501**), queried downstream count (**0.3327**) and forwarding delay (**0.3071**). These values overlap. Shuffled-label references for some counts are around 0.07-0.08 bits, making raw MI a poor standalone pruning rule. Count features remain useful in interactions and for fairness even when individual removal effects are modest.

**Keep forwarding evidence in the shortlist.** Removing all forwarding counters increases false accusations from 152/3,500 to **455/3,500 (13%)**, even though macro-F1 loses only 2.75 percentage points. Removing queue fields increases entropy and damages uncertain-class recognition substantially. The relay's queue observations remain self-reports: predictive association does not authenticate those claims or change verifier trust rules.

The existing full-feature model loses about 5.32 macro-F1 percentage points when neighbor-report summaries are permuted, but a retrained model without those summaries gains about 0.52 points. This suggests the fitted model uses them while other evidence can substitute; the cross-fold variation is substantial. Similarly, lower entropy after removal is not proof of better certainty. These findings concern the RF's numeric representation, not whether watchdog reports, freshness checks or the witness gate are dispensable.

**Initial recommendation (superseded by the user decision below):** retain T11 as the full-feature comparator. Keep queue occupancy, queue drops, forwarding delay and corroborating forwarding counts in any first shortlist. Consider a small, explicitly versioned validation comparison of the full RF against a model without neighbor-report summaries and a cautiously reduced set informed by stable low-importance groups. MI and this diagnostic do not by themselves authorize pruning agent evidence or promote a new RF. Avoid choosing many subsets repeatedly on validation.

All **59 tests passed**. Verification independently rescored all 24 conditions, checked every probability/entropy/class label, reconciled folds/permutations/fits and artifact/source/archive hashes, and confirmed that a nontraining configuration fails before archive/output access. The console retains scikit-learn dtype warnings for fractional median imputations in discrete count features; a regression check confirms that the estimator's category-counting MI equals explicitly encoded categorical MI. There were no failed cases or failed fits. No validation or test cases were loaded.

[Full generated tables](artifacts/feature_importance/training_cv/RESULTS.md) · [Machine-readable summary](artifacts/feature_importance/training_cv/summary.json) · [Run manifest](artifacts/feature_importance/training_cv/run_manifest.json) · [Verification](artifacts/feature_importance/verification.json) · [Figure](artifacts/feature_importance/feature_importance.png).

![B2 feature information, permutation/removal effects and predictive uncertainty](artifacts/feature_importance/feature_importance.png)

## User decision, 15 November 2026

Retain all 37 numeric features and the 13 existing training-fitted missing indicators. No feature pruning or subset comparison is required for now. The T25 measurements remain diagnostic evidence; T11 remains the selected model. This supersedes the earlier shortlist recommendation. Further T13 tuning may be omitted if the user decides to do so; an explicit configuration freeze before final scoring remains necessary under the fixed-split protocol. T13 has not been cancelled.
