"""T31 fine-tuning feasibility trial: QLoRA memory and speed, and inference speed, for Qwen3.5-9B on this GPU.

Run with the separate environment (artifacts/local/ft-venv). Uses real requests and recorded responses from the
relay_train baseline run (T10-20261118T203256089133Z) only for sequence lengths; no labels are read and nothing is
trained to a target. Steps: token-length distribution of specialist and single-agent prompts; 4-bit NF4 load;
LoRA training steps at a typical specialist length and at the longest single-agent length; greedy generation of one
specialist answer with the adapter attached. Measures peak GPU memory, seconds per step and tokens per second.
"""

import argparse
import glob
import json
from pathlib import Path
import statistics
import time

import torch
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

ROOT = Path(__file__).resolve().parents[1]


def samples(run_dir, limit):
    specialist, single = [], []
    for path in sorted(glob.glob(str(run_dir / "records" / "*.json"))):
        record = json.loads(Path(path).read_text(encoding="utf-8"))
        if record["agent_calls"] == 0 or record["method"] == "verifier_off":
            continue
        trace = json.loads((run_dir / "cases" / record["case_key"] / f"attempt_{record['attempt']:06d}" / "trace.json").read_text(encoding="utf-8"))
        if record["method"] == "single_agent" and len(single) < limit:
            # Single-agent traces keep the parsed report, not the raw text; re-serialising it gives an answer of
            # realistic length (the recorded completion_tokens are about 300).
            single.append((trace["request"]["messages"], json.dumps(trace.get("report") or {}, indent=2)))
        elif record["method"] == "collaborative" and len(specialist) < limit:
            for attempt in trace["attempts"]:
                t = attempt.get("trace") or {}
                if "request" in t:
                    specialist.append((t["request"]["messages"], t.get("response_content") or ""))
    return specialist, single


def encode(tokenizer, messages, completion):
    prompt = tokenizer.apply_chat_template(messages, add_generation_prompt=True, tokenize=False, enable_thinking=False)
    p = tokenizer(prompt, add_special_tokens=False)["input_ids"]
    c = tokenizer(completion + tokenizer.eos_token, add_special_tokens=False)["input_ids"]
    return p, c


def answer_only_loss(model, x, n_prompt):
    """Cross-entropy over the answer tokens only: logits are computed for the last n_answer + 1 positions instead
    of every position, so the vocabulary-sized score table covers about 330 tokens, not the whole prompt."""
    n_answer = x.shape[1] - n_prompt
    logits = model(input_ids=x, logits_to_keep=n_answer + 1).logits[:, :-1, :].float()
    return torch.nn.functional.cross_entropy(logits.reshape(-1, logits.shape[-1]), x[:, n_prompt:].reshape(-1))


