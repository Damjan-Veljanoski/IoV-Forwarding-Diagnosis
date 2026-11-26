# Collaborative Multi-Agent Forwarding Diagnosis in Crowdsourced IoV Networks

**COSC 630/788 — Advanced Computer Networks (Track 1: Collaborative Diagnosis Agents)**  
**Team:** Osama Hussein (`100069874`), Damjan Veljanoski (`100070132`), Mohammad Mohammad (`100069919`)

This standalone submission package contains the complete implementation, configurations, prompt definitions, unit test suite, interactive web demonstration, pre-test freeze manifests, saved machine-readable sealed test results, publication tables, figures, and worked case traces for our Track 1 collaborative IoV forwarding-diagnosis system.

Four strictly role-isolated `Qwen/Qwen3.5-9B` `bf16` LoRA specialists (**link**, **congestion**, **mobility**, **witness**) each inspect only their own allowlisted slice of the 18-path observable evidence contract, output calibrated 6-way diagnostic posteriors plus `1e-6` provenance-verified numeric citations, and feed a calibration-fitted multinomial logistic arbiter with a validation-selected false-accusation cutoff (`FAR <= 5%`). The system (`Multi-Agent (MA)`) is compared on matched unseen relays against a deterministic watchdog threshold (`B1`), plain and hardened 220-feature Random Forests (`B2-Plain`, `B2-Strong`), and a symmetrically calibrated single-agent LLM (`B3`), evaluated once across all four sealed test partitions (`6,110` total test inferences, `0` execution failures).

---

## 1. Archive Structure

```text
IoV_Forwarding_Diagnosis_Submission/
├── README.md                          # This guide
├── REPRODUCIBILITY.md                 # Hardware, software, freeze hashes & GPU run commands
├── DATA_CONTRACT.md                   # 18-path observable-only evidence allowlist & provenance spec
├── SPLIT_PROTOCOL.md                  # Relay-grouped partition governance & freeze rules
├── requirements.txt                   # Exact 60-package Python 3.11 dependency lockfile
├── iov_diagnosis/                     # Core library (evidence tools, verifier, workflow, MockLedger, B1/B2, scoring)
├── demo/                              # Interactive web demo (Replay, Stories, Explore, Live/Custom Window sandbox)
├── configs/                           # Active JSON configurations (evidence contract, labels, S1-S6 scenarios, rules)
├── prompts/                           # Base prompt templates + README documenting exact fine-tuned LoRA prompts
├── examples/
│   └── synthetic_sample_cases.json    # 6 clearly badged synthetic IoV windows (zero restricted course data)
├── scripts/                           # Clean pipeline, baseline, results-generation, demo & portable Slurm scripts
├── tests/                             # Complete unit test suite (180 tests + synthetic fixtures)
└── results/
    ├── freeze/                        # Pre-test cryptographic freeze manifests & locked validation thresholds
    ├── calibration/                   # 142/35 relay split manifest, 3-seed model hashes, Cal_R summaries & validation outputs
    ├── split_audit/                   # SHA-256 partition materialization audit for all 6 dataset splits
    ├── sealed_test/                   # Machine-readable sealed test reports, per-window predictions, E2 masking, E4 traces & verdicts
    ├── ablations/                     # Machine-readable E6 Round-2 debate-off ablation summary
    ├── tables/                        # All 13 publication tables (Markdown + CSV), incl. per-class P/R/F1 & decided-case coverage
    ├── figures/                       # All 5 publication figures (300-DPI PNG + vector PDF)
    ├── worked_traces.md & .json       # 5 pre-registered worked case traces with telemetry, citations & ledger impact
    └── reproducibility/               # Machine-readable hardware, software & Slurm job ledger
```

---

## 2. Installation (CPU Tests, Verification, Sample Diagnosis & Offline Demo)

Requires **Python 3.11+**.

### Windows (PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
```

### Linux / macOS
```bash
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

*(Full GPU LoRA training and live model inference additionally require PyTorch with CUDA 12.6, `transformers==5.24.1`, `peft==0.22.0`, and `accelerate==1.16.0`; see [REPRODUCIBILITY.md](REPRODUCIBILITY.md).)*

---

## 3. Course Dataset Placement (Excluded From Archive)

