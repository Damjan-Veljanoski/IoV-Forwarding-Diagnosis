# T27–T30 results: API models vs local model vs random forest

24 November 2026 (Dubai). Development results on `medium_train` and `medium_validation` only. **These are development estimates, not held-out performance.** No test partition was loaded. Evidence: [verification](artifacts/openrouter/verification.json), [validation aggregates](artifacts/openrouter/validation/), [pilot aggregates](artifacts/openrouter/pilot/), [declaration](artifacts/openrouter/validation_declaration.json). Design: [OPENROUTER_ADAPTER.md](OPENROUTER_ADAPTER.md).

## What was run

| Item | Value |
|---|---|
| API model | `deepseek/deepseek-v4.1-flash-1017` through OpenRouter, pinned to DeepInfra fp8, reasoning off, temperature 0, seed 42 |
| Pipeline | The unchanged `iov_diagnosis` code, prompts, policy and limits at revision e46b0ee; only the transport differs |
| Pilot | The 13 fixed `medium_train` windows of the local T10/T12 run, five methods, two LLM repetitions |
| Validation | All 1,000 `medium_validation` cases in file order, five methods, one pass, declared before the run |
| Calls | 13,788 model calls (318 pilot + 13,470 validation), every one HTTP 200 from DeepInfra, 0 reasoning tokens |
| Failures | 0 of 3,078 LLM predictions |
| Cost and time | $2.99 for validation and $0.05 for the pilot; validation took about 39 minutes with 20 parallel shards |

Integrity check: the random forest and threshold baselines were re-run inside the same batches and reproduce the repository's recorded validation metrics exactly (macro-F1 0.911633 and 0.480979).

## 1. Validation, 1,000 cases: API model vs random forest

501 benign, 334 malicious, 165 insufficient-evidence cases. Failures would count against every rate; there were none.

| Method | Macro-F1 (95% interval) | Accuracy | False accusations | Missed attacks | Decided cases | Mean seconds | Mean calls |
|---|---|---:|---:|---:|---:|---:|---:|
| Random forest (B2) | **0.912** (0.892–0.931) | 920/1000 | 12/501 | 36/334 | 860 | ~0 | 0 |
| Threshold rule (B1) | 0.481 (0.462–0.500) | 681/1000 | 12/501 | 142/334 | 1000 | ~0 | 0 |
| API collaborative | 0.453 (0.423–0.482) | 432/1000 | 3/501 | 199/334 | 302 | 18.2 | 6.2 |
| API verifier off | 0.456 (0.424–0.486) | 435/1000 | 2/501 | 198/334 | 308 | 19.2 | 6.2 |
| API single agent (B3) | 0.316 (0.292–0.338) | 315/1000 | 1/501 | 178/334 | 165 | 5.7 | 1.0 |

Intervals are case-bootstrap percentiles (2,000 resamples). "Decided" means a benign or malicious verdict rather than insufficient evidence.

Paired on the same cases:

| Comparison | Both right | Only first right | Only second right | Neither | Exact McNemar p |
|---|---:|---:|---:|---:|---:|
| Random forest vs API collaborative | 402 | 518 | 30 | 50 | < 1e-100 |
| Random forest vs API single agent | 289 | 631 | 26 | 54 | < 1e-100 |
| API collaborative vs API single agent | 262 | 170 | 53 | 515 | 2e-15 |
| API collaborative vs API verifier off | 422 | 10 | 13 | 555 | 0.68 |
| Threshold vs API collaborative | 267 | 414 | 165 | 154 | 1e-25 |

Correct verdicts by true label:

| True label | Cases | Random forest | API collaborative | API single agent |
|---|---:|---:|---:|---:|
| Honest, normal | 178 | 178 | 0 | 1 |
| Honest, congestion | 156 | 156 | 142 | 0 |
| Honest, link degradation | 167 | 152 | 6 | 0 |
| Malicious, blackhole | 167 | 167 | 116 | 142 |
| Malicious, selective forwarding | 167 | 131 | 19 | 14 |
| Uncertain, needs more evidence | 165 | 136 | 149 | 158 |

Reading:

- **The random forest is far ahead.** It is right on 920 cases; the best API method is right on 435. Its macro-F1 lead over the API collaborative method is 0.42–0.50.
- **The API methods rarely accuse an honest relay** (1 to 3 of 501, against 12 for the forest) **because they rarely decide at all.** They return "insufficient evidence" on 69–84% of cases, including all or nearly all normal honest windows.
- **Collaboration helps over the single agent** (0.453 vs 0.316), mostly by recognising congestion.
- **The citation verifier makes no measurable difference** with this model (p = 0.68).
- **On macro-F1 the API collaborative method is level with the simple threshold rule** (difference interval −0.005 to 0.061), with a very different error profile: far fewer false accusations, far more abstentions.
- The 30 cases where the API collaborative method is right and the forest is wrong are too few to rescue it by simple combination.

