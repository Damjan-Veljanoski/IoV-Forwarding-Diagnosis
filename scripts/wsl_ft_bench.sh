#!/usr/bin/env bash
# T32 training speed and memory benchmarks (WSL). Each run: a few optimizer steps on the longest examples of one task.
set -u
cd /mnt/c/Users/USER/Desktop/IoV-Fresh
export PYTHONUNBUFFERED=1 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
PY="$HOME/iov-ft/.venv/bin/python"; M="$HOME/iov-ft/models/Qwen3.5-9B"; D=artifacts/local/ft1/train.jsonl; O=artifacts/dev/ft1/bench
run() { name="$1"; shift; timeout 900 "$PY" scripts/train_lora.py --model-dir "$M" --data "$D" --output-dir "$O/$name" "$@" > "artifacts/local/ft1_bench_$name.log" 2>&1; echo "$name exit=$?"; tail -1 "artifacts/local/ft1_bench_$name.log" | cut -c1-400; }
run single_sdpa_mb1 --benchmark 2 --benchmark-task single_agent --micro-batch 1 --effective-batch 2
run spec_mb1 --benchmark 3 --benchmark-task witness --micro-batch 1 --effective-batch 4
run spec_mb2 --benchmark 3 --benchmark-task witness --micro-batch 2 --effective-batch 4