Per course redistribution policy, the supplied monitoring dataset (`Monitoring-Dataset 2.zip` / `relay-split-v1.zip`) is **not** redistributed inside this archive.

- All saved sealed results, tables, figures, worked traces, `E4` citation logs, unit tests, and synthetic quickstart commands work **without** the dataset archive.
- To run full dataset evaluation, real-case demo bundles, or end-to-end training, place the materialized relay-grouped archive at:
  ```text
  artifacts/local/relay-data-v1/relay-split-v1.zip
  ```
  Or materialize it from the raw course archive via:
  ```bash
  python scripts/materialize_relay_split.py --source <path/to/Monitoring-Dataset 2.zip>
  ```
  All six partition SHA-256 and ordered case-ID digests are verified against [results/split_audit/materialization_audit.json](results/split_audit/materialization_audit.json) and [results/freeze/freeze_manifest.json](results/freeze/freeze_manifest.json).

---

## 4. Verified Quickstart Commands (No GPU or Course Dataset Required)

Run all four commands from the extracted archive root (use `.\.venv\Scripts\python.exe` on Windows or `.venv/bin/python` on Linux/macOS):

### A. Run a Sample Diagnosis (Observable Contract, 4 Role Views, `1e-6` Citation & Tamper Guard, `B1`, `MockLedger`)
```bash
python scripts/run_sample_diagnosis.py --output artifacts/local/sample_diagnosis_output.json
```
Runs in `< 0.5 s` on 6 clearly badged synthetic IoV windows ([examples/synthetic_sample_cases.json](examples/synthetic_sample_cases.json)) and writes a complete traceable JSON record containing `case_id`, `predicted_diagnosis`, `confidence_or_uncertainty`, `evidence_references`, `brief_justification`, `agent_disagreement`, `execution_status`, `runtime_s`, `agent_and_tool_actions`, and `mock_ledger_event`. *(With the course archive placed locally, pass `--archive artifacts/local/relay-data-v1/relay-split-v1.zip --split relay_test --case-id MEDIUM_03328`.)*

### B. Launch the Interactive Web Demo (Synthetic Quickstart — Zero Course Data Required)
```bash
python scripts/run_sample_diagnosis.py --make-demo-bundle artifacts/local/demo_bundle/synthetic_quickstart
python scripts/run_demo.py --bundle artifacts/local/demo_bundle/synthetic_quickstart/bundle \
  --archive artifacts/local/demo_bundle/synthetic_quickstart/synthetic_archive.zip
```
Opens `http://127.0.0.1:8000/` with **Replay** (animated telemetry schematic, 4 isolated specialists -> Logistic Arbiter gauge -> Model Verdict & toggleable True Label), **Stories** (6-scene animated walkthrough, `E2` evidence masking, `E3` role removal, `E5` arbiter swap, live `1e-6` citation tamper check), and **Explore**. *(With real sealed test bundles exported via `scripts/export_demo_bundle.py`, launch `python scripts/run_demo.py --bundle-dir artifacts/local/demo_bundle/seed_41`.)*

### C. Run the Complete Unit Test Suite (`180` Tests)
```bash
python -m unittest discover -s tests -v
```
Tests the 18-path observable allowlist, label-exclusion guard, missingness handling, `1e-6` citation verifier, bounded multi-round workflow/correction/debate rollback (`iov_diagnosis/workflow.py`), pre-test freeze guard, `B1`/`B2` baselines, `MockLedger`, and demo engine/HTTP API (`178` pass + `2` archive-only tests cleanly skipped without `relay-split-v1.zip`; `180/180` pass with the archive).

### D. Reproduce All 13 Publication Tables Byte-for-Byte + Figures 1–4
```bash
# Exact SHA-256 reproduction of all 13 Markdown + 13 CSV tables (~2 s, CPU-only, archive-free)
python scripts/generate_results.py --tables-only --output-dir artifacts/local/repro_results

# Reproduce all 13 tables + 300-DPI Figures 1-4 (~6 s, CPU-only, archive-free)
python scripts/generate_results.py --output-dir artifacts/local/repro_results
```
*(With the course archive and fitted seed-41 models present locally, the same command also regenerates Figure 5 continuous FAR-vs-Recall operating curves and full raw-telemetry worked traces.)*

---

## 5. Saved Traces & Machine-Readable Results (Review Without Rerunning GPUs)

