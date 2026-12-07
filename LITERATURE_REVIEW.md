# Literature review: closing the gap to B2

**Status: preliminary.** Use it to find candidates. Check each central claim against the paper's methods and limitations before it enters the final report.

Written 19 November 2026. This review supports development: it records no design decision and changes no configuration, prompt or script. Sources were found by web search on 19 Nov 2026. For LS-LLaMA, QA-LoRA, Huertas, CAAFE, IDS-Agent, the NIDS stress test and Shu & Krunz, the abstract or listing page was fetched and the stated claims checked against it. The other entries rest on search-result summaries of their arXiv, proceedings or journal pages. No full text was read, numbers were not re-derived, and preprints and the one blog are marked. Every "for us" line is a hypothesis to test under a declared procedure. None is a result.

## Where we stand (scopes kept separate)

| Scope | Measured | Source |
|---|---|---|
| relay_validation (1,322) | B2 0.9235; collaborative 0.610 (development policy), G1 replay 0.647. Collaborative right where B2 is wrong: 30 cases. Per-case oracle of the two: 0.957 (not achievable). Validation-informed. | PROJECT_LOG 19 Nov (T29) |
| relay_train check half (300) | C0 (B2, fit half) 0.9275. Zero-shot collaborative 0.5621 at the candidate policy; ft1 collaborative 0.4074; ft1 single agent 0.5736 (zero-shot 0.4741). Rule bound under the candidate gate 0.9325. | artifacts/dev/ft1/eval_report_matched.json, rule_bound_check300.json |
| relay_train fit half (3,061, relay-grouped OOF) | B2 0.8976. Rule bound 0.9377 with the gate, 0.9608 without. Learned per-role proxies under the arbiter 0.65–0.66. | artifacts/dev/ft_audit/design_audit.json, rule_bound_fit.json |
| Pipeline checks | Tiny-set overfit: 34/54 decisions memorised; opposes 0/18. Served GGUF vs pre-export model: 65/108 agree. T34 (decision-weighted loss) is pending. | artifacts/dev/ft_audit/ |

The project log records ft1 as a failed training run: the decision token was under-trained, served decisions differed from the trained model, and role targets were ambiguous. It is not evidence that fine-tuning hurts collaboration. The guiding question for each route below is **what information or inductive bias it gives the system that B2 lacks**. Without that, the best credible outcome is parity, because the current agents are right where B2 is wrong in only 30 of 1,322 validation cases.

---

## 1. The decision is not learned, even on 54 examples

