# Reproducibility Package (`T18`)

This document specifies exact revisions, hardware and software environments, data integrity checks, verified commands, fresh-checkout reproduction steps, distribution terms, and limitations for the frozen `T41` collaborative IoV forwarding-diagnosis study (branch `osama`).

## 1. Frozen Revisions & Run Ledger

| Milestone | Git Commit | Slurm Job ID(s) | Artifact Location |
|---|---|---|---|
| `T41` candidate, `142/35` manifest & views | `4e1c999` | — | `artifacts/dev/t41_final_142_35/split_manifest.json` |
| `B2_RF_strong` + 3-seed protocol & 3-tier rules | `040797c`, `853b24d` | `984`, `985`, `1012`–`1015` | `configs/experiment_plan_relay.json`, `artifacts/dev/t41_final_142_35/seed_{41,42,43}/` |
| Validation Pass 2 (`relay_validation`, 3 seeds) | `f561e6e` | `1022`, `1023`, `1024` | `artifacts/dev/t41_final_142_35/seed_{41,42,43}/val_pass2/` |
| **`T13` Final Freeze (locked before any test access)** | **`c6fc435`** | — | `artifacts/freeze/t13_freeze_manifest.json`, `freeze_seed_{41,42,43}.json` |
| Pre-result deterministic demo/worked-trace rules | `2585cde` | — | `configs/demo_case_rules.json` |
| **`T14/T15/T16` Sealed Frozen Test Suite** | **`1efe2c6`** | **`1036`** (`02:08:36`, `0:0`) | `artifacts/test_frozen/` |
| **`T17` Publication Tables, Figures & Worked Traces** | **`df676c5`** | — | `artifacts/results_t17/` |

Machine-readable environment & run ledger: [artifacts/reproducibility/environment_and_hardware.json](artifacts/reproducibility/environment_and_hardware.json).

---

## 2. Verified Hardware & Software Environments

### A. GPU Training & Sealed Test Cluster (Slurm `gpu-student`)
- **Node:** `256` CPU cores, `515,615 MiB` RAM, `4x NVIDIA H100 NVL` (`95,830 MiB` VRAM each)
- **Job Allocation:** `2x H100 NVL`, `16` CPUs, `128 GiB` RAM (`1x H100 NVL` for single-agent training)
- **OS / Python:** `Linux-5.15.0-191-generic-x86_64-with-glibc2.35`, Python `3.11.18`
- **GPU & ML Packages:** `torch==2.14.1+cu126` (CUDA `12.6`), `transformers==5.24.1`, `peft==0.22.0`, `accelerate==1.16.0`, `scikit-learn==1.9.1`, `numpy==2.4.6`, `scipy==1.17.1`, `joblib==1.6.0`, `pydantic==2.14.3`
- **Base Model:** `Qwen/Qwen3.5-9B` (`bfloat16`, LoRA `r=16, alpha=32, dropout=0.05`)

### B. Local Analysis & Verification Workstation
- **Hardware:** `8` logical CPU cores (`AMD64`), `NVIDIA GeForce RTX 3090` (`24,576 MiB`, driver `621.14`, used only for early Ollama smoke/pilot runs)
- **OS / Python:** `Windows-10-10.0.26200-SP0`, Python `3.11.9`
- **Exact Lockfile:** [requirements.txt](requirements.txt) (60 pinned packages including `matplotlib==3.11.2`, `pandas==3.1.1`, `scikit-learn==1.9.1`, `scipy==1.17.1`, `numpy==2.4.6`, `joblib==1.6.0`, `pydantic==2.14.3`, `langgraph==1.2.21`, `statsmodels==0.15.0`)

---

## 3. Clean-Run Verification Commands

### Step 1: Fresh Checkout & Environment Setup (Windows PowerShell)
```powershell
git clone --branch osama --single-branch <REPO_URL> IoV-Repro
cd IoV-Repro
.\scripts\setup.ps1
```
*(Or on Linux/macOS: `python3.11 -m venv .venv && .venv/bin/pip install -r requirements.txt`.)*

