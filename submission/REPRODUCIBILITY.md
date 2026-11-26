# Reproducibility Guide

This document records the exact hardware and software environments, cryptographic freeze manifests, CPU verification commands, end-to-end GPU execution workflow, and distribution terms for the frozen collaborative IoV forwarding-diagnosis study.

## 1. Execution & Slurm Run Ledger

| Stage | Slurm Job ID(s) | Outcome | Saved Artifact Path |
|---|---|---|---|
| `142 Train_R / 35 Cal_R` relay-disjoint split manifest | — | Deterministic | `results/calibration/split_manifest.json` |
| Stage 1 LoRA Training (`MA` 4 specialists + `B3`, seeds `41, 42, 43`) | `984`, `985`, `1012`–`1015` | `COMPLETED 0:0` | `results/calibration/seed_{41,42,43}/summaries/` |
| Stage 2 CPU Arbiters & `B2-Strong` (220-feat 20-seed RF) | CPU (`fit_arbiters.py`) | Deterministic | `results/calibration/seed_{41,42,43}/frozen_candidate_manifest.json` |
| Stage 3 Validation Threshold Selection (`relay_validation`, 3 seeds) | `1022`, `1023`, `1024` | `COMPLETED 0:0` | `results/calibration/seed_{41,42,43}/validation/` |
| Pre-Test Cryptographic Freeze (locked before any test access) | — | Hash-verified | `results/freeze/freeze_manifest.json`, `freeze_seed_{41,42,43}.json` |
| Sealed Frozen Test Suite (`relay_test` x3 + 3 challenge + `E2/E5/E8`) | **`1036`** (`02:08:36`) | `COMPLETED 0:0` (`0/6,110` fail) | `results/sealed_test/` |
| Publication Tables, Figures & Pre-Registered Worked Traces | CPU (`generate_results.py`) | Deterministic | `results/tables/`, `results/figures/`, `results/worked_traces.md` |

Machine-readable environment & job ledger: [results/reproducibility/environment_and_hardware.json](results/reproducibility/environment_and_hardware.json).

---

## 2. Verified Hardware & Software Environments

### A. GPU Training & Sealed Test Cluster (Slurm)
- **Compute Node:** `256` CPU cores, `515,615 MiB` RAM, `4x NVIDIA H100 NVL` (`95,830 MiB` VRAM each)
- **Job Allocation:** `2x H100 NVL`, `16` CPUs, `128 GiB` RAM (`1x H100 NVL` for single-agent training & optional live demo)
- **OS / Python:** `Linux-5.15.0-191-generic-x86_64-with-glibc2.35`, Python `3.11.18`
- **GPU & ML Stack:** `torch==2.14.1+cu126` (CUDA `12.6`), `transformers==5.24.1`, `peft==0.22.0`, `accelerate==1.16.0`, `scikit-learn==1.9.1`, `numpy==2.4.6`, `scipy==1.17.1`, `joblib==1.6.0`, `pydantic==2.14.3`
- **Base Model:** `Qwen/Qwen3.5-9B` (Apache-2.0, `bfloat16`, LoRA `r=16, alpha=32, dropout=0.05`)

### B. Local Analysis, Demo & Verification Workstation
- **Hardware:** `8` logical CPU cores (`AMD64`), no GPU required for CPU tests, table/figure reproduction, or offline demo
- **OS / Python:** `Windows-10-10.0.26200-SP0`, Python `3.11.9`
- **Exact Lockfile:** [requirements.txt](requirements.txt) (`60` pinned packages including `matplotlib==3.11.2`, `pandas==3.1.1`, `scikit-learn==1.9.1`, `scipy==1.17.1`, `numpy==2.4.6`, `joblib==1.6.0`, `pydantic==2.14.3`, `langgraph==1.2.21`, `statsmodels==0.15.0`)

---

## 3. Archive-Free CPU Verification Commands

