# Implementation and evaluation plan

**Research question.** Does collaboration reduce false accusations while preserving attack detection and useful coverage at a feasible cost per relay window? A system that abstains on every case could avoid all false accusations, so report coverage and malicious recall alongside the false-accusation rate.

The governing design is the Assignment 2 report revised 29 October 2026 and its final deck; [ASSIGNMENT2_CHANGES.md](ASSIGNMENT2_CHANGES.md) records how it is implemented. [SPLIT_PROTOCOL.md](SPLIT_PROTOCOL.md) governs data membership. [refinements.md](refinements.md) registers every implementation choice or deviation, and [INHERITED_DESIGN.md](INHERITED_DESIGN.md) lists the unvalidated choices embedded in the infrastructure.

## Data contract

| Study file inside the archive | Windows | Purpose |
|---|---:|---|
| `relay_train_sft.jsonl` | 6,308 | Develop tools and prompts, design rules, fit supervised baselines |
| `relay_validation_sft.jsonl` | 1,322 | Declared configuration selection and validation |
| `relay_test_sft.jsonl` | 1,370 | Frozen main comparison |
| `easy_test_sft.jsonl` | 500 | Separate easy-condition evaluation |
| `hard_stress_test_sft.jsonl` | 1,000 | Separate stress evaluation |
| `case_heldout_test_sft.jsonl` | 500 | Separate evaluation on held-out scenario types |

Use case IDs only to join traces and scores. Each row embeds telemetry as JSON in the user message; model inputs are built from explicitly selected observations ([DATA_CONTRACT.md](DATA_CONTRACT.md)). The scorer reads `ground_truth.true_behavior` after prediction. A supervised baseline may use training targets for fitting. Identifiers, generator fields, hidden truth and reference assistant messages are excluded from predictors and evidence tools.

| Three-way target | Values of `true_behavior` |
|---|---|
| Benign | `honest_normal`, `honest_link_degradation`, `honest_congestion_full_queue` |
| Malicious | `malicious_blackhole`, `malicious_selective_forwarding` |
| Insufficient evidence | `uncertain_needs_more_evidence` |

## Components

1. **Loader and evidence tools** ([DATA_CONTRACT.md](DATA_CONTRACT.md)): typed, provenance-carrying role views with explicit missingness and coverage.
2. **Specialists** ([MODEL_ADAPTER.md](MODEL_ADAPTER.md), [SPECIALISTS.md](SPECIALISTS.md)): one cause each from their own view plus the shared loss summary, in the section 5.3 schema.
3. **Verification and coordination** ([DECISION_RULES.md](DECISION_RULES.md), [ORCHESTRATION.md](ORCHESTRATION.md)): own-view existence, value and direction checks; one correction; one strict-margin debate with re-verified revisions and rollback; case-wide limits.
4. **Arbitration** ([DECISION_RULES.md](DECISION_RULES.md)): section 5.5 weights, cause support, K and the asymmetric rule; the section 5.6 witness gate as a window-count proxy; the section 5.9 simulated ledger.
5. **Batch, scoring and freeze** ([BATCH_RUNNER.md](BATCH_RUNNER.md), [EXPERIMENT_PROTOCOL.md](EXPERIMENT_PROTOCOL.md)): durable per-case records, matched repetitions, separate scoring and a frozen-protocol gate for tests.

| Specialist | Evidence | Question |
|---|---|---|
| Link | Watchdog-measured RSSI and reported upstream/downstream RSSI | Could a weak radio link or limited overhearing explain the loss? |
| Congestion | Relay-reported queue occupancy and queue-drop percentage; watchdog forwarding delay | Is the congestion claim consistent with observed delay and loss? |
| Mobility | Advertised speed and heading; observed route-change count | Does movement make a route disruption plausible? |
| Witness | Local and neighbor overheard counts, report age and RSSI; upstream/downstream counters | Do distinct monitors corroborate a shortfall in this window, and how reliable are they? |

## Development

Develop the candidate on relay_train (T24). Declare acceptance criteria before each comparison, keep cases and execution settings matched between variants, and report attack recall, false accusations, insufficient-evidence outcomes, macro-F1, citation correctness, appropriate abstention and cost; never accept a change only because a score rises. Before requesting relay_validation, commit the candidate and declare the validation selection procedure (T25).

