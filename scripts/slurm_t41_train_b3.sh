#!/bin/bash
#SBATCH --job-name=iov-t41-train-b3
#SBATCH --partition=gpu-student
#SBATCH --qos=gpu-student
#SBATCH --gres=gpu:1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=04:00:00
#SBATCH --output=logs/%x-%j.out

# T41 Stage 1B (relay_train ONLY): Train matched single_agent Qwen/Qwen3.5-9B bf16 LoRA
# on the exact same 142 Train_R relays and score the exact same 35 Cal_R relays.
# NEVER opens relay_validation or any test split.

set -euo pipefail
BASE=/data/student_storage/acn_group1
export HF_HOME="$BASE/.cache/huggingface"
export TMPDIR="$BASE/tmp"
export TRITON_CACHE_DIR="$BASE/.cache/triton"
export TOKENIZERS_PARALLELISM=false
export PYTHONUNBUFFERED=1

SEED="${SEED:-41}"
PY="$BASE/venvs/iov/bin/python"
REPO="$BASE/iov"
OUT="$REPO/artifacts/local/t41_final_142_35/seed_${SEED}"
mkdir -p "$OUT" "$REPO/logs"
cd "$REPO"

echo "Job ID: $SLURM_JOB_ID | Node: $SLURMD_NODENAME | SEED=$SEED | CUDA_VISIBLE_DEVICES=$CUDA_VISIBLE_DEVICES"
nvidia-smi --query-gpu=index,name,memory.used,memory.total --format=csv

echo "[$(date -u +%H:%M:%S)] START single_agent seed=$SEED"
"$PY" -u scripts/t41_train_cal.py \
    --task single_agent \
    --model-id "Qwen/Qwen3.5-9B" \
    --output-dir "$OUT/single_agent" \
    --epochs 4 \
    --lr 2e-4 \
    --rank 16 \
    --alpha 32 \
    --aux-weight 0.2 \
    --micro-batch 8 \
    --effective-batch 16 \
    --eval-batch 16 \
    --seed "$SEED" \
    --verify-gen-per-label 10 \
    --max-new-tokens 300 \
    >> "$OUT/train_single_agent.log" 2>&1
echo "[$(date -u +%H:%M:%S)] DONE  single_agent"
tail -n 3 "$OUT/train_single_agent.log"

echo "=== T41 B3 SINGLE-AGENT TRAINING COMPLETE (relay_train ONLY, seed=$SEED) ==="
quota -s 2>&1 || true
