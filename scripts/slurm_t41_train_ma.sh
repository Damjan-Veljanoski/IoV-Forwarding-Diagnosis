#!/bin/bash
#SBATCH --job-name=iov-t41-train-ma
#SBATCH --partition=gpu-student
#SBATCH --qos=gpu-student
#SBATCH --gres=gpu:2
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --mem=128G
#SBATCH --time=03:30:00
#SBATCH --output=logs/%x-%j.out

# T41 Stage 1A (relay_train ONLY): Train the 4 role-isolated Qwen/Qwen3.5-9B bf16 LoRA
# specialists on exact 142 Train_R relays and score 35 untouched Cal_R relays.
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

IFS=',' read -ra GPUS <<< "$CUDA_VISIBLE_DEVICES"
GPU0="${GPUS[0]}"
GPU1="${GPUS[1]:-${GPUS[0]}}"
echo "T41 MA Training (relay_train ONLY): GPU $GPU0 (link, congestion) | GPU $GPU1 (witness, mobility)"

run_role() {
    local gpu="$1"
    local role="$2"
    echo "[$(date -u +%H:%M:%S)] START role=$role seed=$SEED gpu=$gpu"
    CUDA_VISIBLE_DEVICES="$gpu" "$PY" -u scripts/t41_train_cal.py \
        --task "$role" \
        --model-id "Qwen/Qwen3.5-9B" \
        --output-dir "$OUT/$role" \
        --epochs 4 \
        --lr 2e-4 \
        --rank 16 \
        --alpha 32 \
        --aux-weight 0.2 \
        --micro-batch 16 \
        --effective-batch 16 \
        --eval-batch 32 \
        --seed "$SEED" \
        --verify-gen-per-label 10 \
        --max-new-tokens 300 \
        >> "$OUT/train_${role}.log" 2>&1
    echo "[$(date -u +%H:%M:%S)] DONE  role=$role"
    tail -n 2 "$OUT/train_${role}.log"
}

(
    run_role "$GPU0" link
    run_role "$GPU0" congestion
) &
PID0=$!

(
    run_role "$GPU1" witness
    run_role "$GPU1" mobility
) &
PID1=$!

wait "$PID0"
wait "$PID1"

echo "=== T41 MA 4-ROLE TRAINING COMPLETE (relay_train ONLY, seed=$SEED) ==="
quota -s 2>&1 || true
