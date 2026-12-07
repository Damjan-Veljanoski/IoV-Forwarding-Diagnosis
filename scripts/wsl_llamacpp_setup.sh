#!/usr/bin/env bash
# T31: llama.cpp in WSL for HF -> GGUF conversion and Q4_K_M quantization (serving fine-tuned models through Ollama).
set -u
export UV_HTTP_TIMEOUT=600
cd "$HOME/iov-ft"
if [ ! -d llama.cpp ]; then git clone -q --depth 1 https://github.com/ggml-org/llama.cpp.git; fi
cd llama.cpp && echo "llama.cpp commit $(git rev-parse --short HEAD)"
cd "$HOME/iov-ft"
"$HOME/.local/bin/uv" venv --python 3.11 -q gguf-venv
"$HOME/.local/bin/uv" pip install --python gguf-venv/bin/python -q -r llama.cpp/requirements/requirements-convert_hf_to_gguf.txt cmake
echo "pip exit=$?"
grep -c "Qwen3_5\|qwen35" llama.cpp/convert_hf_to_gguf.py | sed 's/^/qwen3.5 mentions in converter: /'
PATH="$HOME/iov-ft/gguf-venv/bin:$PATH"
cmake -S llama.cpp -B llama.cpp/build -DGGML_CUDA=OFF -DLLAMA_CURL=OFF -DCMAKE_BUILD_TYPE=Release > /tmp/llama_cmake.log 2>&1
cmake --build llama.cpp/build --target llama-quantize -j 20 > /tmp/llama_build.log 2>&1
echo "build exit=$?"
ls -la llama.cpp/build/bin/llama-quantize
