#!/usr/bin/env bash
# T34 (artifacts/dev/ft_audit/declaration_t34_weighted_overfit.json): the T33 overfit check (scripts/wsl_ft_overfit.sh)
# with one change, a decision-digit loss weight of 1.0; then the unchanged teacher-forced HF probe on all 108 examples.
set -u
cd /mnt/c/Users/USER/Desktop/IoV-Fresh
export PYTHONUNBUFFERED=1 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
PY="$HOME/iov-ft/.venv/bin/python"; M="$HOME/iov-ft/models/Qwen3.5-9B"; OUT="$HOME/iov-ft/runs/overfit54_dw1"
mkdir -p "$OUT"
"$PY" scripts/train_lora_weighted.py --decision-weight 1.0 --model-dir "$M" --data artifacts/local/ft_audit/overfit_train.jsonl --output-dir "$OUT" \
  --rank 16 --alpha 32 --dropout 0.05 --lr 2e-4 --warmup 20 --micro-batch 1 --effective-batch 4 --epochs 6 \
  --seed 33 --no-math-sdp --repeat-kv-sdpa > artifacts/local/ft_audit/overfit_dw1_train.log 2>&1
echo "train exit=$?"
cp "$OUT/train_log.json" artifacts/dev/ft_audit/overfit_dw1_train_log.json 2>/dev/null
cp "$OUT/decision_ce.json" artifacts/dev/ft_audit/overfit_dw1_decision_ce.json 2>/dev/null
"$PY" scripts/ft_decision_probe.py --model-dir "$M" --adapter "$OUT/adapter" --data artifacts/local/ft_audit/probe.jsonl \
  --output artifacts/dev/ft_audit/probe_overfit54_dw1.json > artifacts/local/ft_audit/probe_overfit_dw1.log 2>&1
echo "probe exit=$?"
