#!/usr/bin/env bash
# T31: HF safetensors directory -> bf16 GGUF -> Q4_K_M GGUF, written to the Windows side for `ollama create`.
# Usage: wsl_to_gguf.sh <hf_model_dir_in_wsl> <output_name>
set -u
SRC="$1"; NAME="$2"
OUT_WSL="$HOME/iov-ft/gguf"; OUT_WIN=/mnt/c/Users/USER/Desktop/IoV-Fresh/artifacts/local/ollama_import
mkdir -p "$OUT_WSL"
cd "$HOME/iov-ft"
gguf-venv/bin/python llama.cpp/convert_hf_to_gguf.py "$SRC" --outtype bf16 --outfile "$OUT_WSL/$NAME-bf16.gguf" > "$OUT_WSL/$NAME-convert.log" 2>&1
echo "convert exit=$?"
llama.cpp/build/bin/llama-quantize "$OUT_WSL/$NAME-bf16.gguf" "$OUT_WSL/$NAME-q4_k_m.gguf" Q4_K_M > "$OUT_WSL/$NAME-quantize.log" 2>&1
echo "quantize exit=$?"
cp "$OUT_WSL/$NAME-q4_k_m.gguf" "$OUT_WIN/" && echo "copied $(du -h "$OUT_WIN/$NAME-q4_k_m.gguf" | cut -f1)"
rm -f "$OUT_WSL/$NAME-bf16.gguf"