## 2. Pilot, 13 training cases: API model vs local model

The only local-model result committed for this pipeline is the T10/T12 run (Qwen3.5 9B Q4_K_M on Ollama, RTX 3090). The inference code, prompts and configuration at its revision (86c4892) are byte-identical to the revision used here, and the cases and repetitions are the same. Only the model differs.

| Method | Model | Macro-F1 | Accuracy | False accusations | Same verdict in both repetitions | Mean seconds | Mean tokens |
|---|---|---:|---:|---:|---:|---:|---:|
| Single agent | Local Qwen | 0.185 | 5/13 | 6/6 | 13/13 | 3.1 | 6,545 |
| Single agent | API DeepSeek | 0.283 / 0.361 | 4/13, 5/13 | 0/6 | 12/13 | 6.9 | 7,025 |
| Collaborative | Local Qwen | 0.333 | 5/13 | 0/6 | 13/13 | 23.9 | 22,081 |
| Collaborative | API DeepSeek | 0.550 / 0.463 | 7/13, 6/13 | 0/6 | 12/13 | 19.2 | 16,312 |
| Verifier off | Local Qwen | 0.222 | 6/13 | 0/6 | 13/13 | 18.6 | 14,949 |
| Verifier off | API DeepSeek | 0.463 | 6/13 | 0/6 | 13/13 | 19.7 | 16,045 |
| Random forest | — | 1.000 | 13/13 | 0/6 | — | — | — |
| Threshold | — | 0.500 | 9/13 | 0/6 | — | — | — |

Where two API values are shown they are repetition 1 and repetition 2. The random forest and threshold rows are identical in the local run and in this run.

Reading:

- **With 13 cases this is an indication, not a measurement.** One case moves accuracy by 8 points, and the local run's per-case verdicts are not in the repository, so case-level agreement cannot be computed.
- The clearest difference is the single agent: the local model accused all six honest relays; the API model accused none, on these cases and on 1 of 501 at validation scale.
- The API model was slightly less repeatable (37 of 39 repeated verdicts identical, against 39 of 39 locally).
- Speed per case is similar. The API runs many cases at once: the 1,000-case validation pass took about 39 minutes here, against a forecast of 12.7 GPU-hours locally at concurrency 1.

## 3. Context, not a matched comparison: the local model at scale

A large local-model validation run exists only on the separate `origin/osama` branch. It uses a different partition scheme (relay-grouped, 1,322 validation cases) and a modified pipeline (changed prompts, rule checks, context size and policy), so its numbers cannot be set beside the table in section 1 as like for like.

| Method on `origin/osama`, relay_validation | Macro-F1 | False accusations |
|---|---:|---:|
| Random forest (B2) | 0.924 | 16/680 |
| Local Qwen collaborative | 0.610 | 8/680 |
| Local Qwen verifier off | 0.611 | — |
| Local Qwen single agent | 0.505 | 236/680 |
| Threshold rule (B1) | 0.488 | 25/680 |

The ordering is the same in both lines of work: random forest far ahead, collaborative above single agent, verifier on and off indistinguishable. That branch's collaborative system gets normal honest windows right (230 of 231), which the pipeline used here never does (0 of 178), so most of the difference between 0.61 there and 0.45 here is likely the pipeline changes rather than the model. That is an inference, not a measurement.

## 4. After the no-shortfall rule (T28), same 1,000 validation cases

Section 1 found that the arbiter could never call a normally working relay benign. T28 adds one deterministic rule: benign when every monitor with a defined shortfall reports less than 0.2. The limit was chosen on `medium_train` without any model output and declared before the rerun ([declaration](artifacts/openrouter/T28_declaration.json)). Everything else is unchanged: same model, endpoint, prompts, cases and thresholds. Aggregates: [validation_t28](artifacts/openrouter/validation_t28/).

