#!/bin/bash
#SBATCH --job-name=iov-t41-frozen-test
#SBATCH --partition=gpu-student
#SBATCH --qos=gpu-student
#SBATCH --gres=gpu:2
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --mem=128G
#SBATCH --time=03:30:00
#SBATCH --output=logs/%x-%j.out

# T14/T15/T16 SEALED FROZEN TEST SUITE (run ONCE after committed T13 freeze!)
# Evaluates:
#   1. relay_test (1,370 windows) across all 3 frozen seeds (41, 42, 43) -> E1, E3, E4, E5, E8
#   2. easy_test (500), hard_stress_test (1,000), case_heldout_test (500) on primary seed 41
#   3. E2 paired evidence masking (25% and 50%) on relay_test (primary seed 41)
#   4. Unified E5 arbiter ablation, E8 S1-S6 breakdown, and pre-registered 3-tier verdicts.
#
# Every single test call enforces --freeze-record AND --threshold-mode fixed_from_json.

set -euo pipefail
BASE=/data/student_storage/acn_group1
export HF_HOME="$BASE/.cache/huggingface"
export TMPDIR="$BASE/tmp"
export TRITON_CACHE_DIR="$BASE/.cache/triton"
export TOKENIZERS_PARALLELISM=false
export PYTHONUNBUFFERED=1

PY="$BASE/venvs/iov/bin/python"
REPO="$BASE/iov"
RUN_ROOT="$REPO/artifacts/local/t41_final_142_35"
FREEZE_DIR="$REPO/artifacts/freeze"
mkdir -p "$REPO/logs"
cd "$REPO"

echo "Job ID: $SLURM_JOB_ID | Node: $SLURMD_NODENAME | CUDA_VISIBLE_DEVICES=$CUDA_VISIBLE_DEVICES"
nvidia-smi --query-gpu=index,name,memory.used,memory.total --format=csv

IFS=',' read -ra GPUS <<< "$CUDA_VISIBLE_DEVICES"
GPU0="${GPUS[0]}"
GPU1="${GPUS[1]:-${GPUS[0]}}"

run_split_eval() {
    local seed="$1"
    local split="$2"
    local run_dir="$RUN_ROOT/seed_${seed}"
    local frozen="$run_dir/frozen_candidate_manifest.json"
    local freeze_rec="$FREEZE_DIR/freeze_seed_${seed}.json"
    local thr_json="$run_dir/eval_relay_validation/selected_thresholds_relay_validation.json"
    local eval_out="$run_dir/eval_${split}"
    mkdir -p "$eval_out"

    echo "============================================================"
    echo "[$(date -u +%H:%M:%S)] START FROZEN TEST: seed=$seed split=$split"
    echo "============================================================"

    run_one_infer() {
        local gpu="$1"
        local task="$2"
        local eb="$3"
        CUDA_VISIBLE_DEVICES="$gpu" "$PY" -u scripts/t41_eval_split.py \
            --phase infer \
            --split "$split" \
            --run-dir "$run_dir" \
            --frozen-manifest "$frozen" \
            --freeze-record "$freeze_rec" \
            --output-dir "$eval_out" \
            --task "$task" \
            --eval-batch "$eb" \
            --gen-sample-n 60 \
            --gen-seed 630 \
            --max-new-tokens 300 \
            >> "$eval_out/infer_${task}.log" 2>&1
    }

    (
        run_one_infer "$GPU0" link 32
        run_one_infer "$GPU0" congestion 32
        run_one_infer "$GPU0" single_agent 16
    ) &
    local P0=$!
    (
        run_one_infer "$GPU1" witness 32
        run_one_infer "$GPU1" mobility 32
    ) &
    local P1=$!
    wait "$P0"
    wait "$P1"

    "$PY" -u scripts/t41_eval_split.py \
        --phase score \
        --split "$split" \
        --run-dir "$run_dir" \
        --frozen-manifest "$frozen" \
        --freeze-record "$freeze_rec" \
        --output-dir "$eval_out" \
        --threshold-mode fixed_from_json \
        --thresholds-json "$thr_json"
    echo "[$(date -u +%H:%M:%S)] DONE  FROZEN TEST: seed=$seed split=$split"
}

run_e2_masking() {
    local seed=41
    local split=relay_test
    local run_dir="$RUN_ROOT/seed_${seed}"
    local frozen="$run_dir/frozen_candidate_manifest.json"
    local freeze_rec="$FREEZE_DIR/freeze_seed_${seed}.json"
    local thr_json="$run_dir/eval_relay_validation/selected_thresholds_relay_validation.json"
    local e2_out="$run_dir/eval_e2_masking_${split}"
    mkdir -p "$e2_out"

    for pct in 25 50; do
        echo "[$(date -u +%H:%M:%S)] START E2 masking=${pct}% seed=$seed split=$split"
        run_e2_task() {
            local gpu="$1"
            local task="$2"
            local eb="$3"
            CUDA_VISIBLE_DEVICES="$gpu" "$PY" -u scripts/t41_e2_masking.py \
                --phase infer \
                --split "$split" \
                --mask-pct "$pct" \
                --run-dir "$run_dir" \
                --frozen-manifest "$frozen" \
                --freeze-record "$freeze_rec" \
                --output-dir "$e2_out" \
                --task "$task" \
                --eval-batch "$eb" \
                >> "$e2_out/infer_m${pct}_${task}.log" 2>&1
        }
        (
            run_e2_task "$GPU0" link 32
            run_e2_task "$GPU0" congestion 32
            run_e2_task "$GPU0" single_agent 16
        ) &
        local P0=$!
        (
            run_e2_task "$GPU1" witness 32
            run_e2_task "$GPU1" mobility 32
        ) &
        local P1=$!
        wait "$P0"
        wait "$P1"
    done

    "$PY" -u scripts/t41_e2_masking.py \
        --phase score \
        --split "$split" \
        --run-dir "$run_dir" \
        --frozen-manifest "$frozen" \
        --freeze-record "$freeze_rec" \
        --output-dir "$e2_out" \
        --thresholds-json "$thr_json" \
        --unmasked-eval-dir "$run_dir/eval_${split}"
    echo "[$(date -u +%H:%M:%S)] DONE  E2 masking"
}

# 1. Main sealed test split across all 3 frozen seeds (41, 42, 43)
run_split_eval 41 relay_test
run_split_eval 42 relay_test
run_split_eval 43 relay_test

# 2. Three sealed challenge splits on fixed primary seed 41
run_split_eval 41 easy_test
run_split_eval 41 hard_stress_test
run_split_eval 41 case_heldout_test

# 3. E2 paired evidence masking (0%, 25%, 50%) on relay_test (primary seed 41)
run_e2_masking

# 4. Unified E5 arbiter ablations, E8 S1-S6 breakdown, and pre-registered 3-tier verdicts
echo "=== Running unified E5 + E8 + 3-Tier Verdict Scorer ==="
"$PY" -u scripts/t41_e5_e8_verdict.py \
    --freeze-manifest "$FREEZE_DIR/t13_freeze_manifest.json" \
    --run-root "$RUN_ROOT" \
    --output-dir "$RUN_ROOT/final_verdicts"

echo "=== ALL FROZEN TEST EVALUATIONS COMPLETE ==="
quota -s 2>&1 || true
