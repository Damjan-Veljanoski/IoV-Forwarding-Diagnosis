# Final Assignment 2 reconciliation

The project follows [the report revised 29 October 2026](Assignment%202/Assignment2_Report_Full.pdf) and [the final presentation](Assignment%202/IoV_Forwarding_Diagnosis.pptx). This page records how the final revision's design is implemented.

## Design differences and implementation impact

| Area | Previous version | Final version | Adaptation |
|---|---|---|---|
| Shared loss context, sections 4 and 5.1 | Each specialist received its own evidence slice | Every specialist also receives the same short loss summary | Implemented in all four evidence tools. The observed shortfall has source references. Loss timing and affected packet types are unavailable in the supplied counts. |
| Specialist responsibility, section 5.2 | Each agent scored all four causes | Each agent scores its own cause. Witness owns malicious | Tools now declare their assigned cause. Each report scores one cause. |
| Output schema, section 5.3 | A scores object with four cause values | A cause string and one score, with confidence, coverage, citations, abstain and rationale | Implemented in the report schema. |
| Verifier existence, section 5.4 | A citation had to exist in the record | It must exist in the citing specialist's own evidence view | Role boundaries remain enforced by the tools. The verifier rejects cross-role citations and checks values and direction. Shared loss context alone cannot establish a cause. |
| Cause support, section 5.5 | A normalized weighted average across agents' scores for a cause | Each cause gets its responsible agent's own score multiplied by that agent's weight | Replaced the planned average with S(h) = confidence x verification x coverage x own score. Implemented in the arbiter. |
| Accusation gate, section 5.5 | High malicious support, low benign scores and direct dropping evidence | Adds a requirement that every benign cause was assessed without abstention and with coverage at least kappa_min | Implemented in the arbiter. Missing benign evidence cannot be treated as ruling that cause out. |
| Evidence support K, section 5.5 | Mean verification x coverage across agents | Same formula, with an explicit explanation that confidence is excluded | Retained the formula and made the instruction explicit. |
| Coverage, section 5.1 | Defined briefly as the fraction of expected evidence present | Adds a concrete 2/3 example and distinguishes per-agent kappa from case support K | Tools now expose present, expected and fraction alongside partial counts. Valid partially populated series count as present. Shared loss context is excluded. |
| Witness gate, section 5.6 | Direct-evidence conditions were described | Explicitly requires deterministic computation from witness evidence | The witness gate computes it from available observations. Missing packet matching and monitor-channel measurements remain documented dataset limitations. |
| Debate trigger, sections 5.7–5.8 | The two highest fused scores being close | The absolute difference between malicious support and highest benign support is strictly below 0.15 | Implemented in the workflow. A tie between benign causes alone does not trigger debate. |
| Debate exchange, new section 5.8 | One review round with short peer summaries | Share only own-cause scores and passed citations. Each specialist revises its own score once | Implemented in the workflow. Other reports supply context and do not grant permission to cite other specialists' fields. |
| Revision safeguard, section 5.8 | Revised reports were verified again | Discard a changed score with no verified own-view evidence and retain the first-round report | Implemented as a rollback check in the workflow. No second debate round is permitted. |
| E6, section 8.4 | Static/adaptive and rule-based/LLM orchestration comparisons | Adds a separate with/without debate comparison | Debate-off is part of E6. Report experiment IDs remain E1–E8, now in Table 8. |
| Worked example, section 5.10 | Qualitative congestion example | Adds Table 4 with confidence, verification, coverage, weight and discounted cause support | The arbiter reproduces the formula at full precision. The values are illustrative and supply no empirical result. |
| Motivation, section 3 | Harm to wrongly penalized relays | Adds the resulting reduction in voluntary relaying and network connectivity | Part of the final-report requirement. |
| Document structure | Ledger 5.8, worked example 5.9, experiments Table 7 | Debate 5.8, ledger 5.9, worked example 5.10, experiments Table 8 | |
| Presentation | Fourteen slides, general score description | Fifteen slides. Slide 6 adds common context and own-cause scoring. New slide 8 explains weights, cause support and K | |

The final report also adds an explicit implementation commitment using Python, LangGraph and local models. The software stack already followed that commitment. Bibliographic entries, baselines B1–B3, six scenario definitions, main metrics, five-run proposal and McNemar significance level retain the same design. Text wrapping and pagination account for many extracted line differences.

## Exact decision contract

For role i, weight is confidence x verification x coverage. An abstaining role has zero weight. Each cause's support is its responsible role's weight x own score. Overall evidence support K is the average of verification x coverage over the four roles, with missing roles contributing zero.

If K is below K_min, return insufficient evidence. Otherwise malicious requires support at least theta_high, every benign role assessed with coverage at least kappa_min, each benign support below theta_benign, and the deterministic witness gate. If the accusation conditions fail and the leading benign support reaches theta_benign, return benign. Otherwise return insufficient evidence.

The final report's formal rule permits a supported benign decision even when the accusation gate fails. Implement the numbered decision rule in section 5.5 when interpreting the following prose about malicious-leaning cases.

The debate comparison is abs(S(malicious) - max(S(link), S(congestion), S(mobility))) < 0.15. Re-verify revisions, preserve own-view evidence access and retain the first-round report when a score change lacks verified support.

## Dataset limitations

The common summary can show the observed window-level shortfall. It cannot supply packet identities, packet-type losses or within-window loss times. Two distinct monitor IDs do not prove statistical independence or clean monitor channels. State these limitations in the final report and validate any operational proxy on development data.

The worked example in section 5.10 rounds intermediate values. With confidence 0.75, verification 1, coverage 0.90 and own score 0.85, exact congestion support is **0.57375**; the report shows approximately 0.58. Exact example supports are link 0.08, congestion 0.57375, mobility 0.07035 and malicious 0.06, with K = 0.73625. Use measured predictions, not the illustration, when presenting the implemented system.
