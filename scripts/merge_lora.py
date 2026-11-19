"""T32: merge a trained LoRA adapter into the bf16 base on CPU and save a full HF model directory for GGUF conversion.
The adapter was trained over a 4-bit NF4 base; merging into bf16 weights is the standard QLoRA export path."""

import argparse
from pathlib import Path
import shutil

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--adapter", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    model = AutoModelForCausalLM.from_pretrained(args.base, dtype=torch.bfloat16, device_map={"": "cpu"}, low_cpu_mem_usage=True)
    model = PeftModel.from_pretrained(model, args.adapter).merge_and_unload()
    model.save_pretrained(args.output, safe_serialization=True, max_shard_size="5GB")
    # Copy the base tokenizer files verbatim: re-saving with transformers 5.x writes tokenizer_class
    # "Qwen3_5Tokenizer", which the llama.cpp converter environment cannot load (ft1 convert failure, 19 Nov).
    for name in ("tokenizer.json", "tokenizer_config.json", "vocab.json", "merges.txt",
                 "chat_template.jinja", "preprocessor_config.json", "video_preprocessor_config.json"):
        if (args.base / name).exists():
            shutil.copy2(args.base / name, args.output / name)
    print("merged ->", args.output)


if __name__ == "__main__":
    main()
