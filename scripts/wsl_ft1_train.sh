#!/usr/bin/env bash
# T32: train ft1 as declared (artifacts/dev/ft1/declaration.json), merge into the bf16 base, convert to Q4_K_M GGUF.
set -u
cd /mnt/c/Users/USER/Desktop/IoV-Fresh
export PYTHONUNBUFFERED=1 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
PY="$HOME/iov-ft/.venv/bin/python"; M="$HOME/iov-ft/models/Qwen3.5-9B"; OUT="$HOME/iov-ft/runs/ft1"
mkdir -p "$OUT"
"$PY" scripts/train_lora.py --model-dir "$M" --data artifacts/local/ft1/train.jsonl --output-dir "$OUT" \
  --rank 16 --alpha 32 --dropout 0.05 --lr 1e-4 --warmup 20 --micro-batch 1 --effective-batch 8 --epochs 1 \
  --seed 32 --no-math-sdp --repeat-kv-sdpa > artifacts/local/ft1_train.log 2>&1
echo "train exit=$?"
cp "$OUT/train_log.json" artifacts/dev/ft1/train_log.json 2>/dev/null
"$PY" scripts/merge_lora.py --base "$M" --adapter "$OUT/adapter" --output "$OUT/merged" > artifacts/local/ft1_merge.log 2>&1
echo "merge exit=$?"
bash scripts/wsl_to_gguf.sh "$OUT/merged" ft1
rm -rf "$OUT/merged"
echo "ft1 pipeline done"
