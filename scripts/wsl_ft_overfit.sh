#!/usr/bin/env bash
# T33 pipeline check: can train_lora.py memorise decisions on a tiny set? 54 ft1 training examples (6 per role x target
# kind, the probe's train subset), 6 epochs at lr 2e-4, otherwise ft1 settings; then the teacher-forced decision probe
# on the same 54 (memorisation) and on the 54 held-out probe examples (informative only).
set -u
cd /mnt/c/Users/USER/Desktop/IoV-Fresh
export PYTHONUNBUFFERED=1 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
PY="$HOME/iov-ft/.venv/bin/python"; M="$HOME/iov-ft/models/Qwen3.5-9B"; OUT="$HOME/iov-ft/runs/overfit54"
mkdir -p "$OUT"
"$PY" scripts/train_lora.py --model-dir "$M" --data artifacts/local/ft_audit/overfit_train.jsonl --output-dir "$OUT" \
  --rank 16 --alpha 32 --dropout 0.05 --lr 2e-4 --warmup 20 --micro-batch 1 --effective-batch 4 --epochs 6 \
  --seed 33 --no-math-sdp --repeat-kv-sdpa > artifacts/local/ft_audit/overfit_train.log 2>&1
echo "train exit=$?"
cp "$OUT/train_log.json" artifacts/dev/ft_audit/overfit_train_log.json 2>/dev/null
"$PY" scripts/ft_decision_probe.py --model-dir "$M" --adapter "$OUT/adapter" --data artifacts/local/ft_audit/probe.jsonl \
  --output artifacts/dev/ft_audit/probe_overfit54.json > artifacts/local/ft_audit/probe_overfit.log 2>&1
echo "probe exit=$?"
