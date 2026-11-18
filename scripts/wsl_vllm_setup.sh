#!/usr/bin/env bash
# T31: separate vLLM environment in WSL for serving-speed measurement (does not touch ~/iov-ft/.venv).
set -u
export UV_HTTP_TIMEOUT=600 UV_CONCURRENT_DOWNLOADS=4
cd "$HOME/iov-ft"
"$HOME/.local/bin/uv" venv --python 3.11 -q vllm-venv
"$HOME/.local/bin/uv" pip install --python vllm-venv/bin/python -q vllm
echo "install exit=$?"
vllm-venv/bin/python -c "import vllm, torch, transformers; print('vllm', vllm.__version__, 'torch', torch.__version__, 'transformers', transformers.__version__)"
