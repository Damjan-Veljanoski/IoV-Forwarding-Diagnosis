#!/bin/bash
#SBATCH --job-name=iov-t39-bf16
#SBATCH --partition=gpu-student
#SBATCH --qos=gpu-student
#SBATCH --gres=gpu:2
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --mem=128G
#SBATCH --time=03:00:00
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
OUT="$REPO/artifacts/local/t39_bf16_logprob"
mkdir -p "$OUT" "$REPO/logs"
cd "$REPO"

echo "Job ID: $SLURM_JOB_ID | Node: $SLURMD_NODENAME | CUDA_VISIBLE_DEVICES=$CUDA_VISIBLE_DEVICES"
nvidia-smi --query-gpu=index,name,memory.used,memory.total --format=csv

IFS=',' read -ra GPUS <<< "$CUDA_VISIBLE_DEVICES"
GPU0="${GPUS[0]}"
GPU1="${GPUS[1]:-${GPUS[0]}}"
echo "Dispatching Worker 0 on GPU $GPU0 (link, congestion, mobility) and Worker 1 on GPU $GPU1 (witness, single_agent)"

run_task() {
    local gpu="$1"
    local task="$2"
    local mb="$3"
    local eb="$4"
    echo "[$(date -u +%H:%M:%S)] START task=$task gpu=$gpu mb=$mb eb=$eb"
    CUDA_VISIBLE_DEVICES="$gpu" "$PY" -u scripts/t39_train_eval.py \
        --task "$task" \
        --model-id "Qwen/Qwen3.5-9B" \
        --output-dir "$OUT/$task" \
        --epochs 4 \
        --lr 2e-4 \
        --rank 16 \
        --alpha 32 \
        --aux-weight 0.1 \
        --micro-batch "$mb" \
        --effective-batch 16 \
        --eval-batch "$eb" \
        --verify-gen-per-label 10 \
        > "$OUT/${task}.log" 2>&1
    echo "[$(date -u +%H:%M:%S)] DONE  task=$task"
    tail -n 3 "$OUT/${task}.log"
}

(
    run_task "$GPU0" link 8 32
    run_task "$GPU0" congestion 8 32
    run_task "$GPU0" mobility 8 32
) &
PID0=$!

(
    run_task "$GPU1" witness 8 32
    run_task "$GPU1" single_agent 4 16
) &
PID1=$!

wait "$PID0"
wait "$PID1"

echo "=== All 5 bf16 LoRA models complete; running T39 scoring & E3 ablations ==="
"$PY" -u scripts/t39_score.py \
    --run-dir "$OUT" \
    --output "$REPO/artifacts/dev/t39_bf16_logprob/report.json"

echo "=== T39 COMPLETE ==="
quota -s 2>&1 || true
