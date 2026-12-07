#!/usr/bin/env bash
# T31 WSL feasibility trials (run inside WSL Ubuntu): full-sequence loss plus inference speed at the typical
# specialist length, then answer-only loss at the typical specialist and the longest single-agent length.
set -u
cd /mnt/c/Users/USER/Desktop/IoV-Fresh
export PYTHONUNBUFFERED=1
PY="$HOME/iov-ft/.venv/bin/python"
M="$HOME/iov-ft/models/Qwen3.5-9B"
N="WSL2 Ubuntu 22.04; Triton 3.6 + flash-linear-attention 0.6; causal_conv1d not installed"
"$PY" scripts/ft_trial.py --model-dir "$M" --train-cases specialist_typical --loss full \
  --output artifacts/dev/ft_trial/wsl_full.json --note "$N; full-sequence loss" > artifacts/local/ft_trial_wsl_full.log 2>&1
echo "full exit=$?" >> artifacts/local/ft_trial_wsl_full.log
"$PY" scripts/ft_trial.py --model-dir "$M" --train-cases specialist_typical --loss answer_only --skip-inference \
  --output artifacts/dev/ft_trial/wsl_answer_only_specialist.json --note "$N; answer-only loss" > artifacts/local/ft_trial_wsl_ao_s.log 2>&1
echo "ao_s exit=$?" >> artifacts/local/ft_trial_wsl_ao_s.log
timeout 900 "$PY" scripts/ft_trial.py --model-dir "$M" --train-cases single_agent_longest --loss answer_only --skip-inference \
  --output artifacts/dev/ft_trial/wsl_answer_only_single_agent.json --note "$N; answer-only loss; 900 s limit" > artifacts/local/ft_trial_wsl_ao_b.log 2>&1
echo "ao_b exit=$?" >> artifacts/local/ft_trial_wsl_ao_b.log