## Experiment protocol

| Experiment | Matched comparison | Notes |
|---|---|---|
| E1 | Full system vs B1 threshold watchdog, B2 random forest and B3 single LLM call | Same cases for all; fit B2 on training data; tune thresholds on validation. |
| E2 | Mask 0%, 25% and 50% of evidence fields for every method | Shared seeded masks; save mask manifests. |
| E3 | Remove each specialist individually | A removed benign specialist leaves its cause unassessed and blocks malicious verdicts. |
| E4 | Disable the verifier and its correction loop | Priority ablation; neutral verification weights. |
| E5 | Asymmetric arbiter vs majority vote vs LLM judge | Same own-cause reports and cases. |
| E6 | Static vs adaptive workflow, rule-based vs LLM orchestration, debate on vs off | Isolate debate removal while keeping verification and arbitration. |
| E7 | Qwen3.5 9B vs Gemma 4 12B | Matched inputs and configurations. |
| E8 | Breakdown by the proposal's scenarios S1–S6 | Define scenario filters on training data; report the challenge sets separately. |

E1 and E4 run first to cover the brief's baseline and ablation requirements. Record completion or a documented scope change for each remaining experiment.

The stack is local Ollama, Qwen3.5 9B, Python with Pydantic, LangGraph and scikit-learn. Verify exact model tags, quantization, hardware and software versions. Keep the model, decoding settings, case order and available evidence matched between the single and collaborative agents, and log the difference in call budgets.

**Compute gate (T12).** Time at least ten fixed relay_train windows per LLM configuration, including slow and missing-evidence cases. Forecast wall time as cases × repetitions × measured time per case at the intended concurrency, summed over methods sharing the GPU, with allowances for retries and reproduction. The proposal plans five repetitions; the brief requires at least three stochastic main runs. Record any reduction and its measured reason in the versioned plan. Temperature zero alone does not establish deterministic execution.

**Freeze and score.** Register model and config identifiers, features, thresholds, prompts, seeds, case manifests, metric rules and expected prediction counts before inspecting final scores. Reconcile each split × method × repetition against its manifest. Log any post-freeze fix with affected run IDs and rerun affected comparisons consistently.

| Measure | Definition |
|---|---|
| Diagnosis quality | Three truth rows; three prediction columns plus failure. Per-class precision, recall, F1 and macro-F1; failures count as misses for their true class. |
| False accusations and missed attacks | Benign→malicious over all true benign, with counts. True malicious cases split into malicious, benign, insufficient and failed. |
| Coverage and uncertainty | Decided = benign or malicious. Decided, insufficient and failed counts each over all assigned cases; accuracy on decided cases. |
| Assignment 2 metrics | Overall accuracy, missed-detection rate, and wrongful reputation and payment loss for honest relays in separate units. |
| Cost | Per-case runtime including retries, agent and tool calls, tokens; hardware and concurrency. |
| Paired analysis | Identical IDs; per-run variation and paired changes; McNemar at alpha 0.05 with one paired observation per case; disclose multiple comparisons. |
| Error analysis | Breakdown by detailed truth, evidence availability and partition; trace a correct malicious case, a benign case and an incorrect or uncertain case. |

## Submission checklist by rubric

| Rubric | Evidence required |
|---|---|
| Working pipeline · 30% | Installation and data instructions, real sample command, bounded failure tests, restartable evaluation, saved traces |
| Agentic design · 25% | Four role contracts, callable tools, verified citations, recorded conditional action and disagreement resolution |
| Evaluation · 25% | Frozen protocol, matched main runs and ablation, all-case accounting, machine-readable predictions and metrics, cost and error analysis |
| Report and demo · 20% | Paper with abstract, introduction, literature comparison, method and Assignment 2 changes, evaluation, limitations and conclusion; slides; a working demo from evidence to decision including uncertainty or failure; contributions, citations and AI disclosure |

Record the revision and clean-run commands in the README. Confirm distribution terms before including course files in a shared release.