def train_steps(model, optimizer, ids, n_prompt, steps, loss_mode="full"):
    x = torch.tensor([ids], device="cuda")
    labels = x.clone()
    labels[:, :n_prompt] = -100
    times = []
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    for _ in range(steps):
        torch.cuda.synchronize()
        start = time.perf_counter()
        loss = answer_only_loss(model, x, n_prompt) if loss_mode == "answer_only" else model(input_ids=x, labels=labels).loss
        loss.backward()
        optimizer.step()
        optimizer.zero_grad(set_to_none=True)
        torch.cuda.synchronize()
        times.append(time.perf_counter() - start)
    return {"tokens": len(ids), "seconds_per_step": [round(t, 2) for t in times],
            "steady_seconds_per_step": round(statistics.median(times[1:] or times), 2),
            "tokens_per_second": round(len(ids) / statistics.median(times[1:] or times), 1),
            "peak_memory_gib": round(torch.cuda.max_memory_allocated() / 2**30, 2),
            "peak_reserved_gib": round(torch.cuda.max_memory_reserved() / 2**30, 2), "loss_mode": loss_mode,
            "last_loss": round(float(loss), 4)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, default=ROOT / "artifacts/local/models/Qwen3.5-9B")
    parser.add_argument("--run-dir", type=Path, default=ROOT / "artifacts/local/runs/rule_baseline_check300")
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts/dev/ft_trial/report.json")
    parser.add_argument("--steps", type=int, default=4)
    parser.add_argument("--rank", type=int, default=16)
    parser.add_argument("--train-cases", default="specialist_typical,single_agent_longest",
                        help="comma-separated subset of specialist_typical, single_agent_longest; empty skips training")
    parser.add_argument("--note", default="")
    parser.add_argument("--loss", choices=("full", "answer_only"), default="full")
    parser.add_argument("--skip-inference", action="store_true")
    args = parser.parse_args()
    report = {"model_dir": args.model_dir.name, "torch": torch.__version__, "gpu": torch.cuda.get_device_name(0), "note": args.note}
    tokenizer = AutoTokenizer.from_pretrained(args.model_dir)
    specialist, single = samples(args.run_dir, 60)
    enc_s = [encode(tokenizer, m, c) for m, c in specialist]
    enc_b = [encode(tokenizer, m, c) for m, c in single]
    lengths = lambda enc: sorted(len(p) + len(c) for p, c in enc)
    report["token_lengths"] = {name: {"n": len(v), "median": v[len(v) // 2], "max": v[-1], "completion_median": sorted(len(c) for _, c in enc)[len(enc) // 2]}
                               for name, enc, v in (("specialist", enc_s, lengths(enc_s)), ("single_agent", enc_b, lengths(enc_b)))}
    print(json.dumps(report["token_lengths"]))
    start = time.perf_counter()
    quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16,
                               bnb_4bit_use_double_quant=True)
    model = AutoModelForCausalLM.from_pretrained(args.model_dir, quantization_config=quant, dtype=torch.bfloat16, device_map={"": 0})
    report["load"] = {"class": type(model).__name__, "seconds": round(time.perf_counter() - start, 1),
                      "memory_gib": round(torch.cuda.memory_allocated() / 2**30, 2)}
    print(report["load"])
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    lora = LoraConfig(r=args.rank, lora_alpha=2 * args.rank, lora_dropout=0.0, task_type="CAUSAL_LM",
                      target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"])
    model = get_peft_model(model, lora)
    trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
    report["lora"] = {"rank": args.rank, "trainable_parameters": trainable}
    optimizer = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=1e-5)
    typical = sorted(enc_s, key=lambda e: len(e[0]) + len(e[1]))[len(enc_s) // 2]
    longest = max(enc_b, key=lambda e: len(e[0]) + len(e[1]))
    model.train()
    report["train"] = {}
    wanted = [n for n in args.train_cases.split(",") if n]
    for name, (p, c) in (("specialist_typical", typical), ("single_agent_longest", longest)):
        if name not in wanted:
            continue
        try:
            report["train"][name] = train_steps(model, optimizer, p + c, len(p), args.steps, args.loss)
        except torch.OutOfMemoryError as error:
            report["train"][name] = {"tokens": len(p) + len(c), "error": "out_of_memory", "detail": str(error)[:300]}
            torch.cuda.empty_cache()
        print(name, report["train"][name])
    if args.skip_inference:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
        return
    model.eval()
    p, _ = typical
    x = torch.tensor([p], device="cuda")
    with torch.no_grad():
        torch.cuda.synchronize()
        start = time.perf_counter()
        model(input_ids=x)
        torch.cuda.synchronize()
        prefill = time.perf_counter() - start
        start = time.perf_counter()
        out = model.generate(input_ids=x, max_new_tokens=400, do_sample=False)
        torch.cuda.synchronize()
        total = time.perf_counter() - start
    new = out.shape[1] - x.shape[1]
    text = tokenizer.decode(out[0, x.shape[1]:], skip_special_tokens=True)
    try:
        json.loads(text)
        parses = True
    except ValueError:
        parses = False
    report["inference"] = {"prompt_tokens": len(p), "prefill_seconds": round(prefill, 2), "new_tokens": int(new),
                           "generate_seconds": round(total, 2), "decode_tokens_per_second": round(new / max(total - prefill, 1e-6), 1),
                           "output_parses_as_json_without_schema_constraint": parses, "output_head": text[:300]}
    print(report["inference"])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
