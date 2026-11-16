# Implementation and evaluation plan

**Research question.** Does collaboration reduce false accusations while preserving attack detection and useful coverage at a feasible cost per relay window? A system that abstains on every case could avoid all false accusations. Report coverage and malicious recall alongside the false-accusation rate.

The governing design is the Assignment 2 report revised 29 October 2026 and its final 15-slide deck. [The revision comparison](ASSIGNMENT2_CHANGES.md) records implementation impacts. The user's supplied-split instruction governs data membership.

[refinements.md](refinements.md) is the ongoing register of dataset-driven adaptations and implementation choices from the final proposal.

## Calendar

All dates are November 2026, Dubai time. Damjan owns laptop development, CPU baselines, analysis and integration; Osama owns GPU setup and real-model runs under [TASKS.md](TASKS.md). Treat the calendar as a target and use the timing pilot to budget the shared workload. The critical path runs from the evidence contract through a real-model trace, validation freeze, matched evaluation and clean reproduction.

| Date | Engineering and evaluation | Evidence due by end of day |
|---|---|---|
| Sat 14 | Confirm deadline and team ownership. Inventory the supplied files, define the label/evidence boundary, check local model availability and establish the environment. | Split manifest, setup record, feature contract draft and open decisions |
| Sun 15 | Build loader, role-scoped evidence tools, trace format and threshold watchdog. Run a real-model smoke case. Benchmark a small fixed training sample for full, single and ablated workflows as soon as each is available. | First trace, boundary checks, measured throughput or blocker, initial compute budget |
| Mon 16 | Connect all four specialists, verifier, coordinator and arbiter. Build the matched single agent and verifier-off variant. Exercise invalid citations, missing sources and service failure. | End-to-end training traces, baseline outputs and proof of a conditional branch |
| Tue 17 | Tune on validation, test scoring with hand-counted examples, finish the runtime pilot and RF baseline. Freeze configurations and the experiment matrix before final scoring. | Versioned prompts, thresholds, case manifests, release configuration and run forecast |
| Wed 18 | Start frozen main comparisons on all 1,000 medium test windows. Run deterministic baselines once. Checkpoint case results, monitor throughput and reconcile run IDs. | Per-case outputs and status counts for each method and repetition |
| Thu 19 | Finish core runs and paired comparisons. Evaluate additional supplied splits independently. Run proposal extensions in priority order as compute permits. | Machine-readable results, metrics, run durations, extension status and deviations |
| Fri 20 | Analyze failures and cause subgroups, review three cases, write results and prepare the demonstration. | Draft paper and slides, trace-backed case studies, demo with replay |
| Sat 21 | Reproduce from a clean checkout, reconcile tables with raw results, rehearse and assemble the final package. | Submission-ready repository or archive, paper, slides, demo and contribution statement |
| Sun 22 | Contingency and submission according to the confirmed portal cutoff. | Actual submission time and receipt recorded by submitting member |


## Laptop and GPU responsibilities (15 November update)

Damjan handles adapter/CLI implementation, role prompts, evidence boundaries, deterministic verification/arbitration/ledger, orchestration, batch/checkpoint tools, CPU baselines, analysis, configuration review/freeze, paper and release integration. Osama handles Ollama/model installation, real-model smoke checks, timing pilots, model-side validation runs, frozen LLM comparisons/ablations and live inference for demo/reproduction. Osama is the named GPU owner; record his actual contributions when completed.

T05 laptop implementation is mock-verified and can support T07 development before GPU setup. GPU-dependent acceptance remains open until Osama returns real traces. Apply the same separation to T07/T09/T10. Mixed tasks remain incomplete until their original real-run acceptance evidence is available; mocks never substitute for measured performance.