```bash
# 1. Full unit test suite (180 tests; 2 archive-dependent cleanly skipped without dataset)
python -m unittest discover -s tests -v

# 2. Sample diagnosis trace on synthetic windows (zero course data needed)
python scripts/run_sample_diagnosis.py --output artifacts/local/sample_diagnosis_output.json

# 3. Synthetic interactive web demo quickstart (zero course data needed)
python scripts/run_sample_diagnosis.py --make-demo-bundle artifacts/local/demo_bundle/synthetic_quickstart
python scripts/run_demo.py --bundle artifacts/local/demo_bundle/synthetic_quickstart/bundle \
  --archive artifacts/local/demo_bundle/synthetic_quickstart/synthetic_archive.zip

# 4. Exact byte-for-byte reproduction of all 13 publication tables (+ Figures 1-4)
python scripts/generate_results.py --tables-only --output-dir artifacts/local/repro_results
python scripts/generate_results.py --output-dir artifacts/local/repro_results
```

Every regenerated Markdown and CSV table (`table1_main_relay_test` through `table7b_matched_recall_fa_relay_test`) reproduces [results/tables/](results/tables/) with **100% exact SHA-256 identity**.

---

## 4. End-to-End GPU Reproduction (2x NVIDIA H100 Slurm)

Place the course-supplied archive at `artifacts/local/relay-data-v1/relay-split-v1.zip` (matching the 6 partition SHA-256 digests in `results/freeze/freeze_manifest.json`), and configure `IOV_CLUSTER_BASE`, `IOV_PYTHON`, and `IOV_REPO` for your Slurm cluster:

```bash
# 1. Stage 1: Fine-tune 4 role-isolated specialists + single-agent baseline on relay_train ONLY (seeds 41, 42, 43)
for SEED in 41 42 43; do
  sbatch --export=ALL,SEED=$SEED scripts/slurm_train_specialists.sh
  sbatch --export=ALL,SEED=$SEED scripts/slurm_train_single_agent.sh
done

# 2. Stage 2: Fit Cal_R logistic arbiters, recalibrator & all RF baselines (incl. 20-seed B2-Strong) on relay_train ONLY
for SEED in 41 42 43; do
  python scripts/fit_arbiters.py --seed $SEED --run-dir artifacts/local/runs/seed_${SEED}
done

# 3. Stage 3: Validation threshold selection (scalar t_mal under FAR <= 5% on relay_validation)
for SEED in 41 42 43; do
  sbatch --export=ALL,SEED=$SEED scripts/slurm_eval_validation.sh
done

# 4. Generate & verify pre-test freeze manifest before opening any test partition
python scripts/make_freeze_manifest.py --e5-thresholds-json results/freeze/e5_val_thresholds.json

# 5. Run the single sealed frozen test suite (relay_test x3 seeds, 3 challenge splits, E2 masking, E5/E8/verdicts)
sbatch scripts/slurm_eval_test_suite.sh

# 6. Optional: launch 1-GPU Live H100 demo backend
sbatch scripts/slurm_live_demo_server.sh
```

---

## 5. Distribution Terms & Scope Notes

1. **Course Dataset & Brief:** `relay-split-v1.zip` (`Monitoring-Dataset 2.zip`) and the course specification PDF are excluded from redistribution. Exact partition member SHA-256 hashes are locked in `results/freeze/freeze_manifest.json`.
2. **Fine-Tuned LoRA Adapters:** The 15 `bf16` LoRA adapters (~30.1 GiB across seeds `41, 42, 43`) are stored on institutional GPU storage and indexed by exact file SHA-256 hashes in `results/calibration/seed_{41,42,43}/frozen_candidate_manifest.json`.
3. **GPU Nondeterminism:** Full `bf16` LoRA retraining across different GPU architectures or CUDA/cuBLAS versions may show minor numerical drift; 3-seed evaluation (`41, 42, 43`) quantifies training variance (`relay_test` `Multi-Agent (MA)` `0.9407 ± 0.0033`).
4. **Protocol Amendment 1:** Per `SPLIT_PROTOCOL.md`, `relay_validation` metrics are reported explicitly as optimistic development references; all held-out performance claims rest exclusively on the four sealed, single-shot test partitions.
