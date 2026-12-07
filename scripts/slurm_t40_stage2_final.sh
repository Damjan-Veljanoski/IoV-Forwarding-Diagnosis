#!/bin/bash
#SBATCH --job-name=iov-t40-final
#SBATCH --partition=gpu-student
#SBATCH --qos=gpu-student
#SBATCH --gres=gpu:2
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --mem=128G
#SBATCH --time=05:30:00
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
mkdir -p "$OUT/full" "$OUT/r2_cal" "$REPO/logs"
cd "$REPO"

echo "Job ID: $SLURM_JOB_ID | Node: $SLURMD_NODENAME | CUDA_VISIBLE_DEVICES=$CUDA_VISIBLE_DEVICES"
nvidia-smi --query-gpu=index,name,memory.used,memory.total --format=csv

IFS=',' read -ra GPUS <<< "$CUDA_VISIBLE_DEVICES"
GPU0="${GPUS[0]}"
GPU1="${GPUS[1]:-${GPUS[0]}}"
echo "Stage 2 Final: GPU $GPU0 (link, witness, congestion, mobility, single_agent) | GPU $GPU1 (r2_cal, r2_full)"

run_full() {
    local gpu="$1"
    local task="$2"
    local mb="$3"
    local eb="$4"
    echo "[$(date -u +%H:%M:%S)] START full task=$task gpu=$gpu mb=$mb eb=$eb"
    CUDA_VISIBLE_DEVICES="$gpu" "$PY" -u scripts/t40_train_eval.py \
        --mode full \
        --task "$task" \
        --model-id "Qwen/Qwen3.5-9B" \
        --output-dir "$OUT/full/$task" \
        --epochs 4 \
        --lr 2e-4 \
        --rank 16 \
        --alpha 32 \
        --aux-weight 0.2 \
        --micro-batch "$mb" \
        --effective-batch 16 \
        --eval-batch "$eb" \
        --verify-gen-per-label 10 \
        > "$OUT/full_${task}.log" 2>&1
    echo "[$(date -u +%H:%M:%S)] DONE  full task=$task"
    tail -n 2 "$OUT/full_${task}.log"
}

run_r2_cal() {
    local gpu="$1"
    echo "[$(date -u +%H:%M:%S)] START r2_cal gpu=$gpu"
    CUDA_VISIBLE_DEVICES="$gpu" "$PY" -u scripts/t40_train_eval.py \
        --mode r2_cal \
        --task r2_judge \
        --model-id "Qwen/Qwen3.5-9B" \
        --output-dir "$OUT/r2_cal" \
        --r1-oof-dir "$OUT/oof" \
        --folds 3 \
        --cal-fold 2 \
        --epochs 3 \
        --lr 2e-4 \
        --rank 16 \
        --alpha 32 \
        --aux-weight 0.2 \
        --r1-dropout 0.25 \
        --micro-batch 8 \
        --effective-batch 16 \
        --eval-batch 16 \
        > "$OUT/r2_cal.log" 2>&1
    echo "[$(date -u +%H:%M:%S)] DONE  r2_cal"
    tail -n 2 "$OUT/r2_cal.log"
}

run_r2_full() {
    local gpu="$1"
    echo "[$(date -u +%H:%M:%S)] START r2_full gpu=$gpu"
    CUDA_VISIBLE_DEVICES="$gpu" "$PY" -u scripts/t40_train_eval.py \
        --mode r2_full \
        --task r2_judge \
        --model-id "Qwen/Qwen3.5-9B" \
        --output-dir "$OUT/full/r2_judge" \
        --r1-oof-dir "$OUT/oof" \
        --r1-check-dir "$OUT/full" \
        --epochs 4 \
        --lr 2e-4 \
        --rank 16 \
        --alpha 32 \
        --aux-weight 0.2 \
        --r1-dropout 0.25 \
        --micro-batch 8 \
        --effective-batch 16 \
        --eval-batch 16 \
        --verify-gen-per-label 10 \
        > "$OUT/full_r2_judge.log" 2>&1
    echo "[$(date -u +%H:%M:%S)] DONE  r2_full"
    tail -n 2 "$OUT/full_r2_judge.log"
}

(
    run_full "$GPU0" link 16 32
    run_full "$GPU0" witness 16 32
    run_full "$GPU0" congestion 16 32
    run_full "$GPU0" mobility 16 32
    run_full "$GPU0" single_agent 8 16
) &
PID0=$!

(
    run_r2_cal "$GPU1"
    run_r2_full "$GPU1"
) &
PID1=$!

wait "$PID0"
wait "$PID1"

echo "=== All T40 models complete; running T40 scoring (E1/E3/E4/E6) ==="
"$PY" -u scripts/t40_score.py \
    --run-dir "$OUT" \
    --output "$REPO/artifacts/dev/t40_collab_r2/report.json"

echo "=== T40 COMPLETE ==="
quota -s 2>&1 || true
