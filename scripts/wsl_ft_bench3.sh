#!/usr/bin/env bash
# T32 benchmark 3: specialist speed with repeated KV heads (vs 766 tok/s with transformers' default SDPA path), and a
# bounded attempt to install causal-conv1d from a prebuilt wheel (no CUDA toolkit in WSL, so a source build fails).
set -u
cd /mnt/c/Users/USER/Desktop/IoV-Fresh
export PYTHONUNBUFFERED=1 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
PY="$HOME/iov-ft/.venv/bin/python"; M="$HOME/iov-ft/models/Qwen3.5-9B"; D=artifacts/local/ft1/train.jsonl; O=artifacts/dev/ft1/bench
timeout 900 "$PY" scripts/train_lora.py --model-dir "$M" --data "$D" --output-dir "$O/spec_repeatkv_mb1" --benchmark 3 \
  --benchmark-task witness --micro-batch 1 --effective-batch 4 --no-math-sdp --repeat-kv-sdpa > artifacts/local/ft1_bench_spec_repeatkv.log 2>&1
echo "spec_repeatkv exit=$?"
export UV_HTTP_TIMEOUT=300
timeout 400 "$HOME/.local/bin/uv" pip install --python "$PY" causal-conv1d > artifacts/local/causal_conv1d_install.log 2>&1
echo "causal_conv1d install exit=$?"
tail -4 artifacts/local/causal_conv1d_install.log | cut -c1-250