Use [GPU_HANDOFF.md](GPU_HANDOFF.md). Damjan publishes implementation/configuration deliverables; Osama uses an identified code revision, dependency lock, config/prompts, split/case lists and exact command, preparing training acceptance/pilot manifests himself. Osama obtains the course archive locally, checks hashes, executes the versioned split/method/config, and records durable raw predictions, traces, failure logs, timings/tokens, environment and model identity. Share fixes/config changes through versioned code. Develop/smoke on medium train; then run validation under the versioned plan. Both sides honor T13 freeze before any test evaluation. This allocation changes owners, not experiment membership, acceptance standards or completed results.

**Independent completion, 16 November:** Osama validates and closes his GPU milestones and immediately continues when actual prerequisites exist; no Damjan approval is required. This supersedes any earlier wording implying a separate approval/review gate. Osama prepares training acceptance/pilot case manifests and owns both T12 measurements and compute forecast; Damjan's later cross-check is nonblocking. Damjan still creates required laptop fixes/extensions and the T13 frozen configuration/case-manifest deliverable. Missing artifacts can block the work that consumes them, not unrelated tasks. Once the frozen protocol is published and matches the intended run, Osama can start T14/T15 without another sign-off. Full mixed-task closure still requires all implementation/execution/analysis evidence. Scope, evidence quality, versioning and the freeze-before-test rule are unchanged.

**T02 approval, 16 November:** reviewed Osama's recorded GPU-PC setup/inference against the checker, setup config and dependency lock. All 18 checks pass and four synthetic failure variants are rejected; [review evidence](artifacts/setup/T02_review.json) closes T02. The responding HTTP API makes the CLI PATH flag nonblocking. This approves setup only; T05/T07/T09/T10 live diagnosis acceptance and T12 timing are next. No fresh GPU run, throughput estimate or test evaluation was performed by the review.

**T07 laptop checkpoint, 15 November:** four role-scoped reports/traces, own-view verification, unavailable-data abstention and partial-failure accounting are implemented and mock-verified (82 tests). [Specialists](SPECIALISTS.md) records normal/failure commands and Osama's pending live acceptance. T09 laptop work can proceed on this interface; correction/debate, case-wide budgets and final integrated arbitration are not part of this first round.

**T09 laptop checkpoint, 15 November:** the bounded LangGraph correction/debate/arbiter workflow is implemented and passes 100 tests plus five mock CLI scenarios. [Orchestration](ORCHESTRATION.md) records strict-margin/rollback rules, conservative token admission, local-deadline limits and Osama's pending live acceptance. T10 laptop development can proceed; no GPU/model performance or final test score has been measured.

**T10 laptop checkpoint, 15 November:** the single-agent comparator, explicitly defined neutral verifier-off variant, five-method batch runner and separate scorer are implemented. All 114 tests, eight matched mock terminals/resume/failure checks and a two-prediction CPU-only smoke pass. [Batch protocol](BATCH_RUNNER.md) defines evidence access, same-seed repeats, CPU-once accounting, conservative interrupted-result retention and the test-freeze guard. Osama owns live acceptance and T12 timing. Damjan can prepare manifests and reproduction tooling now; no real-model quality or throughput is claimed.

**T13 laptop checkpoint, 16 November:** [EXPERIMENT_PROTOCOL.md](EXPERIMENT_PROTOCOL.md) and configs/experiment_plan.json define the current E1/E4 validation candidate, separate supplied test jobs, CPU-once/five-LLM-repeat counts and pending configuration decisions. Scripts/prepare_protocol.py generates audited ID-only manifests and exact runner signatures, checks readiness/validation artifacts and creates freeze markers only when evidence is complete. All 125 tests pass; official preparation/refusal checks made no inference calls or test projections. T13 stays Waiting for Osama's T10/T12/validation evidence and actual candidate selection; no official freeze exists. B3 v1 versus specialist v2 domain guidance is an explicit unresolved comparison decision, and witness/benign coverage must be assessed on validation. Scripts are outside the inference fingerprint, so this preparation alone does not invalidate ongoing fixed-revision GPU work.

## Data contract

