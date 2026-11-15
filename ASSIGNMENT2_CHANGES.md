# Final Assignment 2 reconciliation

Completed under T23 on 14 November 2026. The project now uses [the report revised 29 October 2026](Assignment%202/Assignment2_Report_Full.pdf) and [the final presentation](Assignment%202/IoV_Forwarding_Diagnosis.pptx). The report grew from 17 to 19 PDF pages and the presentation from 14 to 15 slides.

## Design differences and implementation impact

| Area | Previous version | Final version | Adaptation |
|---|---|---|---|
| Shared loss context, sections 4 and 5.1 | Each specialist received its own evidence slice | Every specialist also receives the same short loss summary | Implemented in all four evidence tools. The observed shortfall has source references. Loss timing and affected packet types are unavailable in the supplied counts. |
| Specialist responsibility, section 5.2 | Each agent scored all four causes | Each agent scores its own cause. Witness owns malicious | Tools now declare their assigned cause. T07 must enforce one cause per report. |
| Output schema, section 5.3 | A scores object with four cause values | A cause string and one score, with confidence, coverage, citations, abstain and rationale | Updated PLAN.md, T05/T07 requirements and contributor instructions. No specialist LLM reports had been implemented before this revision. |
| Verifier existence, section 5.4 | A citation had to exist in the record | It must exist in the citing specialist's own evidence view | Role boundaries remain enforced by the tools. T08 must reject cross-role citations and check units, values and direction. Shared loss context alone cannot establish a cause. |
| Cause support, section 5.5 | A normalized weighted average across agents' scores for a cause | Each cause gets its responsible agent's own score multiplied by that agent's weight | Replaced the planned average with S(h) = confidence x verification x coverage x own score. T08 now implements this rule with development defaults. |
| Accusation gate, section 5.5 | High malicious support, low benign scores and direct dropping evidence | Adds a requirement that every benign cause was assessed without abstention and with coverage at least kappa_min | Updated T08 and validation settings. Missing benign evidence cannot be treated as ruling that cause out. |
| Evidence support K, section 5.5 | Mean verification x coverage across agents | Same formula, with an explicit explanation that confidence is excluded | Retained the formula and made the instruction explicit. |
| Coverage, section 5.1 | Defined briefly as the fraction of expected evidence present | Adds a concrete 2/3 example and distinguishes per-agent kappa from case support K | Tools now expose present, expected and fraction alongside partial counts. Valid partially populated series count as present. Shared loss context is excluded. |
| Witness gate, section 5.6 | Direct-evidence conditions were described | Explicitly requires deterministic computation from witness evidence | T08 will calculate it using available observations. Missing packet matching and monitor-channel measurements remain documented dataset limitations. |
| Debate trigger, sections 5.7–5.8 | The two highest fused scores being close | The absolute difference between malicious support and highest benign support is strictly below 0.15 | Updated T09. A tie between benign causes alone does not trigger debate. |
| Debate exchange, new section 5.8 | One review round with short peer summaries | Share only own-cause scores and passed citations. Each specialist revises its own score once | Updated T09. Other reports supply context and do not grant permission to cite other specialists' fields. |
| Revision safeguard, section 5.8 | Revised reports were verified again | Discard a changed score with no verified own-view evidence and retain the first-round report | Added an explicit rollback acceptance check to T09. No second debate round is permitted. |
| E6, section 8.4 | Static/adaptive and rule-based/LLM orchestration comparisons | Adds a separate with/without debate comparison | Added debate-off to E6 and T16. Report experiment IDs remain E1–E8, now in Table 8. |
| Worked example, section 5.10 | Qualitative congestion example | Adds Table 4 with confidence, verification, coverage, weight and discounted cause support | T08 should reproduce the formula at full precision. The values are illustrative and supply no empirical result. |
| Motivation, section 3 | Harm to wrongly penalized relays | Adds the resulting reduction in voluntary relaying and network connectivity | Added to the final-report writing requirement under T20. |
| Document structure | Ledger 5.8, worked example 5.9, experiments Table 7 | Debate 5.8, ledger 5.9, worked example 5.10, experiments Table 8 | Updated current planning references. Historical log entries retain their original source context. |
| Presentation | Fourteen slides, general score description | Fifteen slides. Slide 6 adds common context and own-cause scoring. New slide 8 explains weights, cause support and K | Replaced the deck with the supplied bytes. Later slides shift by one. The tools slide also removes the earlier model-size explanatory text. |

