#!/usr/bin/env bash
# T33: teacher-forced decision-field probe of the ft1 adapter on train vs held-out examples.
set -u
cd /mnt/c/Users/USER/Desktop/IoV-Fresh
export PYTHONUNBUFFERED=1 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
"$HOME/iov-ft/.venv/bin/python" scripts/ft_decision_probe.py --model-dir "$HOME/iov-ft/models/Qwen3.5-9B" --adapter "$HOME/iov-ft/runs/ft1/adapter" \
  --data artifacts/local/ft_audit/probe.jsonl --output artifacts/dev/ft_audit/probe_ft1.json > artifacts/local/ft_audit/probe.log 2>&1
echo "probe exit=$?"