| Supplied file inside the archive | Windows | Purpose |
|---|---:|---|
| `medium_train_sft.jsonl` | 7,000 | Develop tools and prompts, select examples, fit any supervised baseline |
| `medium_validation_sft.jsonl` | 1,000 | Select features, tune thresholds and choose configurations |
| `medium_test_sft.jsonl` | 1,000 | Frozen main comparison on all cases |
| `easy_test_sft.jsonl` | 500 | Separate easy-condition evaluation |
| `hard_stress_test_sft.jsonl` | 1,000 | Separate stress evaluation |
| `case_heldout_test_sft.jsonl` | 500 | Separate evaluation on held-out scenario types |

Keep every record in its provided split. Record file hashes, counts, duplicate-ID checks and cross-split relay overlap. Use case IDs only to join traces and scores. Each JSONL row embeds telemetry as JSON in the user message. Parse that payload and construct model inputs from explicitly selected observations. The scorer reads `ground_truth.true_behavior` after prediction. A supervised RF may use training targets for fitting. Exclude identifiers, generator fields, hidden truth, reference assistant messages and the summary CSVs from predictors and evidence tools.

| Three-way target | Supplied values of `true_behavior` |
|---|---|
| Benign | `honest_normal`, `honest_link_degradation`, `honest_congestion_full_queue` |
| Malicious | `malicious_blackhole`, `malicious_selective_forwarding` |
| Insufficient evidence | `uncertain_needs_more_evidence` |

## Build sequence and interfaces

1. **Loader and evidence tools.** Read one split from the ZIP, validate types, units, observation counts and timestamps, and retain missing-source flags. Return source paths, values, units, aggregation and provenance from each tool. Mark relay self-reports explicitly. Undefined ratios, empty arrays and stale reports carry availability flags. Preserve the difference between a measured zero and a missing value.
2. **Specialist calls.** Every specialist receives the common observed-loss summary plus its own causal evidence. Each returns revised section 5.3's agent, cause, one score, confidence, coverage, evidence_cited, abstain and rationale. Link scores link, congestion scores congestion, mobility scores mobility, and witness scores malicious. Enforce that mapping and reject multi-cause score vectors. Compute coverage from the tools and check any agent-reported value against it. Packet-level loss timing and affected packet types are unavailable because the dataset supplies window totals.
3. **Verification and coordination.** Check citations for existence in that agent's own view, value match and direction. Common loss context cannot by itself establish a cause. Remove failed citations and use their pass fraction as the verification score. Re-query once below the verification minimum. The orchestrator handles triage, missing views and stopping. After first arbitration, debate triggers only when the absolute difference between malicious support and highest benign support is strictly below 0.15. Share each other agent's own-cause score and passed citations as context. Each specialist may revise its own score once and cite only its own evidence. Re-verify every revision. If a changed score has no verified own-view citation, retain the first-round report. Recompute the verdict once with no second debate. Only the arbiter decides the disputed verdict. Log accepted/discarded revisions and enforce case-wide retry, time, turn and token limits.
4. **Arbitration.** Follow revised section 5.5. Agent weight is confidence x verification score x coverage, with zero weight for abstention. Each cause has one responsible specialist; its support is that specialist's weight x own score. Keep full precision. Overall evidence support K is the mean of verification score x coverage over four roles, with missing roles contributing zero and confidence excluded. Below K_min, return insufficient evidence. A malicious verdict requires support at least theta_high, every benign specialist assessed without abstention and with coverage at least kappa_min, every benign support below theta_benign, and the deterministic witness gate passing. If this gate fails, return benign when the strongest benign support reaches theta_benign and insufficient evidence otherwise. A missing benign assessment cannot clear that cause. Tune theta_high, theta_benign, kappa_min, K_min and visibility parameters on validation. The witness gate permits a qualified local monitor plus a neighbor or two qualified neighbors under policy v2. It uses corroborated window shortfalls and observable visibility proxies, documenting missing packet matching and monitor-channel measurements. This is the dataset-driven adaptation of section 5.6. Record uncertainty, rationale, disagreement and failure status. Implement section 5.9's mock ledger with versioned payment/reputation rules and wrongful losses scored against hidden truth. Abstention carries no penalty.
5. **Trace and evaluation interfaces.** Give the CLI a split, case or case list, method and versioned config. Write one durable record per case, method and repetition with run ID, references, agent/tool actions, verdict, confidence, status, elapsed time, call counts and token usage where available. Keep raw predictions separate from scored outputs. Resume interrupted runs by case key and retain failed attempts.

