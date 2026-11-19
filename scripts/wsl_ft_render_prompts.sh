#!/usr/bin/env bash
cd /mnt/c/Users/USER/Desktop/IoV-Fresh
"$HOME/iov-ft/.venv/bin/python" scripts/ft_render_prompts.py "$HOME/iov-ft/models/Qwen3.5-9B" artifacts/local/ft_audit/probe.jsonl artifacts/local/ft_audit/probe_prompts_hf.json
