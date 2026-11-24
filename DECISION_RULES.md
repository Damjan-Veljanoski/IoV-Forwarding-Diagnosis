# Deterministic diagnosis and mock ledger

T08 implements final Assignment 2 sections 5.3–5.6 and 5.9. The policy in configs/decision_policy.json contains **provisional development defaults**. The direction thresholds, accusation thresholds, coverage minimum, evidence minimum and witness parameters await validation tuning and T13 freeze.

## Report and citation interface

The shared AgentReport Pydantic model in iov_diagnosis.decision validates one cause per dispatched role, scores/confidence/coverage in [0,1], a bounded citation list and a bounded rationale. Extra fields and the old scores vector fail validation. Coverage is recomputed from the tools. A mismatched claimed coverage receives zero verification weight and requests correction.

Citations use field, value and supports. The optional stance field defaults to supports and can be opposes. This extension represents counter-evidence for a low own-cause score. A report with score at least 0.5 needs a passed supporting citation. A lower score needs a passed opposing citation. The 0.5 interpretation is a documented development convention. It prevents an agent's low-cause conclusion from being mistaken for absence of an assessment.

Scalar references use their original source path. Series summaries append #mean or #observed_total_heading_change_deg. Witness-derived shortfalls use the local or indexed neighbor prefix followed by .observed_shortfall_fraction. A source-window age greater than its duration is stale for neighbor citation support. A missing neighbor age also fails that support check.

Verification checks existence in the role's own view, numeric agreement at absolute tolerance 1e-6 and the configured direction rule. Unsupported paths and shared loss context alone fail direction. Wrong units fail value matching. Verification is the passed fraction of citations. A report needs verified evidence consistent with its score, matching coverage and no abstention to count as assessed. Empty, malformed or unsupported reports contribute zero and remain visible in the trace.

Initial direction rules use mean RSSI for link, queue mean/drop percentage or forwarding delay for congestion, route changes/speed/observed heading change for mobility, and observed shortfall for witness. Thresholds only establish whether a citation fits the claimed interpretation. They do not alone establish a diagnosis.

## Witness gate and arbiter

The witness gate is explicitly named window_count_proxy. Policy version 2 permits a qualified local watchdog plus a qualified neighbor, or two distinct qualified neighbors. Local counts must define a ratio and local measured mean RSSI must pass the visibility cutoff. Direct local observations belong to the current validated window. Neighbors additionally require fresh reported age. Duplicate neighbor identities cannot inflate corroboration. Reliable low-shortfall observations from any source, including local, block the gate. Qualifying shortfall fractions must fit the configured spread, with 1e-12 tolerance at equality. The trace includes source type, age basis and source references.

The local monitor has no explicit ID, so its distinction from neighbors is assumed from the separate direct-observation and other-watchdog source types. This assumption is recorded in gate output. [refinements.md](refinements.md) tracks this adaptation and the training-only before/after comparison.

Packet matching, channel cleanliness and statistical independence are unavailable in the supplied observations. The gate records these limitations. RSSI is a visibility proxy. This is the implementation adaptation recorded in PLAN.md and requires robustness evaluation before empirical claims about accusation performance.

Weights are confidence x verification x coverage. Each cause's support is its responsible role's weight x own score. K is the mean verification x coverage across all four roles, with absent or unassessed roles contributing zero. Confidence is excluded from K. A malicious decision requires the configured score threshold, every benign role assessed with coverage at least kappa_min, every benign score below theta_benign, and a passing witness gate. A supported benign cause can produce benign when accusation conditions fail. Otherwise the result is insufficient evidence.

**No-shortfall rule (T28, 24 November): tested, then withdrawn the same day on the user's instruction. It is not in the code.** The active policy is version 2 and `iov_diagnosis/decision.py` is identical to `main`. The implementation is kept as [T28_no_shortfall.patch](artifacts/openrouter/T28_no_shortfall.patch) with its tests in [T28_test_no_shortfall.py](artifacts/openrouter/T28_test_no_shortfall.py). As tested, before the rules above, the arbiter returns benign when at least one monitor has a defined observed shortfall fraction and every defined one is below `no_shortfall_below` (0.2). The monitors are the local watchdog and each neighbour report, as listed in the gate's `monitor_checks`, regardless of RSSI or report age, so any observer of a shortfall keeps the original rules in force. A value at the limit counts as a shortfall (1e-12 tolerance). With no defined shortfall the rule does not apply. The decision records `no_shortfall` (applied, limit, largest observed value), lists no dominant benign cause and requests no debate. A policy without the key keeps the earlier behaviour. This departs from the proposal's decision rule, which has no benign outcome for a relay with no loss to explain; see refinement R46.

The arbiter reports a debate request for an absolute malicious-versus-leading-benign gap strictly below 0.15, with 1e-12 equality tolerance. T09 will implement the bounded correction/debate loop. T08 only returns its request and the citation checks.

## Simulated ledger

MockLedger in iov_diagnosis.ledger starts a relay at reputation 1 and balance 0. The provisional malicious penalty is 0.1 reputation, bounded by the remaining reputation. A malicious decision withholds the supplied window reward. Benign and insufficient-evidence decisions impose no penalty and credit that supplied reward. Insufficient evidence requests re-diagnosis. Failed execution defers payment and requests re-diagnosis without recording a punitive withholding.

Rewards are supplied by the caller in simulated units. No actual earnings are inferred from hidden packet counts or existing payment status. The CLI uses one simulated unit by default. Decimal arithmetic preserves balances. Repeated identical event IDs return the original event. Conflicting retries fail. A lock serializes concurrent application, and returned events are copies. State persists for the lifetime of the ledger instance. Common-run checkpointing remains T10.

The evaluation-side wrongful_loss helper takes ground truth separately and totals reputation loss and punitive payment withholding for honest cases. It rejects duplicate events and unknown scoring labels. It excludes deferred payment following execution failure from punitive loss.

## Controlled integration example

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.review --case-id MEDIUM_01210 --reports artifacts/decision/controlled_reports.json --output artifacts/decision/MEDIUM_01210_review.json
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

[The reports](artifacts/decision/controlled_reports.json) are controlled fixtures generated from training observations, explicitly labeled with origin controlled_fixture_no_LLM_inference. [The resulting review](artifacts/decision/MEDIUM_01210_review.json) includes citation checks, cause support, witness limitations and a simulated ledger event. It demonstrates deterministic integration. Model-generated reports and real-model behavior await T05/T07.