Every headline metric, per-class precision/recall/F1, decided-case coverage, confusion matrix, ablation, statistical interval, and case study can be audited directly from saved files inside `results/`:

- **13 Publication Tables (Markdown + CSV):** [results/tables/](results/tables/)
  - `table1_main_relay_test` — Sealed unseen-relay main test (`relay_test`, `n=1,370`, 3 seeds `41/42/43`, CIs, Holm-McNemar `p`, `MockLedger` loss)
  - `table2a_all_splits_seed41` — All 5 partitions reported separately (`relay_validation` + all 4 sealed test splits)
  - `table2b_preregistered_verdicts` — Exact pre-registered 3-tier verdicts (`Not_supported` on pooled OOD+ID test)
  - `table2c_per_class_metrics_and_coverage` — Per-class Precision, Recall, and F1 (`benign`, `insufficient_evidence`, `malicious`) + Substantive Coverage, Abstention, Decided-Case Accuracy, and Execution Failures across all 4 sealed test splits
  - `table3a_confusion_matrices_seed41` — Full 3x3+Failure confusion matrices across all 4 sealed test splits
  - `table3b_detailed_behavior_breakdown` — Error breakdown across all 6 generator behaviors
  - `table4_e2_masking` — `E2` paired evidence masking (`0%`, `25%`, `50%` across 12 causal units)
  - `table5a_e3_role_removal` — `E3` individual specialist removal across all 4 test splits
  - `table5b_e4_provenance_citations` — `E4` exact `1e-6` own-view provenance checks (`1,796/1,800 = 99.78%`)
  - `table5c_e5_arbiter_ablation` — `E5` learned logistic arbiter vs. equal-mean, majority vote, and unlearned veto
  - `table6_e8_scenarios_s1_s6` — `E8` scenario stress breakdown (`S1`–`S6`)
  - `table7a_compute_cost` — Runtime, calls, prompt tokens, and GPU-hour accounting
  - `table7b_matched_recall_fa_relay_test` — Benign false-accusation rates at matched attack recall levels
- **5 Publication Figures (300-DPI PNG + Vector PDF):** [results/figures/](results/figures/)
- **5 Deterministic Worked Case Traces (`MEDIUM_03328`, `MEDIUM_06409`, `MEDIUM_08681`, `MEDIUM_03607`, `MEDIUM_05206`):** [results/worked_traces.md](results/worked_traces.md) & [results/worked_traces.json](results/worked_traces.json) (selected deterministically by pre-result rules in [configs/demo_case_rules.json](configs/demo_case_rules.json))
- **Raw Sealed Test Reports, Predictions & `E4` Citation Logs:** [results/sealed_test/](results/sealed_test/) (includes `1,800` raw generated JSON citation records under `seed_41/eval_*/infer/*/gen_check.jsonl` and unified verdicts in `final_verdicts/final_verdicts_e5_e8.json`)
- **Round-2 Debate Ablation (`E6`):** [results/ablations/e6_round2_debate_summary.json](results/ablations/e6_round2_debate_summary.json) (`26` repaired / `26` spoiled, `ΔF1 = +0.0001 [-0.0050, +0.0052]`, motivating single-round pruning)

### Internal identifiers in saved results and code

Tables, figures and the demo use display names. The saved JSON/JSONL results, and the code that reads or writes them, keep the original method keys so every file stays byte-identical to the frozen, hash-verified runs:

| Key in saved results | Display name |
|---|---|
| `T41_MA_R1` | Multi-Agent (MA), learned logistic arbiter over 4 specialists |
| `T41_B3_recalibrated` | Single-Agent (B3), recalibrated on Cal_R |
| `T41_B3_raw` | Single-Agent before recalibration (reference only) |
| `B2_RF_strong_142` / `B2_RF_142` / `B2_RF_summary_matched_142` | B2-Strong / B2-Plain / B2-Summary random forests |
| `B1_threshold` | B1 watchdog threshold rule |

Run IDs and `task` fields in saved records also begin with a short internal stage code (a capital T followed by two digits). These are provenance labels from the original runs, not separate methods, and are left unchanged for the same reason.

---

## 6. Hardware, Model Requirements & Estimated Runtimes

