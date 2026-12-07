#!/bin/bash
#SBATCH --job-name=iov-t41-val-pass2
#SBATCH --partition=gpu-student
#SBATCH --qos=gpu-student
#SBATCH --gres=gpu:2
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --mem=128G
#SBATCH --time=00:45:00
#SBATCH --output=logs/%x-%j.out

# T41 Stage 3 (SEPARATE Validation Pass 2 scoring job on relay_validation).
# Launch ONLY AFTER Stage 1 training completes, scripts/t41_fit_arbiters.py writes
# frozen_candidate_manifest.json on Cal_R, and all adapter + arbiter SHA-256 hashes
# are recorded in PROJECT_LOG.md.

set -euo pipefail
BASE=/data/student_storage/acn_group1
export HF_HOME="$BASE/.cache/huggingface"
export TMPDIR="$BASE/tmp"
export TRITON_CACHE_DIR="$BASE/.cache/triton"
export TOKENIZERS_PARALLELISM=false
export PYTHONUNBUFFERED=1

SEED="${SEED:-41}"
SPLIT="${SPLIT:-relay_validation}"
THRESHOLD_MODE="${THRESHOLD_MODE:-select_on_split}"
THRESHOLDS_JSON="${THRESHOLDS_JSON:-}"
FREEZE_RECORD="${FREEZE_RECORD:-}"

PY="$BASE/venvs/iov/bin/python"
REPO="$BASE/iov"
RUN_DIR="$REPO/artifacts/local/t41_final_142_35/seed_${SEED}"
FROZEN="$RUN_DIR/frozen_candidate_manifest.json"
EVAL_OUT="$RUN_DIR/eval_${SPLIT}"
mkdir -p "$EVAL_OUT" "$REPO/logs"
cd "$REPO"

if [[ ! -f "$FROZEN" ]]; then
    echo "ERROR: $FROZEN does not exist. Run scripts/t41_fit_arbiters.py and log hashes first!" >&2
    exit 1
fi

echo "Job ID: $SLURM_JOB_ID | Node: $SLURMD_NODENAME | SEED=$SEED | SPLIT=$SPLIT | MODE=$THRESHOLD_MODE"
nvidia-smi --query-gpu=index,name,memory.used,memory.total --format=csv

IFS=',' read -ra GPUS <<< "$CUDA_VISIBLE_DEVICES"
GPU0="${GPUS[0]}"
GPU1="${GPUS[1]:-${GPUS[0]}}"

run_infer() {
    local gpu="$1"
    local task="$2"
    local eb="$3"
    echo "[$(date -u +%H:%M:%S)] START infer split=$SPLIT task=$task gpu=$gpu"
    local INFER_ARGS=(
        --phase infer
        --split "$SPLIT"
        --run-dir "$RUN_DIR"
        --frozen-manifest "$FROZEN"
        --output-dir "$EVAL_OUT"
        --task "$task"
        --eval-batch "$eb"
        --gen-sample-n 60
        --gen-seed 630
        --max-new-tokens 300
    )
    if [[ -n "$FREEZE_RECORD" ]]; then
        INFER_ARGS+=(--freeze-record "$FREEZE_RECORD")
    fi
    CUDA_VISIBLE_DEVICES="$gpu" "$PY" -u scripts/t41_eval_split.py "${INFER_ARGS[@]}" \
        >> "$EVAL_OUT/infer_${task}.log" 2>&1
    echo "[$(date -u +%H:%M:%S)] DONE  infer task=$task"
    tail -n 2 "$EVAL_OUT/infer_${task}.log"
}

(
    run_infer "$GPU0" link 32
    run_infer "$GPU0" congestion 32
    run_infer "$GPU0" single_agent 16
) &
PID0=$!

(
    run_infer "$GPU1" witness 32
    run_infer "$GPU1" mobility 32
) &
PID1=$!

wait "$PID0"
wait "$PID1"

echo "=== All 5 hash-verified inference passes complete; running CPU scoring ==="
SCORE_ARGS=(
    --phase score
    --split "$SPLIT"
    --run-dir "$RUN_DIR"
    --frozen-manifest "$FROZEN"
    --output-dir "$EVAL_OUT"
    --threshold-mode "$THRESHOLD_MODE"
)
if [[ -n "$THRESHOLDS_JSON" ]]; then
    SCORE_ARGS+=(--thresholds-json "$THRESHOLDS_JSON")
fi
if [[ -n "$FREEZE_RECORD" ]]; then
    SCORE_ARGS+=(--freeze-record "$FREEZE_RECORD")
fi
"$PY" -u scripts/t41_eval_split.py "${SCORE_ARGS[@]}"

echo "=== T41 EVAL COMPLETE ($SPLIT, seed=$SEED) ==="
quota -s 2>&1 || true