### Step 2: Run the Full Unit Test Suite (No GPU or Data Archive Required)
```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### Step 3: Reproduce All 12 Final Tables From a Fresh Checkout (No Data Archive Required)
```powershell
.\.venv\Scripts\python.exe scripts/t17_generate_results.py --tables-only --output-dir artifacts/local/repro_t17
```
This deterministically regenerates `table1_main_relay_test.{md,csv}` through `table7b_matched_recall_fa_relay_test.{md,csv}` from the committed sealed test artifacts (`artifacts/test_frozen/`, `artifacts/dev/t41_final_142_35/`). Every reproduced Markdown and CSV table matches `artifacts/results_t17/tables/` **byte-for-byte** (verified in `artifacts/reproducibility/fresh_checkout_verification.json`).

Running without `--tables-only` also regenerates Figures 1–4 (`fig1`–`fig4`) archive-free:
```powershell
.\.venv\Scripts\python.exe scripts/t17_generate_results.py --output-dir artifacts/local/repro_t17
```

### Step 4: Reproduce Worked Traces & Figure 5 (Requires Course Archive)
Place the course-supplied `relay-split-v1.zip` at `artifacts/local/relay-data-v1/relay-split-v1.zip`. Verify all 6 partition member SHA-256 digests against `artifacts/freeze/t13_freeze_manifest.json` before running:
```powershell
.\.venv\Scripts\python.exe scripts/t17_generate_results.py --output-dir artifacts/local/repro_t17
```
*(Figure 5 additionally requires the fitted seed-41 models & `probs.jsonl` under `artifacts/local/t41_final_142_35/seed_41/`.)*

### Step 5: End-to-End GPU Reproduction on 2x H100 Slurm Cluster
```bash
# 1. Stage 1: Fine-tune 4 isolated specialists + single-agent baseline on relay_train ONLY (seeds 41, 42, 43)
sbatch --export=ALL,SEED=41 scripts/slurm_t41_train_ma.sh
sbatch --export=ALL,SEED=41 scripts/slurm_t41_train_b3.sh
# (Repeat with SEED=42 and SEED=43)

# 2. Stage 2: Fit Cal_R arbiters, recalibrator, and all RF baselines (incl. 20-seed B2_RF_strong) on relay_train ONLY
python scripts/t41_fit_arbiters.py --seed 41 --run-dir artifacts/local/t41_final_142_35/seed_41
# (Repeat for seeds 42 and 43)

# 3. Validation Pass 2 (select scalar t_mal under FAR <= 5% on relay_validation)
sbatch --export=ALL,SEED=41 scripts/slurm_t41_val_pass2.sh
# (Repeat for seeds 42 and 43)

# 4. Generate & verify T13 freeze manifest before touching any test split
python scripts/t41_make_freeze.py --e5-thresholds-json artifacts/freeze/e5_val_thresholds.json

# 5. Run the single sealed frozen test suite (relay_test x3 seeds, 3 challenge splits, E2 masking, E5/E8/verdicts)
sbatch scripts/slurm_t41_frozen_test_suite.sh
```

---

## 4. Distribution Terms & Limitations

1. **Course Data & Brief Redistribution:** `relay-split-v1.zip` (`Monitoring-Dataset 2.zip`) and `Final_Project_Specifications.pdf` are course-supplied files and are **not** included in git commits or public releases; confirm course distribution terms before sharing them externally. All six partition member SHA-256 hashes are versioned in [artifacts/freeze/t13_freeze_manifest.json](artifacts/freeze/t13_freeze_manifest.json).
2. **Fine-Tuned Weights:** The 15 `bf16` LoRA adapters (~30.1 GiB total across 3 seeds) are stored on institutional GPU storage rather than git; exact SHA-256 digests for every adapter and fitted `.joblib` model are locked in `artifacts/dev/t41_final_142_35/seed_{41,42,43}/frozen_candidate_manifest.json`.
3. **GPU Nondeterminism:** Full `bf16` LoRA retraining across different GPU models or CUDA/cuBLAS releases may show minor numerical drift; three independent seeds (`41`, `42`, `43`) quantify training variance (`relay_test` `T41_MA_R1` `mean 0.9407 +/- 0.0033`).
4. **Scope Boundaries:** `E4` `1e-6` citation checking tests exact numeric provenance copying from `CITABLE_EXACT` on 60 label-free shuffled windows per model/split (not causal reasoning). `E6` (debate-off) was closed during `T40` development (`+0.0001` F1, `26` repaired / `26` spoiled). `E7` (Gemma 4 12B cross-family run) was optional and left out of scope.
