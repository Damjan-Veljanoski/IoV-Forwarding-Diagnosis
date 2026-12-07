#!/usr/bin/env bash
# T32: merge the saved ft1 adapter into the bf16 base and convert to Q4_K_M GGUF (re-run after the first export failed
# on the re-saved tokenizer config). Keeps the merged directory if conversion fails.
set -u
cd /mnt/c/Users/USER/Desktop/IoV-Fresh
export PYTHONUNBUFFERED=1
PY="$HOME/iov-ft/.venv/bin/python"; M="$HOME/iov-ft/models/Qwen3.5-9B"; OUT="$HOME/iov-ft/runs/ft1"
rm -rf "$OUT/merged"
"$PY" scripts/merge_lora.py --base "$M" --adapter "$OUT/adapter" --output "$OUT/merged" > artifacts/local/ft1_merge.log 2>&1
echo "merge exit=$?"
grep -o '"architectures"[^]]*]' "$M/config.json" "$OUT/merged/config.json"
grep -o '"tokenizer_class"[^,]*' "$OUT/merged/tokenizer_config.json"
bash scripts/wsl_to_gguf.sh "$OUT/merged" ft1
if [ -f artifacts/local/ollama_import/ft1-q4_k_m.gguf ]; then rm -rf "$OUT/merged"; else echo "kept $OUT/merged"; fi
echo "ft1 export done"
