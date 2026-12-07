#!/usr/bin/env bash
# T32 benchmark 2: longest single-agent examples after removing the attention mask for unpadded micro-batches;
# then a try at installing causal-conv1d (prebuilt wheel only; skipped if it would need a CUDA toolkit build).
set -u
cd /mnt/c/Users/USER/Desktop/IoV-Fresh
export PYTHONUNBUFFERED=1 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
PY="$HOME/iov-ft/.venv/bin/python"; M="$HOME/iov-ft/models/Qwen3.5-9B"; D=artifacts/local/ft1/train.jsonl; O=artifacts/dev/ft1/bench
timeout 900 "$PY" scripts/train_lora.py --model-dir "$M" --data "$D" --output-dir "$O/single_nomask_mb1" --benchmark 2 \
  --benchmark-task single_agent --micro-batch 1 --effective-batch 2 --no-math-sdp --repeat-kv-sdpa > artifacts/local/ft1_bench_single_nomask.log 2>&1
echo "single_nomask exit=$?"
tail -1 artifacts/local/ft1_bench_single_nomask.log | cut -c1-300
