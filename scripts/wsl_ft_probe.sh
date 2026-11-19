#!/usr/bin/env bash
# T32 diagnostic: decision-token loss and greedy output of the trained ft1 adapter on 24 of its own training examples.
set -u
cd /mnt/c/Users/USER/Desktop/IoV-Fresh
export PYTHONUNBUFFERED=1 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
"$HOME/iov-ft/.venv/bin/python" scripts/ft_probe.py --model-dir "$HOME/iov-ft/models/Qwen3.5-9B" --adapter "$HOME/iov-ft/runs/ft1/adapter" \
  --data artifacts/local/ft1_diag/probe.jsonl --output artifacts/local/ft1_diag/probe_adapter.json > artifacts/local/ft1_diag/probe.log 2>&1
echo "probe exit=$?"
