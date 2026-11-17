# Deterministic verification, arbitration and simulated ledger

Implements Assignment 2 sections 5.3–5.6 and 5.9 in `iov_diagnosis.decision` and `iov_diagnosis.ledger`. All numeric settings live in [configs/decision_policy.json](configs/decision_policy.json), which ships unset; `load_policy` refuses to run until every setting is chosen. Design choices embedded here are listed in [INHERITED_DESIGN.md](INHERITED_DESIGN.md).

## Report and citation interface

The `AgentReport` model validates one cause per dispatched role, score, confidence and coverage in [0, 1], a bounded citation list and a bounded rationale. Extra fields and multi-cause score vectors fail validation. Coverage is recomputed from the evidence tools; a mismatched claimed coverage receives zero verification weight and requests correction.

Citations carry field, value and supports, plus an optional stance (supports or opposes, default supports). A report with score at least 0.5 needs a passed supporting citation; a lower non-abstaining score needs a passed opposing citation. Otherwise the report is not counted as an assessment of its cause.

Scalar references use their source path. Series summaries append `#<statistic>` (for example `#mean`). Witness-derived shortfalls use the local or indexed neighbor prefix followed by `.observed_shortfall_fraction`. A neighbor report whose age is unknown or exceeds the window duration fails citation support.

## Verifier

For each citation the verifier checks existence in the citing role's own view, numeric agreement within `citation_tolerance`, and direction under the rule table (`DIRECTION_RULES`, `supports_cause`). References without a direction rule, and shared loss context, cannot verify. Verification is the passed fraction of citations. A report counts as assessed only with a verified citation consistent with its score side, matching coverage and no abstention. Below `verification_min`, or without a consistent verified citation, the verifier requests one correction.

The rule table is rendered into the specialist prompts (`citation_rules`) and the single-agent prompt (`domain_rules`) from the same policy the verifier uses, and the request schema limits citation fields to rule-bearing references (`eligible_citations`).

## Witness gate

`witness_gate` computes the proposal's direct-dropping-evidence check deterministically as a window-count proxy. A monitor qualifies when its observed shortfall reaches `witness_shortfall`, its measured RSSI reaches `weak_rssi_dbm` (a visibility proxy) and its observation is within the window. Duplicate monitor identities cannot inflate corroboration. A reliable low-shortfall observation blocks the gate. Qualifying shortfalls must lie within `witness_fraction_spread`. At least two qualifying monitors are required. Whether the local watchdog counts as one of them is the required setting `allow_local_monitor`.

Packet matching, monitor channel conditions and statistical independence are unavailable in the data; the gate output lists these limitations.

## Arbiter

Weight is confidence × verification × coverage; an abstaining role has zero weight. Each cause's support is its responsible role's weight × own score. K is the mean of verification × coverage over the four roles, with absent roles contributing zero; confidence is excluded.

1. If K < K_min, return insufficient evidence.
2. Return malicious only if malicious support ≥ theta_high, every benign role was assessed with coverage ≥ kappa_min, every benign support < theta_benign, and the witness gate passes.
3. Otherwise return benign if the highest benign support ≥ theta_benign.
4. Otherwise return insufficient evidence.

The arbiter requests a debate when |malicious support − highest benign support| < `debate_margin` (strict). The workflow in [ORCHESTRATION.md](ORCHESTRATION.md) acts on that request.

## Simulated ledger

`MockLedger` starts a relay at reputation 1 and balance 0. A malicious decision applies `ledger_reputation_penalty` (bounded by the remaining reputation) and withholds the supplied window reward. Benign and insufficient-evidence decisions impose no penalty and credit the reward; insufficient evidence requests re-diagnosis. A failed execution defers payment without punitive withholding. Rewards are caller-supplied simulated units. Identical event IDs are idempotent and conflicting retries fail. The evaluation-side `wrongful_loss` helper totals reputation loss and punitive withholding for honest cases, using ground truth supplied separately.

## Deterministic review

```powershell
.\.venv\Scripts\python.exe -m iov_diagnosis.review --split relay_train --case-id <CASE_ID> --reports <reports.json> --output artifacts/local/review.json
```

Reviews externally supplied reports against one case's evidence and returns verified reports, the decision and a simulated ledger event. Failed executions and mismatched case/split metadata are rejected. Unit tests in `tests/test_decision.py` cover the schema, verifier, gate, arbiter, worked example and ledger.
