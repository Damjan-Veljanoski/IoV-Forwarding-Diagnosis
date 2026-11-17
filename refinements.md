# Refinements

Every implementation choice or deviation from the final Assignment 2 proposal, with reasons, evidence and validation status. Entries A01–A18 describe the imported infrastructure; none has been validated in this repository. Add new entries for every development decision.

| ID | Date | Proposal | Implementation | Status |
|---|---|---|---|---|
| A01 | Nov 17 | Section 5.1 maps evidence categories to dataset fields after release. | An explicit 18-path allowlist assigns fields to the four roles (DATA_CONTRACT.md). | Inherited; not validated. |
| A02 | Nov 17 | Section 5.1 loss summary includes rate, timing and affected packets. | Only the observed shortfall from local window counts is available; timing and packet types are reported as unavailable. | Inherited; dataset limitation. |
| A03 | Nov 17 | Section 5.1 coverage is fields present over fields expected. | Coverage counts present substantive field occurrences; partially valid series count as present; shared loss context is excluded. | Inherited; not validated. |
| A04 | Nov 17 | Section 5.3 citations give field, value and supported cause. | Citations also carry a stance (supports or opposes); a lower non-abstaining score needs a verified opposing citation. | Inherited; not validated. |
| A05 | Nov 17 | Section 5.4 direction checks use a rule table. | A rule table names the rule-bearing references per role and their direction. Thresholds are unset. The request schema limits citation fields to those references. | Inherited; thresholds and table to be decided (T24). |
| A06 | Nov 17 | Section 5.4 re-queries an agent once, passing failure reasons. | One correction per role, with per-citation repair reasons rendered from the rule table. | Inherited; not validated. |
| A07 | Nov 17 | Section 5.6 direct dropping evidence: two independent monitors, adequate visibility, consistent missing packets and clean channels. | Window-count proxy: per-monitor shortfall, RSSI as visibility, report age, contradiction check and a spread bound. Packet matching and channel conditions are unavailable. Whether the local watchdog counts as a monitor is the required setting allow_local_monitor. | Inherited; settings unset. |
| A08 | Nov 17 | Section 5.5 thresholds are tuned on validation. | All decision thresholds ship unset. Which are tuned on validation, and how, must be declared before validation inference. | Pending T24/T25. |
| A09 | Nov 17 | Section 5.10 worked example rounds intermediate values. | Arithmetic keeps full precision and rounds only for display. | Inherited. |
| A10 | Nov 17 | Section 5.8 debate when the malicious and leading benign supports differ by less than 0.15. | Strict comparison; one round; a changed score without verified own-view evidence is discarded. | Inherited; proposal setting. |
| A11 | Nov 17 | Section 5.7 case-wide limits, values unspecified. | Call, turn, correction, debate, time and token limits in configs/orchestration.json. | Inherited; not validated. |
| A12 | Nov 17 | Section 8.2 B1 flags a relay when its drop rate exceeds a cutoff. | Exact rational comparison on local counts; an undefined ratio gives insufficient evidence; the cutoff is searched on validation under a false-accusation cap. | Inherited; fit pending. |
| A13 | Nov 17 | Section 8.2 B2 random forest on the same evidence. | Fixed numeric feature set with training-fitted imputation; reference parameters in configs/rf_regularization.json; no search grid supplied. | Inherited; fit pending. |
| A14 | Nov 17 | Section 8.2 B3 single LLM with the same evidence and model. | One call over the union of the four views, with the rule table rendered as thresholds; it decides its own verdict. | Inherited; not validated. |
| A15 | Nov 17 | Experiment E4 removes verification. | Verifier-off uses neutral citation weights, no correction and no passed-citation peer lists, and reuses the collaborative first round within the same batch. | Inherited; design choice. |
| A16 | Nov 17 | Section 5.9 mock ledger with unspecified update sizes. | Idempotent simulated ledger; the reputation penalty is a policy setting, unset. | Inherited; setting unset. |
| A17 | Nov 17 | Section 8.5 five runs per configuration. | The plan requires at least three stochastic repetitions on relay_test and one on each challenge set. | Inherited; revisit with the T12 forecast. |
| A18 | Nov 17 | Section 8.1 relay-grouped 70/15/15 split. | The study partitions in SPLIT_PROTOCOL.md: relay-grouped train/validation/test plus the three course challenge sets. | Fixed study design. |