**Literature.**
- Li et al., *Label Supervised LLaMA Finetuning* (arXiv 2310.01208, 2023). They argue that instruction-style generative tuning may underperform on classification, where the label space is small and exact label prediction matters. Their method projects final-layer representations into the label space and trains with cross-entropy (LoRA). It reports beating LLMs ten times larger and BERT/RoBERTa-Large on text classification. [arXiv](https://arxiv.org/abs/2310.01208)
- Lin et al., *Rho-1: Not All Tokens Are What You Need* (arXiv 2404.07965, 2024). Pre-training that keeps only high-value tokens in the loss beats uniform next-token loss on math benchmarks at a fraction of the tokens. The general lesson is that uniform per-token loss spreads gradient over tokens that carry little signal. [arXiv](https://arxiv.org/abs/2404.07965)

**For us (hypotheses).**
- Our decision is one digit after `"score": 0.`, inside 67–277 templated tokens. Under mean per-token loss its weight is about 0.4% (PROJECT_LOG T32). Weight is not the same as share of the learning signal, for two reasons:
  - Once the format tokens are learned they contribute little error. In the T33 overfit run, the remaining loss was mostly the decision digit.
  - Adam rescales updates by gradient magnitude.

  So "the digit is starved of signal" is a hypothesis. The measured fact is narrower: the digit was not memorised (opposes 0/18 on trained examples). Neither paper studies this case. They are analogies: LS-LLaMA argues for supervising the label directly, and Rho-1 shows that the choice of tokens in the loss matters.
- T34 tests the cheapest fix (a decision-digit loss term).
- Untested alternatives:
  - put the decision first in the output and keep the target short;
  - score the decision from a label-space head, or from the restricted next-token distribution over the allowed score tokens, instead of a sampled digit.
- Any of these changes the inference output format, so each needs a new protocol (AGENTS.md, "Changes during execution").

## 2. The served model is not the trained model (65/108)

**Literature.**
- Xu et al., *QA-LoRA* (arXiv 2309.14717, 2023). It attributes the problem to mismatched degrees of freedom between quantisation and adaptation. Its group-wise design lets the fine-tuned model merge into a quantised model "without loss of accuracy", which ordinary LoRA on a quantised base does not guarantee. [arXiv](https://arxiv.org/abs/2309.14717)
- A practitioner benchmark (blog, not peer-reviewed) reports accuracy loss when a QLoRA adapter is merged and the model re-quantised. It recommends merging into the base dequantised to the training compute dtype. [Kaitchup](https://kaitchup.substack.com/p/dont-merge-your-lora-adapter-into)

**For us.**
- The 65/108 mismatch is measured; its cause is not isolated. Three candidates remain:
  - merging an NF4-trained adapter into bf16;
  - Q4_K_M quantisation;
  - differences between inference engines (llama.cpp kernels and numerics vs Hugging Face).

  QA-LoRA motivates the investigation but does not diagnose our pipeline. ft1 decision probabilities were near 0.5, so any numerical perturbation could flip them.
- Two checks come before any ft2:
  - a staged comparison (adapter on NF4 → merged bf16 in Hugging Face → unquantised GGUF → Q4_K_M GGUF) on the same 108 prompts, so that merge, quantisation and engine differences are separated;
  - a test of serving the adapter unmerged, if the serving stack supports it (to be checked, not assumed).
- Widening the decision margin (section 1) reduces sensitivity to export either way.

## 3. Role targets are ambiguous from the role's own view

Measured in T33:
- rule-outcome-only predictors must err on link 188/503 and witness 230/503;
- out-of-fold proxies reach balanced accuracy 0.585 (link) and 0.669 (witness);
- the minority targets are rare: link supports 65/503, witness opposes 80/503.

**Literature.**
- Ratner et al., *Snorkel* (VLDB 2017/18; arXiv 1711.10160). Snorkel learns the accuracies and correlations of noisy labelling sources without ground truth and trains on the resulting probabilistic labels, not hard ones. [arXiv](https://arxiv.org/abs/1711.10160)
- Hsieh et al., *Distilling Step-by-Step* (Findings of ACL 2023; arXiv 2305.02301). Teacher rationales used as extra multi-task supervision let small models match or beat larger ones with less labelled data. [arXiv](https://arxiv.org/abs/2305.02301)

**For us.**
- With cross-entropy on targets that the input cannot determine, the minimiser is the conditional target distribution, and the argmax falls on the locally most frequent target.
  - Witness: abstain is the overall majority of the ft1 targets (241/503), so hedging to abstain fits that argument.
  - Link: the majority is opposes (298/503), yet ft1 still predicted abstain on most link probes. Ambiguity therefore does not explain link (artifacts/dev/ft_audit/ft1_target_consistency.json).
  - T33 (c) also found that the adapter under-performs the proxies, and the overfit check missed opposes 0/18 on examples it was trained on. Under-training (section 1) is at least as likely a cause.
- Options:
  - soft targets, such as each role's out-of-fold proxy probability, in the spirit of Snorkel and distillation;
  - supervising only the final verdict through the arbiter;
  - reweighting the minority targets.
- Ceiling to keep in view: proxies trained on these targets reach only 0.65–0.66 under the current arbiter (fit half), well below B2's 0.8976 on the same folds. Section 4 is why.

## 4. LLMs vs trees on numeric evidence, and agents that call learned tools

**Literature.**
- Grinsztajn, Oyallon & Varoquaux (NeurIPS 2022; arXiv 2207.08815). Across 45 datasets, tree ensembles stay state of the art on medium-sized tabular data (about 10K samples). Neural networks struggle with uninformative features and irregular target functions. [arXiv](https://arxiv.org/abs/2207.08815)
- Hegselmann et al., *TabLLM* (AISTATS 2023). Serialising rows to text and fine-tuning an LLM helps in the very-few-shot regime. Huertas (arXiv 2411.04324, preprint) reports that a properly configured LightGBM is competitive beyond about 8 shots, at a fraction of the runtime. [TabLLM](https://arxiv.org/abs/2210.10723), [Huertas](https://arxiv.org/abs/2411.04324)
- Atif & Ali, *A Three-Axis Stress Test of LLM vs Classical ML for Network Intrusion Detection under Distribution Shift and Adversarial Evasion* (arXiv 2609.13511, preprint). XGBoost and a LoRA-tuned RoBERTa are statistically tied on the same dataset.
  - Under cross-dataset shift, XGBoost wins by 15 F1 points.
  - Under adversarial evasion, RoBERTa-LoRA wins by about 17 F1 points.

  [arXiv](https://arxiv.org/abs/2609.13511)
- Hollmann et al., *TabPFN* (Nature 637, 2025). A tabular foundation model pre-trained on synthetic tasks outperforms tuned gradient-boosting ensembles on datasets up to 10,000 samples in seconds. [PubMed](https://pubmed.ncbi.nlm.nih.gov/39780007/)
- Li et al., *IDS-Agent* (NeurIPS 2024 workshop). An LLM agent calls ML classifiers as tools, then aggregates their outputs and explains them for IoT intrusion detection. It reports detection F1 0.97 (ACI-IoT) and 0.75 (CIC-IoT). [Proceedings](https://mlanthology.org/neuripsw/2024/li2024neuripsw-idsagent)
- Hollmann, Müller & Hutter, *CAAFE* (NeurIPS 2023). An LLM proposes features with code and explanations, and a downstream model keeps only validated ones. It improved 11 of 14 datasets, and mean ROC AUC across the 14 rose from 0.798 to 0.822. [arXiv](https://arxiv.org/abs/2305.03403)
- Wolpert, *Stacked Generalization* (Neural Networks 5, 1992); Verma, Barrejón & Nalisnick, *Learning to Defer to Multiple Experts* (arXiv 2210.16955). These cover combining a learned meta-model or a deferral rule over base predictors. [Stacking DOI](https://doi.org/10.1016/S0893-6080(05)80023-1), [L2D](https://arxiv.org/abs/2210.16955)

**For us.**
- Our evidence is numeric series summaries and counts from about 6,000 relay_train windows, which is the regime where trees (and TabPFN) are strongest. The benchmark advantage of trees is empirical, not a ceiling, and these papers do not test a 9B LLM on our data. Our proxies (0.65) vs B2 (0.90) are not a clean comparison of learning ability: the proxies see one role's view and predict role targets through the arbiter, while B2 sees every field and predicts the final label.
- The proxies see only their own role's view, while B2 sees all fields jointly, so the split into evidence views may be costing discrimination as well (hypothesis).
- Routes that give the agents B2-level discrimination:
  - an IDS-Agent-style learned evidence tool;
  - a stronger learner (e.g. TabPFN) on the same allowlist.

  Whether they can exceed B2 is untested; parity is the outcome to plan against. Under the spec, B3 must get the same tool. The instructor's approval of learned signals is verbal only (PROJECT_LOG T29).
- T30's stacker learned from about 240 labelled windows per fold, against about 3,150 for B2. Too little data is one possible reason it failed; it is not established. Stacking or deferral needs either very few free parameters or agent outputs on far more relay_train windows.

## 5. When does collaboration beat a single strong agent?

**Literature.**
- Wang et al., *Rethinking the Bounds of LLM Reasoning: Are Multi-Agent Discussions the Key?* (ACL 2024). A single LLM with a strong prompt nearly matches the best multi-agent discussion. Discussion helps mainly without demonstrations. Recurring errors are judge mistakes and the spread of wrong answers. [arXiv](https://arxiv.org/abs/2402.18272)
- Choi, Zhu & Li, *Debate or Vote* (NeurIPS 2025; arXiv 2508.17536). Majority voting explains most multi-agent debate gains. They prove debate alone induces a martingale over beliefs, so it does not raise expected correctness without interventions biased toward correction. [arXiv](https://arxiv.org/abs/2508.17536)
- Cemri et al., *Why Do Multi-Agent LLM Systems Fail?* (NeurIPS 2025; arXiv 2503.13657). Their 14 failure modes, from 1,600+ traces, mostly come from system design (verification, termination, ignoring other agents' input), not model limits alone. [arXiv](https://arxiv.org/abs/2503.13657)

**For us.**
- ft1's collapse fits a system-design failure: congestion abstained on 47/50 blackhole windows, leaving benign causes unassessed, so the arbiter returned insufficient evidence on 40/50 even though the gate passed 50/50.
- An arbiter that needs every benign role to report is fragile to a single abstaining specialist. Treating role outputs as calibrated probabilities to aggregate (section 6) is the design the voting literature favours.
- Debate rounds should not be expected to add accuracy by themselves.

## 6. Meeting a fixed false-accusation cap

**Literature.**
- Geifman & El-Yaniv, *Selective Classification for Deep Neural Networks* (NeurIPS 2017). A rejection threshold on a confidence score is chosen so that the test risk stays at or below a target with probability 1−δ, while coverage is maximised. [arXiv](https://arxiv.org/abs/1705.08500)
- Angelopoulos et al., *Conformal Risk Control* (ICLR 2024; arXiv 2208.02814). A threshold is chosen on a calibration set so that the expected value of any bounded monotone loss stays at or below α. The guarantee holds in expectation, tight up to O(1/n). [arXiv](https://arxiv.org/abs/2208.02814)
- Xiong et al., *Can LLMs Express Their Uncertainty?* (ICLR 2024; arXiv 2306.13063). Verbalised confidences are overconfident, cluster at multiples of 5, and mostly lie between 80% and 100%. Consistency-based and white-box scores do better. [arXiv](https://arxiv.org/abs/2306.13063)
- Kadavath et al., *Language Models (Mostly) Know What They Know* (arXiv 2207.05221, 2022). Token probabilities over answer options are well calibrated in a multiple-choice format, and the format matters. [arXiv](https://arxiv.org/abs/2207.05221)

**For us.**
- Specialists emit a verbalised score with one digit of resolution, which is the poorly calibrated kind of signal Xiong et al. describe. Scores taken from the token distribution over the allowed answers would be continuous, which a threshold or stacker needs. They are inputs to calibrate, not trustworthy confidences in themselves.
- The benign FAR cap (5%, fixed) is a risk-control target. Choosing an accusation threshold by a declared selective-classification or conformal-risk-control procedure fits the existing "declare before validation" rule. The guarantee is in expectation (CRC) or with probability 1−δ (Geifman and El-Yaniv), not per window, so report it as such. Two further conditions apply:
  - The controlled risk must match the cap's definition: accusations among benign windows. That means calibrating on benign windows only, which is class-conditional.
  - Both methods assume exchangeable calibration data. Windows from the same relay are correlated, so calibrate at relay level or with a grouped variant. Otherwise the stated guarantee does not hold.
- Accusations of uncertain-labelled windows fall outside the benign cap and still need separate reporting.

## 7. Domain: telling partial dropping from channel loss

**Literature.**
- Shu & Krunz (ACM WiSec 2012, pp. 87–98). When malicious drops occur at about the same rate as channel errors, detectors based on loss rate cannot reach satisfactory accuracy. They propose detecting from the **correlation between lost packets** instead. [Arizona](https://experts.arizona.edu/en/publications/detection-of-malicious-packet-dropping-in-wireless-ad-hoc-network/)
- van der Heijden, Lukaseder & Kargl, *VeReMi* (2018). They caution against using a single simulated dataset as the sole basis for evaluating ML detectors, and note that attacker prevalence there is not generalisable. [arXiv](https://arxiv.org/abs/1804.06701)

**For us.**
- This matches our measurement: shortfall distributions overlap (relay_train medians 0.54 selective forwarding vs 0.39 link degradation; best single-feature AUC 0.76), and RSSI marks link trouble without measuring the amount of loss (T29 RSSI audit).
- The loss-correlation signal itself is unavailable here: DATA_CONTRACT.md says loss timing within the window and affected packet identities are unavailable.
- The nearest observable analogue is **behaviour across windows**. Ledger history and willingness samples are observable but excluded (DATA_CONTRACT.md). Persistent excess loss by one relay across windows is the cross-window counterpart of correlated drops.
- Adding them would give information beyond the current B2 features. The contract requires a matched baseline update, though, so B2 would gain too, and the gap may not close.
- If a relay's behaviour is fixed across windows, a history feature can act as a relay-identity proxy. Any such feature needs relay-grouped evaluation and a check that it is not built from the audit join keys.
- The VeReMi caution applies to the challenge-set write-up.

---

## Candidate experiments, ranked by credible gap closed per GPU-hour before the ~30 Nov freeze

Each needs a declaration before measurement, relay_train for design, and the per-class reporting in AGENTS.md. Rankings are judgement, not results.

| # | Route | What B2 lacks that it adds | Cost | Main risk |
|---|---|---|---|---|
| 1 | **Confidence-gated deferral**: B2 decides unless its class probability margin is low, and then the collaborative verdict (including abstention) decides. One or two thresholds, designed on the check-300 traces. | Agent abstention on uncertain windows where B2 is unsure. The validation per-case oracle shows headroom of 0.957, but only 30 complementary cases. | CPU, existing traces | See the requirements below the table. |
| 2 | **Probability-scored specialists**: read decision probabilities over the allowed score tokens instead of a sampled digit, then set accusation thresholds by a declared risk-control procedure. | Continuous, better-calibrated agent signals; FAR controlled by construction | About 1 h for 300 windows if the serving stack exposes token probabilities (check first) | Changes the inference output, so it needs a new protocol. No new information by itself. |
| 3 | **Learned evidence tool** (tuned GBDT or TabPFN on the same allowlist) cited by the specialists; B3 gets the same tool | B2-level discrimination inside the agent path | CPU fit plus 1 LLM pass | Parity is the likely ceiling. The tool may simply beat B2 on its own, which is a baseline finding, not agent value. Instructor approval is verbal. |
| 4 | **ft2 with pipeline fixes**: decision first, a label-space or weighted decision loss, soft targets, unmerged serving or a staged fidelity check | Better use of what the views already contain | 3 h training, plus export and evaluation per attempt | T33 proxies (0.65) and the tabular literature suggest a low ceiling under the current split into views and arbiter. Wait for T34. |
| 5 | **Cross-window evidence** (ledger history) and LLM-proposed features (CAAFE-style) | New information | Contract change plus baseline refit | B2 receives it too under the contract, so the gap may not move. |

**Requirements for row 1** before it can be credited to the agents:
- **Comparator.** Compare against B2 alone with a margin-based abstention threshold and no agents (like T30's C1); otherwise an abstention gain is credited to the agents.
- **Prior attempts.** It differs from the T29 overrides (0.855–0.920 on validation) because it defers only on B2's low margin rather than on any agent stance. It differs from T30's C2 because it has one or two thresholds, not a learned selector.
- **Sample.** Thresholds designed and measured on the same 300 windows are in-sample. Use relay-grouped cross-fitting or a declared split.
- **Spec.** B3 needs the matched variant: B2 deferring to the single agent.
- **Deferral rule.** Prefer a fixed margin threshold over a learned rule for when to defer. A learned rule has more parameters, and T30's learned layer failed with about 240 labelled windows per fold. Lack of data is a possible explanation for that failure, not an established one.

**Reading.** The ranking reflects cost and evidence quality, not a verdict against fine-tuning.
- Row 1 comes first because it is cheap and needs no GPU. The literature does not promise it will work, and T30's hybrid was negative, so it has to show something new.
- Row 4 waits on T34 and export debugging; it is not rejected. If T34 passes, that justifies further investigation, not an immediate full ft2.
- Keep export debugging separate from deciding whether a hybrid works.

None of this is established for our data until declared and measured.