| Specialist | Candidate tool inputs to evaluate on development data | Question |
|---|---|---|
| Link | Watchdog-measured RSSI plus reported upstream/downstream RSSI samples | Could a weak radio link or limited overhearing explain the loss? |
| Congestion | Relay-reported queue occupancy and queue-drop percentage, watchdog forwarding delay | Is the congestion claim consistent with observed delay and loss? |
| Mobility | Advertised speed, circular heading changes, observed route-change count | Does movement make a route disruption plausible? Mobility is an explanation without a standalone truth label. |
| Witness | Local and neighboring overheard counts, report age and RSSI, upstream/downstream counters | Do distinct monitors corroborate a shortfall in this window, and how reliable are their observations? |

**First integration case.** In training window `MEDIUM_01210`, two neighbor reports show 73 received / 23 forwarded and 84 / 32. The relay reports mean queue occupancy of 97.6%. Demonstrate how each fact is cited and how the arbiter handles the congestion evidence. Use disagreements or an erroneous outcome in debugging. Never hard-code this case's verdict. Aggregate counts cannot identify the same missing packets across monitors or establish collision-free monitoring.

## Experiment protocol

| Experiment | Matched comparison | Priority and output |
|---|---|---|
| E1 | Full system vs B1 threshold watchdog, B2 random forest and B3 single Qwen call. | Run all three baselines on the same cases. Fit B2 on training data with missing-value handling. Tune thresholds on validation. |
| E2 | Mask 0%, 25% and 50% of evidence fields for every method. | Share seeded masks across methods and save mask manifests. |
| E3 | Remove each specialist individually. | Keep the revised assessment gate. A removed benign specialist leaves its cause unassessed and blocks malicious verdicts. Report coverage and missed detection alongside false accusations. |
| E4 | Disable the verifier and its correction loop. | Priority ablation. Specify neutral verification weights in this condition and hold remaining settings fixed. |
| E5 | Compare the asymmetric arbiter, majority vote and an LLM judge. | Hold own-cause reports and cases fixed. Define single-cause-support to vote conversion on development data before comparison. |
| E6 | Compare static vs adaptive workflow, rule-based vs LLM orchestration, and debate on vs off. | Isolate debate removal while retaining verification and arbitration. Report accuracy, calls and cost. |
| E7 | Compare Qwen3.5 9B and Gemma 4 12B. | Match inputs and configurations and record model-specific settings. |
| E8 | Break down completed comparisons by S1 normal, S2 congestion, S3 high mobility, S4 obstructed link, S5 sparse monitoring and S6 camouflaged attack. | Define scenario filters on training data, document coverage and report unsupported scenarios. Report the supplied easy, hard and held-out splits separately. |

Experiment IDs follow Table 8 of the revised Assignment 2 report. The slides combine several comparisons into six groups. E1 and E4 run first to cover the final brief's baseline and ablation requirements. Record completion or a documented scope change for each remaining proposal experiment.

The proposed stack is local Ollama, the Assignment 2 Qwen3.5 9B model, Python/Pydantic, LangGraph and scikit-learn. Gemma 4 12B is the proposed secondary model. Verify exact installed model tags, quantization, hardware and software versions during setup. Keep the underlying model, decoding settings, case order and available evidence matched between the single and collaborative agents. Log the difference in call budgets.

