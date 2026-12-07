#!/bin/bash
#SBATCH --job-name=iov-t40-oof
#SBATCH --partition=gpu-student
#SBATCH --qos=gpu-student
#SBATCH --gres=gpu:2
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --mem=128G
#SBATCH --time=04:00:00
#SBATCH --output=logs/%x-%j.out

set -euo pipefail
BASE=/data/student_storage/acn_group1
export HF_HOME="$BASE/.cache/huggingface"
export TMPDIR="$BASE/tmp"
export TRITON_CACHE_DIR="$BASE/.cache/triton"
export TOKENIZERS_PARALLELISM=false
export PYTHONUNBUFFERED=1

PY="$BASE/venvs/iov/bin/python"
REPO="$BASE/iov"
OUT="$REPO/artifacts/local/t40_collab_r2"
mkdir -p "$OUT/oof" "$OUT/b3_cal" "$REPO/logs"
cd "$REPO"

echo "Job ID: $SLURM_JOB_ID | Node: $SLURMD_NODENAME | CUDA_VISIBLE_DEVICES=$CUDA_VISIBLE_DEVICES"
nvidia-smi --query-gpu=index,name,memory.used,memory.total --format=csv

IFS=',' read -ra GPUS <<< "$CUDA_VISIBLE_DEVICES"
GPU0="${GPUS[0]}"
GPU1="${GPUS[1]:-${GPUS[0]}}"
echo "Stage 1 OOF: GPU $GPU0 (link, congestion) | GPU $GPU1 (witness, mobility, b3_cal)"

run_oof() {
    local gpu="$1"
    local task="$2"
    echo "[$(date -u +%H:%M:%S)] START oof task=$task gpu=$gpu"
    CUDA_VISIBLE_DEVICES="$gpu" "$PY" -u scripts/t40_train_eval.py \
        --mode oof \
        --task "$task" \
        --model-id "Qwen/Qwen3.5-9B" \
        --output-dir "$OUT/oof/$task" \
        --folds 3 \
        --epochs 3 \
        --lr 2e-4 \
        --rank 16 \
        --alpha 32 \
        --aux-weight 0.2 \
        --micro-batch 16 \
        --effective-batch 16 \
        --eval-batch 32 \
        > "$OUT/oof_${task}.log" 2>&1
    echo "[$(date -u +%H:%M:%S)] DONE  oof task=$task"
    tail -n 2 "$OUT/oof_${task}.log"
}

run_b3_cal() {
    local gpu="$1"
    echo "[$(date -u +%H:%M:%S)] START b3_cal gpu=$gpu"
    CUDA_VISIBLE_DEVICES="$gpu" "$PY" -u scripts/t40_train_eval.py \
        --mode b3_cal \
        --task single_agent \
        --model-id "Qwen/Qwen3.5-9B" \
        --output-dir "$OUT/b3_cal" \
        --folds 3 \
        --cal-fold 2 \
        --epochs 3 \
        --lr 2e-4 \
        --rank 16 \
        --alpha 32 \
        --aux-weight 0.2 \
        --micro-batch 8 \
        --effective-batch 16 \
        --eval-batch 16 \
        > "$OUT/b3_cal.log" 2>&1
    echo "[$(date -u +%H:%M:%S)] DONE  b3_cal"
    tail -n 2 "$OUT/b3_cal.log"
}

(
    run_oof "$GPU0" link
    run_oof "$GPU0" congestion
) &
PID0=$!

(
    run_oof "$GPU1" witness
    run_oof "$GPU1" mobility
    run_b3_cal "$GPU1"
) &
PID1=$!

wait "$PID0"
wait "$PID1"
echo "=== T40 STAGE 1 OOF COMPLETE ==="
quota -s 2>&1 || true