The final report also adds an explicit implementation commitment using Python, LangGraph and local models. The software stack already followed that commitment. Bibliographic entries, baselines B1–B3, six scenario definitions, main metrics, five-run proposal and McNemar significance level retain the same design. Text wrapping and pagination account for many extracted line differences.

## Exact decision contract for the remaining implementation

For role i, weight is confidence x verification x coverage. An abstaining role has zero weight. Each cause's support is its responsible role's weight x own score. Overall evidence support K is the average of verification x coverage over the four roles, with missing roles contributing zero.

If K is below K_min, return insufficient evidence. Otherwise malicious requires support at least theta_high, every benign role assessed with coverage at least kappa_min, each benign support below theta_benign, and the deterministic witness gate. If the accusation conditions fail and the leading benign support reaches theta_benign, return benign. Otherwise return insufficient evidence.

The final report's formal rule permits a supported benign decision even when the accusation gate fails. Implement the numbered decision rule in section 5.5 when interpreting the following prose about malicious-leaning cases.

The debate comparison is abs(S(malicious) - max(S(link), S(congestion), S(mobility))) < 0.15. Re-verify revisions, preserve own-view evidence access and retain the first-round report when a score change lacks verified support. These are T07–T09 requirements, with their task statuses still reflecting actual implementation progress.

## Dataset adaptations and preserved work

The supplied six partitions remain authoritative under the user's instruction. The revised source still proposes a relay-grouped 70/15/15 split, so that discrepancy is recorded as a final-project adaptation. Identifiers remain excluded from predictive features.

The common summary can show observed window-level shortfall. It cannot supply packet identities, packet-type losses or within-window loss times. Two distinct monitor IDs do not prove statistical independence or clean monitor channels. Keep those limitations in the final report and validate any operational proxy on development data.

T02's Python setup, T03's source counts and label mapping, T04's loader and role views, and T06's threshold rule/scorer remain applicable. T04 was extended for common context and explicit coverage. Current audit/sample/verification outputs were regenerated. T06's fixed 0.75 threshold was rerun on medium validation to check that the updated tools preserve the same decisions and quality metrics. This recheck is recorded separately from the original validation run.

One arithmetic detail in the new illustration deserves care. With confidence 0.75, verification 1, coverage 0.90 and own score 0.85, exact congestion support is **0.57375**. The report shows approximately 0.58 after using its rounded weight. The implementation plan retains full precision and rounds only for display. Exact example support values are link 0.08, congestion 0.57375, mobility 0.07035 and malicious 0.06, with K = 0.73625.

The illustrative 40% loss example also assumes a watchdog cutoff below 40%. The actual validation-selected B1 cutoff is 75%, so the implemented baseline would classify a 40% shortfall as benign. Use measured predictions when presenting the implemented system.

## Source and verification records

[Source hashes](artifacts/source_revision/assignment2_sources.json) identify both supplied replacements and the old Git revision from which previous sources can be recovered. [Pre-revision evidence verification](artifacts/source_revision/prior_evidence/evidence_verification_v1.json) preserve the earlier evidence boundary. [Reconciliation verification](artifacts/source_revision/verification.json) records the current checks and unaffected baseline decisions.

Subsequent implementation adaptations, including the T24 local-plus-neighbor witness refinement, are tracked in [refinements.md](refinements.md).