| Method | Macro-F1 before | Macro-F1 after (95% interval) | Accuracy after | False accusations after | Missed attacks after | Insufficient-evidence outcomes |
|---|---:|---|---:|---:|---:|---:|
| Random forest (B2) | 0.912 | 0.912 (0.892–0.931) | 920/1000 | 12/501 | 36/334 | 140 |
| API collaborative | 0.453 | **0.563** (0.532–0.592) | 574/1000 | 4/501 | 199/334 | 530 |
| API verifier off | 0.456 | **0.561** (0.531–0.590) | 574/1000 | 0/501 | 204/334 | 533 |
| Threshold rule (B1) | 0.481 | 0.481 (0.462–0.500) | 681/1000 | 12/501 | 142/334 | 0 |
| API single agent (B3) | 0.316 | 0.316 (0.293–0.338) | 316/1000 | 2/501 | 178/334 | 836 |

Correct verdicts by true label, API collaborative:

| True label | Cases | Before | After |
|---|---:|---:|---:|
| Honest, normal | 178 | 0 | 145 |
| Honest, congestion | 156 | 142 | 143 |
| Honest, link degradation | 167 | 6 | 14 |
| Malicious, blackhole | 167 | 116 | 116 |
| Malicious, selective forwarding | 167 | 19 | 19 |
| Uncertain, needs more evidence | 165 | 149 | 137 |

Reading:

- **The rule did what the offline replay predicted** (0.566 and 577 correct predicted; 0.563 and 574 measured). It fired on 164 cases: 154 honest relays, 10 uncertain windows and no attack.
- **The collaborative method now clearly beats the threshold rule** (exact McNemar p = 2e-7) and the single agent, and still trails the random forest by about 0.35 macro-F1 (375 cases only the forest gets right against 29 only the collaborative method gets right).
- **Attack detection is unchanged**, as designed: the rule can only produce benign. The remaining misses are the two-witness gate and selective forwarding, which this rule does not address.
- **33 normal honest relays are still unresolved**: at least one monitor reported a shortfall of 0.2 or more for them.
- The single agent, random forest and threshold do not use the arbiter, so their changes are run-to-run variation only (the single agent changed 28 of 1,000 verdicts; one reply hit the output limit and counts as a failure).
- The move from 3 to 4 false accusations is not caused by the rule, which never accuses; it is variation between runs.
- 12,565 calls, all successful, $1.47. The rule skips the debate round for the cases it settles.

This is a second pass over the same validation cases, motivated by failure analysis of the first, so it is an optimistic development estimate.

**The rule was withdrawn after this measurement, on the user's instruction.** The code is back to the original rules; the change is kept as [a patch](artifacts/openrouter/T28_no_shortfall.patch).

## 5. A second, larger API model under the original rules (T29)

After section 4 the rule was withdrawn, so this section uses the original rules again. The model is `qwen/qwen4-max` on its Alibaba endpoint: the flagship of the local model's family, and the newest large model on OpenRouter that still allows temperature 0, a fixed seed and reasoning switched off. Frontier models that force reasoning on, or accept no temperature setting, cannot run under this project's decoding contract. Declared before the run: [T29_declaration.json](artifacts/openrouter/T29_declaration.json). Aggregates: [screen_t29](artifacts/openrouter/screen_t29/).

Screen: 61 `medium_train` cases (the first 10 in file order for each of the six labels, plus the one remaining T10/T12 window), one pass, both API models on the same cases. This is a training-split screen, not validation.

| Method | Model | Macro-F1 | Correct | False accusations | Missed attacks | Failures | Cost |
|---|---|---:|---:|---:|---:|---:|---:|
| Collaborative | DeepSeek V4.1 Flash | 0.511 | 30/61 | 0/30 | 10/21 | 0 | $0.12 for both methods |
| Collaborative | Qwen4 Max | 0.276 | 20/61 | 0/30 | 21/21 | 0 | $2.47 for both methods |
| Single agent | DeepSeek V4.1 Flash | 0.290 | 18/61 | 0/30 | 13/21 | 0 | |
| Single agent | Qwen4 Max | 0.207 | 8/61 | 0/30 | 19/21 | 46 | |
| Random forest | — | 1.000 on its own training data | 61/61 | 0/30 | 0/21 | 0 | |

On the 13 T10/T12 windows alone (one pass): collaborative correct 6/13 for DeepSeek, 4/13 for Qwen4 Max, 5/13 for the local Qwen3.5 9B; single agent 4/13, 2/13 (9 failures) and 5/13 (with 6/6 false accusations locally).

Reading:

- **The larger model did worse, for two mechanical reasons.**
  - *Single agent:* 46 of 61 replies ran into the 1,024-token output limit and count as failures. The model writes longer answers than the limit allows.
  - *Collaborative:* it detected none of the 21 attacks. For 11 attacks where the witness gate passed, its malicious support was 0.49 (score 0.72 × confidence 0.68), just under the 0.5 accusation bar.