| Workload | Hardware Used / Required | Model / Stack | Measured Runtime |
|---|---|---|---|
| Unit tests (`180` tests) + sample diagnosis | Any laptop CPU (8 GB RAM) | Python 3.11 + `requirements.txt` | ~15–60 s |
| Table + Figure 1–4 reproduction (`generate_results.py`) | Any laptop CPU (8 GB RAM) | Pure CPU (NumPy/Matplotlib) | ~6 s |
| Offline interactive web demo (`demo/`) | Any laptop CPU + modern browser | Pure Python HTTP + JS/SVG | `< 5 ms`/req |
| Stage 1 LoRA Training (`MA`, 4 specialists, 1 seed) | `2x NVIDIA H100 NVL` (96 GB VRAM), 128 GB RAM | `Qwen/Qwen3.5-9B` (`bf16`, LoRA `r=16, α=32`) | ~2h 35m (`4.78` GPU-h) |
| Stage 1 LoRA Training (`B3` single-agent, 1 seed) | `1x NVIDIA H100 NVL` (96 GB VRAM), 64 GB RAM | `Qwen/Qwen3.5-9B` (`bf16`, LoRA `r=16, α=32`) | ~3h 26m (`3.43` GPU-h) |
| Stage 2 CPU Arbiters & `B2-Strong` (4,000 trees) | Multi-core CPU (16 cores) | `scikit-learn 1.9.1` | ~40 s per seed |
| Validation Threshold Selection (`relay_validation`, 1 seed) | `2x NVIDIA H100 NVL` | 5 frozen LoRA adapters | ~21 min per seed |
| Complete Sealed Test Suite (all 4 splits, 3 seeds + `E2/E5/E8`) | `2x NVIDIA H100 NVL` (`Slurm Job 1036`) | 15 frozen LoRA adapters (3 seeds) | **2h 08m 36s** (`0.187 s`/win `MA`) |
| Optional Live GPU Demo Server (`live_gpu_server.py`) | `1x NVIDIA H100 NVL` (~20 GiB VRAM) | Base `Qwen3.5-9B` + 5 seed-41 adapters | `0.26–0.29 s`/win (`~5 s` live text gen) |

**API Cost:** `$0` (100% open-weight local/institutional GPU inference; zero paid cloud APIs and zero credentials).

---

## 7. Known Limitations

1. **OOD calibration drift under strict role isolation:** `Multi-Agent (MA)` achieves the highest Macro-F1 on both in-distribution unseen-relay splits (`relay_test` `0.9407 ± 0.0033` vs. `B2-Strong` `0.9303`; `easy_test` `0.9233` vs. `0.8948`) and holds the lowest benign false-accusation rate on `case_heldout_test` (`13.19%` vs. `18.72%`) and under `E2` 50% masking (`8.39%` vs. `13.89%`). However, isolated specialists suffer calibration drift under severe OOD shift (`hard_stress_test`, `case_heldout_test`), where joint-context Random Forests (`B2-Strong`) outperform on OOD Macro-F1, yielding an honest **`Not_supported`** verdict on our pre-registered pooled superiority test.
2. **Scope of `E4` `1e-6` provenance verification:** `E4` (`1,796/1,800 = 99.78%`) verifies exact numeric copying from each role's own `CITABLE_EXACT` view without cross-view leakage or hallucination; because verdicts use token-0 log-probabilities and rationales use role-scoped templates, `E4` measures provenance fidelity rather than unconstrained free-form causal reasoning.
3. **Dataset schema boundaries:** The supplied dataset contains no ground-truth mobility-degradation class and omits packet-level timestamps and affected packet identities.
4. **Simulated ledger & weight hosting:** Downstream reputation/payment harm is evaluated in a deterministic Python `MockLedger` (`iov_diagnosis/ledger.py`), and the 15 fine-tuned `bf16` LoRA adapters (~30.1 GiB across 3 seeds) remain on institutional GPU storage indexed by exact SHA-256 digests in `results/calibration/seed_{41,42,43}/frozen_candidate_manifest.json`.
5. **Optional cross-family comparison (`E7`):** Evaluating a second LLM family (`Gemma 4 12B`) was treated as optional and left outside the frozen compute budget.

See [REPRODUCIBILITY.md](REPRODUCIBILITY.md) for complete hardware/software records and end-to-end Slurm commands.
