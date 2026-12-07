# Threshold baseline (B1) and scoring

Implements the B1 threshold watchdog (Assignment 2 section 8.2) in `iov_diagnosis.threshold` and `iov_diagnosis.baseline`, and the shared three-class scorer in `iov_diagnosis.scoring`. No fitted threshold is included; fit it once relay_validation is released.

## Watchdog rule and selection

The baseline reads the local watchdog's received and forwarded counts. Observed shortfall is (received − forwarded) / received. It predicts malicious when this fraction is strictly greater than the cutoff and benign otherwise; rational arithmetic keeps equality on the benign side. Missing counts, zero received packets or forwarded counts above received produce insufficient evidence. Malformed input produces an execution failure.

`baseline tune` searches cutoffs from 0.00 to 1.00 in steps of 0.01 on relay_validation only, maximizing three-class macro-F1 subject to a false-accusation cap given by `--max-far` (default 0.05, the proposal's example). Ties prefer a lower false-accusation rate, then a higher cutoff. Fix the cap before searching and record it.

## Accounting rules

The evaluator joins saved predictions to expected case IDs. Unexpected IDs, duplicates and split disagreement reject scoring. Missing predictions become failures. An unsuccessful execution cannot contribute a substantive verdict. A completed output with an unknown diagnosis is an invalid-output failure.

The confusion matrix has three truth rows and four prediction columns, including failure. Precision uses the predicted-class denominator; recall and F1 keep failures as misses for their true class. Macro-F1 averages the three labelled classes. Undefined precision, recall or F1 use zero; rates with no denominator use null.

False accusations are benign cases predicted malicious over all true benign cases. Missed detection counts every true malicious case without a malicious prediction, including abstentions and failures. Coverage counts benign or malicious predictions. Quality on decided cases counts correct benign or malicious predictions over all decided cases. Coverage, insufficient-evidence rate and failure rate sum to one. Runtime, calls and tokens are recorded per case; missing measurements are counted explicitly.

The prediction function accepts only `EvidenceCase` objects. Labels are loaded only by the scorer, after raw predictions are saved.

## Commands

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.baseline tune --max-far 0.05 --output-dir artifacts/baseline/relay_validation
.\.venv\Scripts\python.exe -m iov_diagnosis.baseline run --split relay_train --config artifacts/baseline/relay_validation/threshold_config.json --output-dir artifacts/local/threshold-training
.\.venv\Scripts\python.exe -m iov_diagnosis.scoring --split relay_validation --predictions <predictions.jsonl> --output-dir artifacts/local/rescore
```

Each run saves raw predictions, scored cases, metrics, the threshold configuration and a run manifest with hashes; tuning also saves the full cutoff search. The manifest is written last.

## Tests

`tests/test_baseline_scoring.py` includes a synthetic eight-case fixture with a false accusation, an abstention on a malicious case, a correctly uncertain case and an execution failure, with hand-counted expectations, plus exact threshold-boundary regressions.