**Compute gate.** Time at least 10 fixed training windows per LLM configuration, including slow or missing-evidence cases. Osama forecasts wall time as cases × repetitions × measured time per case at the intended concurrency, summed over methods sharing the GPU. Reserve time for retries and reproduction. Pilot on 15–17 November and start frozen runs early if needed. Assignment 2 proposes five repetitions. Plan five repetitions for model configurations and report mean and standard deviation. If timing forces a reduction, Osama records the measured reason/deviation and applies it to the versioned experiment definition; the final brief requires at least three stochastic main runs. For genuinely deterministic methods, record settings and repeatability evidence. If capacity is tight, defer secondary-model and optional coordination runs first, with rationale/effect. These documented fallback choices need no Damjan approval. Record any remaining shortfall without silently changing core comparisons or violating course requirements; a changed core protocol requires its actual implementation/configuration/frozen manifests before execution. Temperature zero alone does not establish deterministic execution.

**Freeze and score.** Register model/config identifiers, feature list, thresholds, prompts, seeds, case manifests, metric rules and expected number of predictions before inspecting final scores. Reconcile each split × method × repetition against its manifest. Log post-freeze fixes with affected run IDs and rerun all affected comparisons consistently.

| Measure | Definition and accounting |
|---|---|
| Diagnosis quality | Truth has three rows. Show three prediction columns plus a failure column to reconcile every case. Compute per-class precision, recall, F1 and macro-F1 over the three labels. Failures count as missed predictions for their true class. State the zero-denominator convention. |
| False accusations and missed attacks | Publish benign→malicious / all true benign, with counts. Break true malicious cases into malicious, benign, insufficient and failed. This distinguishes a wrong benign verdict from an abstention. |
| Coverage and uncertainty | Decided = predicted benign or malicious. Divide decided, insufficient and failed counts separately by all assigned cases. Report accuracy on decided cases including any wrongly decided ground-truth-uncertain cases. Use N/A for zero decided cases. |
| Assignment 2 metrics | Report overall accuracy over all assigned cases, missed-detection rate (all true malicious cases without a malicious verdict / all true malicious cases), and wrongful reputation and payment loss for honest relays in separate units. Report selective accuracy at matched coverage where methods support a documented ranking. |
| Cost | Report per-case runtime including retries, agent/tool calls, tokens and estimated API cost if applicable. Identify hardware, concurrency and local execution. |
| Paired analysis | Compare methods on identical IDs. Report per-run variation and paired changes. Use Assignment 2's McNemar test for paired correctness at alpha 0.05. Use one paired observation per case per comparison and disclose multiple comparisons. |
| Error analysis | Break down by available detailed truth, evidence availability and supplied split. Trace a correct malicious case, a benign case and an incorrect or uncertain case. Link each claim to an observable value and saved run. |


## Training-only feature study (T25)

Added 15 November at the user's request, before T13. Damjan owns this E1/B2 development extension. Run three seeded stratified folds entirely within medium_train; the supplied six partitions remain intact. All imputers fit only the training portion of their fold. RF parameters are fixed to the T11 reference configuration; there is no new hyperparameter search. Because that configuration was previously selected on validation, this is exploratory analysis conditional on the reference settings, not nested model-selection evaluation. This run reads neither validation nor test cases.

Estimate mutual information per numeric feature and missing indicator on each fold's training portion, with integer/count fields marked discrete and continuous fields using the nearest-neighbor estimator. Report bits, random-seed sensitivity and a shuffled-label reference. Individual MI values overlap and must not be summed as joint information or interpreted as causal effects.

On the matching held-out fold, permute whole source-field groups together before imputation, including their missingness, with five seeded repeats. Retrain after removing each source-field group and several predeclared broad evidence bundles. Summary statistics and parent missing indicators follow their source field; paired baseline/removal cases and folds stay identical. This distinguishes a fixed model's dependence from evidence that remains necessary after retraining. Correlated sources can substitute for each other, so report both single-source and bundle removals. This is distinct from the later E2 missing-evidence mask comparison.