- **Replaying its saved reports with the bar at 0.45 gives exactly DeepSeek's result** (30/61, no false accusations). So with a recalibrated threshold the flagship equals the cheap model; it does not beat it.
- **It costs about 20 times more** per case.
- A full validation pass was therefore not run. It was estimated at $40–65.

The pattern across three models (local Qwen3.5 9B, DeepSeek V4.1 Flash, Qwen4 Max) is that the result is set by the decision rules and fixed thresholds, not by model strength.

## 6. Reasoning switched on (T30), original rules, same 1,000 validation cases

DeepSeek V4.1 Flash again, with one change: reasoning effort "medium" instead of off. Declared before the runs: [T30_declaration.json](artifacts/openrouter/T30_declaration.json). Aggregates: [validation](artifacts/openrouter/validation_t30_reasoning_medium/), [training screen](artifacts/openrouter/screen_t30_reasoning_medium/).

Two things to know about the setting:

- **The model has no "medium" level.** It lists max, high, low and none; OpenRouter maps "medium" to the nearest of those and does not report which. In the preflights the reasoning lengths for medium, low and high overlapped, so the levels could not be told apart.
- **This is outside the project's adapter contract**, which requires thinking off. Reasoning text was excluded and never stored; the visible answer kept its 1,024-token limit while reasoning got a separate 8,192-token allowance.

| Method | Reasoning | Macro-F1 (95% interval) | Correct | False accusations | Missed attacks | Insufficient-evidence outcomes | Failures | Mean seconds |
|---|---|---|---:|---:|---:|---:|---:|---:|
| Collaborative | off | 0.453 (0.423–0.482) | 432 | 3/501 | 199/334 | 698 | 0 | 18.2 |
| Collaborative | on | 0.468 (0.440–0.497) | 462 | **43/501** | 143/334 | 510 | 0 | 27.2 |
| Single agent | off | 0.316 (0.292–0.338) | 315 | 1/501 | 178/334 | 835 | 0 | 5.7 |
| Single agent | on | 0.406 (0.377–0.437) | 435 | **166/501** | 51/334 | 276 | 77 | 36.2 |
| Random forest | — | 0.912 | 920 | 12/501 | 36/334 | 140 | 0 | ~0 |

Paired on the same cases, reasoning off against on: collaborative 81 newly correct and 51 newly wrong (exact McNemar p = 0.011); single agent 226 and 106 (p < 1e-10).

Correct verdicts by true label, collaborative, off → on: congestion 142 → 156 of 156; link degradation 6 → 14 of 167 (and 43 now accused); normal 0 → 0 of 178; blackhole 116 → 117 of 167; selective forwarding 19 → 74 of 167; uncertain 149 → 101 of 165.

Reading:

- **Reasoning makes the system decide more, in both directions.** It catches far more selective-forwarding attacks (19 → 74) and wrongly accuses far more honest relays (3 → 43, mostly link degradation).
- **Overall accuracy rises a little** (432 → 462 correct, macro-F1 +0.016), and the paired test says the gain is real, not noise.
- **False accusations rise from 0.6% to 8.6%**, above the 5% cap the project uses for its baselines. On the project's own question, whether collaboration keeps false accusations low, reasoning makes the collaborative system worse.
- **The single agent changes most:** accuracy up by 120 cases, but it now accuses a third of honest relays (166 of 501), and 77 replies failed, almost all because reasoning used up the whole output allowance.
- **With reasoning on, collaboration and the single agent are no longer clearly different in accuracy** (p = 0.16), but the collaborative system makes about a quarter as many false accusations.
- **Cost and time:** $3.72 for the two methods, 5.6 million reasoning tokens; calls take about 1.5 times as long for the collaborative method and 6 times as long for the single agent.
- The 61-case training screen pointed the same way (collaborative 30 → 34 correct, single agent 18 → 25 with 8 false accusations).
- The random forest is unaffected and still far ahead.

This is a further pass over the same validation cases; no setting was selected from it.

## Limits

- One pass per configuration, one endpoint, no tuning for this model. The prompts were written around the local model and the decision policy on this branch was never tuned.
- The random forest was fitted on labelled training cases and its settings were selected on this same validation split, so its 0.912 is optimistic. The LLM methods use no labels.
- The archive was re-zipped from the extracted folder. Its six partitions match the audited hashes; the zip's own hash differs from the audited archive hash.
- A like-for-like local-vs-API comparison at scale would need either the local model's saved predictions on these 1,000 cases, or the API model run through the `origin/osama` pipeline on its validation split. Neither was done.
