# Threshold baseline and scoring

T06 implementation, 14 November 2026. The results below use the supplied medium validation partition. The final experiment freeze is T13.

## Watchdog rule and selection

The baseline reads the local watchdog's received and forwarded counts. Observed shortfall is (received - forwarded) / received. It predicts malicious when this fraction is strictly greater than the threshold and benign otherwise. Rational arithmetic keeps equality on the benign side. The score is an observation ratio with no probability calibration.

Missing counts, zero received packets and forwarded counts greater than received packets produce insufficient evidence. Malformed input produces an execution failure. This explicit missing-input policy refines Assignment 2's normally binary baseline. All 1,000 validation windows have a defined ratio, so every validation prediction is binary.

Before searching validation, the implementation selected a provisional **5% maximum false-accusation rate**, following Assignment 2's example. The search maximizes three-class macro-F1 across 101 cutoffs from 0.00 to 1.00 in steps of 0.01. Ties prefer lower false accusations and then a higher cutoff. The selected threshold is **0.75**. Record any later change to this cap or search rule before the next development search and the T13 freeze.

## Medium validation results

| Measure | Result |
|---|---:|
| Windows accounted for | 1,000 |
| Accuracy | 681 / 1,000 = 68.10% |
| Macro-F1 over all three classes | 0.480979 |
| False accusations | 12 / 501 = 2.40% |
| Missed malicious cases | 142 / 334 = 42.51% |
| Malicious recall | 192 / 334 = 57.49% |
| Decided coverage | 1,000 / 1,000 = 100% |
| Predicted insufficient evidence | 0 / 1,000 |
| Execution failures | 0 / 1,000 |

The baseline assigns binary verdicts to all 165 ground-truth-uncertain validation cases. Its insufficient-evidence F1 is zero. Include this class when comparing collaboration.

| Ground truth | Predicted benign | Predicted malicious | Predicted insufficient | Failure |
|---|---:|---:|---:|---:|
| Benign | 489 | 12 | 0 | 0 |
| Malicious | 142 | 192 | 0 | 0 |
| Insufficient evidence | 126 | 39 | 0 | 0 |

## Accounting rules

The evaluator joins saved predictions to expected case IDs. Unexpected IDs, duplicates and split disagreement reject scoring. Missing predictions become failures. An unsuccessful execution cannot contribute a substantive verdict even if its record contains a label. A completed output with an unknown diagnosis is an invalid-output failure.

The confusion matrix has three truth rows and four prediction columns, including failure. Precision uses the predicted-class denominator. Recall and F1 retain failures as missed predictions for their true class. Macro-F1 averages the three labeled classes. Overall accuracy includes every assigned case. Undefined class precision/recall/F1 use zero. Rates with no denominator use JSON null.

False accusations are benign cases predicted malicious divided by all true benign cases. Missed detection includes every true malicious case without a malicious prediction, including abstentions and failures. Coverage counts benign/malicious predictions. Quality on decided cases counts correct benign/malicious predictions over all decided cases, including incorrect substantive decisions on true uncertain cases. Coverage, insufficient-evidence rate and failure rate sum to one.

Per-case runtime covers the witness tool and threshold rule. Batch timing includes loading, prediction-file writing and scoring. Calls and tokens are measured, with zero model calls/tokens for this baseline. Missing cost measurements are counted explicitly. The T08 ledger now exposes wrongful-loss aggregation. The common runner will integrate it into matched experiment outputs under T10.

The prediction function in iov_diagnosis.threshold accepts only EvidenceCase objects. The separate iov_diagnosis.scoring module loads labels. Raw predictions are saved before the run scorer reads truth. The inference function receives no hidden truth or reference answers.

## Verification

The synthetic eight-case fixture in tests/test_baseline_scoring.py contains a false accusation, abstention on a malicious case, correctly uncertain case and execution failure. Its confusion matrix is [[1,1,1,1], [0,1,1,0], [1,0,1,0]]. Expected accuracy is 3/8, false accusations 1/4, missed detections 1/2, coverage 4/8, insufficient evidence 3/8, failures 1/8 and quality on decided cases 2/4. Class F1 values are 1/3, 1/2 and 2/5, giving macro-F1 37/90.

The full suite passed 24 checks. On the actual validation predictions, scikit-learn independently matched per-class precision, recall, F1, support and accuracy. Standalone rescoring reproduced the saved metrics. [Verification](artifacts/baseline/verification.json) records the checks, exact commands, source hashes and hand-counted expectations.

After replacing the Assignment 2 sources under T23, all 27 suite checks passed. The fixed threshold was rerun on medium validation with the revised evidence tools. All 1,000 decisions and quality metrics match the original run. The links below point to the current recheck, while the original tuning search remains available.

## Reproduce development results

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.baseline tune --max-far 0.05 --output-dir artifacts/baseline/validation
.\.venv\Scripts\python.exe -m iov_diagnosis.scoring --split medium_validation --predictions artifacts/baseline/validation/predictions.jsonl --output-dir artifacts/local/validation-rescore
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

For a run using a saved threshold, the following example processes training data.

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.baseline run --split medium_train --config artifacts/baseline/validation/threshold_config.json --output-dir artifacts/local/threshold-training
```

Each run saves raw predictions, scored cases, metrics, threshold configuration and a run manifest with artifact hashes. Tuning also saves the full candidate search. Re-running replaces destination files and assigns a new run ID. File replacement is atomic. The manifest is written last so hashes can detect an incomplete mixed run after interruption. The common resumable runner is T10.

[Selected configuration](artifacts/baseline/validation/threshold_config.json) · [Validation metrics](artifacts/baseline/final_source_recheck/metrics.json) · [Candidate search](artifacts/baseline/validation/threshold_search.json) · [Run manifest](artifacts/baseline/final_source_recheck/run_manifest.json)
