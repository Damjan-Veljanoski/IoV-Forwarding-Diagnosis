"""T32 QLoRA training for the first fine-tuning run (declared in artifacts/dev/ft1/declaration.json). Runs in WSL.

Answer-only loss (logits only for the completion tokens), gradient checkpointing, 4-bit NF4 base, LoRA on all
attention and MLP projections. Examples are grouped by length so a micro-batch holds similar lengths (padding is
masked). --benchmark N runs N optimizer steps on the longest examples and reports speed and peak memory without
saving anything. Examples longer than --max-tokens are skipped and counted, never truncated.
"""

import argparse
import json
import math
from pathlib import Path
import random
import time

import torch
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig, get_linear_schedule_with_warmup


def encode(tokenizer, example):
    prompt = tokenizer.apply_chat_template(example["messages"], add_generation_prompt=True, tokenize=False, enable_thinking=False)
    p = tokenizer(prompt, add_special_tokens=False)["input_ids"]
    c = tokenizer(example["completion"] + tokenizer.eos_token, add_special_tokens=False)["input_ids"]
    return p, c


def batch_loss(model, batch, pad_id):
    """Right-padded batch; loss over completion tokens only, logits kept for the completion window only."""
    width = max(len(p) + len(c) for p, c in batch)
    keep = max(len(c) for _, c in batch) + 1
    ids = torch.full((len(batch), width), pad_id, dtype=torch.long)
    mask = torch.zeros((len(batch), width), dtype=torch.long)
    targets = torch.full((len(batch), keep - 1), -100, dtype=torch.long)
    for i, (p, c) in enumerate(batch):
        # Left-align the prompt so every completion ends at the same right edge of the logits window.
        offset = width - len(p) - len(c)
        ids[i, offset:offset + len(p) + len(c)] = torch.tensor(p + c)
        mask[i, offset:] = 1
        targets[i, keep - 1 - len(c):] = torch.tensor(c)
    ids, mask, targets = ids.cuda(), mask.cuda(), targets.cuda()
    # Without padding, pass no mask: SDPA can then use its causal flash / memory-efficient kernel instead of
    # materialising a full attention matrix (which ran out of memory at 8,892 tokens).
    unpadded = bool(mask.all())
    logits = model(input_ids=ids, attention_mask=None if unpadded else mask, logits_to_keep=keep).logits[:, :-1, :].float()
    loss = torch.nn.functional.cross_entropy(logits.reshape(-1, logits.shape[-1]), targets.reshape(-1), ignore_index=-100, reduction="sum")
    return loss, int((targets != -100).sum())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--rank", type=int, default=16)
    parser.add_argument("--alpha", type=int, default=32)
    parser.add_argument("--dropout", type=float, default=0.05)
    parser.add_argument("--lr", type=float, default=1e-4)
    parser.add_argument("--warmup", type=int, default=20)
    parser.add_argument("--micro-batch", type=int, default=1)
    parser.add_argument("--effective-batch", type=int, default=8)
    parser.add_argument("--epochs", type=float, default=1.0)
    parser.add_argument("--max-tokens", type=int, default=9200)
    parser.add_argument("--attn", default="sdpa")
    parser.add_argument("--seed", type=int, default=32)
    parser.add_argument("--benchmark", type=int, default=0)
    parser.add_argument("--benchmark-task", default="")
    parser.add_argument("--no-math-sdp", action="store_true", help="forbid the SDPA math fallback (full attention matrix)")
    parser.add_argument("--repeat-kv-sdpa", action="store_true", help="repeat key/value heads instead of the GQA shortcuts in SDPA")
    args = parser.parse_args()
    random.seed(args.seed); torch.manual_seed(args.seed)
    if args.no_math_sdp:
        torch.backends.cuda.enable_math_sdp(False)
    if args.repeat_kv_sdpa:
        # Qwen3.5 full attention is grouped-query (16 query, 4 key/value heads, head_dim 256). transformers' GQA
        # shortcuts (enable_gqa or folding query heads) leave only the math SDPA kernel on an RTX 3090, which builds
        # the full attention matrix. Repeating key/value heads lets the memory-efficient kernel run instead.
        import transformers.integrations.sdpa_attention as sdpa_module
        sdpa_module.use_gqa_in_sdpa = lambda *a, **k: False
    tokenizer = AutoTokenizer.from_pretrained(args.model_dir)
    pad_id = tokenizer.pad_token_id if tokenizer.pad_token_id is not None else tokenizer.eos_token_id
    rows = [json.loads(line) for line in args.data.read_text(encoding="utf-8").splitlines()]
    if args.benchmark_task:
        rows = [r for r in rows if r["task"] == args.benchmark_task]
    encoded, skipped = [], 0
    for r in rows:
        p, c = encode(tokenizer, r)
        if len(p) + len(c) > args.max_tokens:
            skipped += 1
            continue
        encoded.append((p, c, r["task"]))
    log = {"examples": len(encoded), "skipped_over_max_tokens": skipped, "args": {k: str(v) for k, v in vars(args).items()}}
    quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16, bnb_4bit_use_double_quant=True)
    model = AutoModelForCausalLM.from_pretrained(args.model_dir, quantization_config=quant, dtype=torch.bfloat16,
                                                 device_map={"": 0}, attn_implementation=args.attn)
    log["attn_implementation"] = getattr(model.config, "_attn_implementation", None)
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True,
                                            gradient_checkpointing_kwargs={"use_reentrant": False})
    model = get_peft_model(model, LoraConfig(r=args.rank, lora_alpha=args.alpha, lora_dropout=args.dropout, task_type="CAUSAL_LM",
                                             target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]))
    params = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(params, lr=args.lr, weight_decay=0.0)
    # Length-grouped micro-batches, shuffled at batch level.
    if args.benchmark:
        order = sorted(encoded, key=lambda e: -(len(e[0]) + len(e[1])))[: args.benchmark * args.effective_batch]
    else:
        order = sorted(encoded, key=lambda e: len(e[0]) + len(e[1]))
    micro = [order[i:i + args.micro_batch] for i in range(0, len(order), args.micro_batch)]
    if not args.benchmark:
        random.shuffle(micro)
        micro = micro * int(math.ceil(args.epochs))
        micro = micro[: int(len(micro) / math.ceil(args.epochs) * args.epochs)]
    accum = max(1, args.effective_batch // args.micro_batch)
    steps = math.ceil(len(micro) / accum)
    scheduler = get_linear_schedule_with_warmup(optimizer, min(args.warmup, steps // 10 + 1), steps)
    model.train()
    torch.cuda.reset_peak_memory_stats()
    start = time.perf_counter()
    history, tokens_seen, loss_sum, tok_sum = [], 0, 0.0, 0
    for i, mb in enumerate(micro):
        loss, n = batch_loss(model, [(p, c) for p, c, _ in mb], pad_id)
        (loss / max(n, 1) / accum).backward()
        loss_sum += float(loss); tok_sum += n
        tokens_seen += sum(len(p) + len(c) for p, c, _ in mb)
        if (i + 1) % accum == 0 or i + 1 == len(micro):
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            optimizer.step(); scheduler.step(); optimizer.zero_grad(set_to_none=True)
            step = (i + 1 + accum - 1) // accum
            elapsed = time.perf_counter() - start
            entry = {"step": step, "of": steps, "loss": round(loss_sum / max(tok_sum, 1), 4), "lr": scheduler.get_last_lr()[0],
                     "elapsed_s": round(elapsed, 1), "tokens_per_s": round(tokens_seen / elapsed, 1),
                     "peak_gib": round(torch.cuda.max_memory_allocated() / 2**30, 2)}
            history.append(entry); loss_sum, tok_sum = 0.0, 0
            if step % 10 == 0 or step == steps or args.benchmark:
                print(json.dumps(entry), flush=True)
    log.update(steps=steps, seconds=round(time.perf_counter() - start, 1), tokens_seen=tokens_seen,
               peak_memory_gib=round(torch.cuda.max_memory_allocated() / 2**30, 2), history=history)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    if not args.benchmark:
        model.save_pretrained(args.output_dir / "adapter")
        tokenizer.save_pretrained(args.output_dir / "adapter")
    (args.output_dir / ("benchmark.json" if args.benchmark else "train_log.json")).write_text(json.dumps(log, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in log.items() if k != "history"}), flush=True)


if __name__ == "__main__":
    main()