Save complete out-of-fold probabilities, class labels and fold memberships. Report macro-F1, accuracy, FAR, malicious recall, coverage and insufficient-evidence predictions. Measure mean predictive entropy in bits, probability assigned to the insufficient class, log loss and multiclass Brier loss. Entropy is model uncertainty from uncalibrated forest probabilities, not a proof of correct uncertainty or new ground-truth ambiguity. Negative importance and entropy reductions must be retained. Fold/repeat standard deviations are descriptive, not confidence intervals. Use results to propose a small feature shortlist for T13; retain the original T11 model/configuration and defer any replacement to an explicit validation comparison before freeze.

T25 completed on 15 November: 72 forests, 345 permutations and all 59 tests/checks passed. The training-CV baseline macro-F1 is 0.901847. Removing both queue fields loses 9.74 macro-F1 points and adds 0.176 entropy bits; removing all forwarding counters raises FAR from 4.34% to 13.00%. T13 must review the [findings and shortlist](FEATURE_IMPORTANCE.md) and explicitly retain or validate/prune features before freezing. This diagnostic did not change T11 or any agent evidence.

**User decision, 15 November:** retain the complete existing feature set (37 numeric features plus 13 training-fitted missing indicators). T25 remains diagnostic; no subset comparison or pruning is required. This supersedes the shortlist recommendation above. The user is considering skipping further T13 work, but has not yet cancelled it. If additional tuning is omitted, retain an explicit configuration/manifest freeze before any final test scoring and document which settings remain development defaults.

## RF regularization follow-up (T26)

Added Nov 15 at the user request. Retain all features. Compare a reference and one-parameter controls against 48 predeclared seeded parameter combinations from configs/rf_regularization.json. Vary tree count, depth, minimum leaf/split sizes, feature/row sampling and cost-complexity pruning. Fit only medium_train; select using medium_validation macro-F1 under the existing 5% FAR cap, then lower FAR, smaller accuracy gap, fewer trees and earlier index. Record train/validation accuracy, gap, all three-class quality metrics and failures. Fewer trees reduce ensemble size and may increase variance; depth/leaf/sampling/pruning regulate the individual trees. Preserve T11 and T25; save a separate model/config if selected. Repeated validation use is exploratory selection, not independent evidence of improved test generalization. Keep test partitions untouched and freeze before final scoring.

T26 completed Nov 15: all 66 settings measured and 62 tests passed. The macro-F1-selected candidate keeps 200 trees and increases minimum leaf size to 2 (validation F1 0.911633, accuracy 92.0%, FAR 12/501). The split-size-20 alternative has F1 0.910007, accuracy 92.0%, FAR 11/501 and a smaller 5.59-point accuracy gap. Tree-count-only reductions did not improve macro-F1. Review this [trade-off](RF_REGULARIZATION.md) when freezing the RF; the original model is preserved and no final test cases were scored.

## Submission checklist by rubric

| Rubric | Evidence required to close |
|---|---|
| Working pipeline · 30% | Installation and data instructions, real sample command, bounded failure tests, restartable evaluation and saved traces |
| Agentic design · 25% | Four role contracts, callable tools, verified citations, recorded conditional action and disagreement resolution |
| Evaluation · 25% | Frozen protocol, matched main runs and ablation, all-case accounting, machine-readable predictions and metrics, cost and error analysis |
| Report and demo · 20% | Research paper with abstract, introduction, literature comparison, method and Assignment 2 changes, evaluation, limitations and conclusion. Slides plus a working demo from evidence through decision, including uncertainty or failure. Include contributions, citations and course-policy AI disclosure. |

The release owner checks the repository or archive for prompts, configs, tool definitions, dependency versions, evaluator, example outputs and saved traces. Record the revision and clean-run commands in the README. Cite the supplied data and confirm distribution terms before including course files in a shared release.
