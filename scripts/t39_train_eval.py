"""T39 bf16 LoRA fine-tuning & exact-logprob evaluation on H100 (declared in artifacts/dev/t39_bf16_logprob/declaration.json).

Trains one pure-bf16 LoRA adapter for a single task in {link, congestion, mobility, witness, single_agent}
on the 70 fit-train relays of relay_train, selects the best epoch by exact 6-way log-loss on the 18
disjoint fit-calibration relays, and writes exact bf16 6-class softmax probabilities for fit-cal and
all 3,247 held-out relay_train check-half windows (plus live greedy citation verification on a 60-window check sample).
Never reads relay_validation or any test partition.
"""

import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
import random
import sys
import time

import numpy as np
from sklearn.metrics import f1_score, log_loss
import torch
import torch.nn.functional as F
from peft import LoraConfig, PeftModel, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer, get_cosine_schedule_with_warmup

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.evidence import ROLES  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402
from t39_views import (  # noqa: E402
    CLASS_CODES,
    CODE_TO_DIAGNOSIS,
    FORBIDDEN,
    LABEL_TO_CODE,
    build_single_agent_messages,
    build_specialist_messages,
    own_view_citations_target,
    verify_provenance_citations,
)
from train_analysis import scoring_side  # noqa: E402

CLASSES3 = ["benign", "insufficient_evidence", "malicious"]
CODE_TO_IDX = {c: i for i, c in enumerate(CLASS_CODES)}


def split_relays(archive, halves_path, seed=39, cal_count=18):
    """Deterministically split the 88 fit-half relays into 70 fit_train and 18 fit_cal relays."""
    halves = json.loads(Path(halves_path).read_text(encoding="utf-8"))
    _, relays, _ = scoring_side(archive)
    fit_relays = sorted(halves["fit_relays"])
    rng = random.Random(seed)
    shuffled = list(fit_relays)
    rng.shuffle(shuffled)
    cal_relays = set(shuffled[:cal_count])
    train_relays = set(shuffled[cal_count:])
    return halves["case_half"], relays, train_relays, cal_relays


def build_examples(archive, task, halves_path, tokenizer, class_ids):
    case_half, relays, train_relays, cal_relays = split_relays(archive, halves_path)
    truth = {t["case_id"]: t for t in load_truth(archive, TRAIN_SPLIT)}
    splits = {"train": [], "cal": [], "check": []}
    for case in iter_cases(archive, TRAIN_SPLIT):
        if case.status == "invalid_input":
            continue
        cid = case.case_id
        if case_half[cid] == "check":
            bucket = "check"
        elif relays[cid] in cal_relays:
            bucket = "cal"
        else:
            bucket = "train"
        if task == "single_agent":
            views, messages = build_single_agent_messages(case)
            cites = own_view_citations_target(views["witness"], "witness")[:2] + own_view_citations_target(views["congestion"], "congestion")[:1]
            view_obj = views
        else:
            view_obj, messages = build_specialist_messages(case, task)
            cites = own_view_citations_target(view_obj, task)
        prompt_text = tokenizer.apply_chat_template(
            messages, add_generation_prompt=True, tokenize=False, enable_thinking=False
        )
        for bad in FORBIDDEN:
            if bad in prompt_text:
                raise AssertionError(f"Forbidden label text {bad!r} in prompt for {cid}")
        p_ids = tokenizer(prompt_text, add_special_tokens=False)["input_ids"]
        label = truth[cid]["detailed_label"]
        code = LABEL_TO_CODE[label]
        y_idx = CODE_TO_IDX[code]
        payload = json.dumps({"citations": cites, "rationale": f"{task} assessment based on cited own-view observations."}, separators=(",", ":"))
        rest_ids = tokenizer("\n" + payload + tokenizer.eos_token, add_special_tokens=False)["input_ids"]
        c_ids = [class_ids[y_idx]] + rest_ids
        splits[bucket].append({
            "case_id": cid,
            "relay": relays[cid],
            "detailed_label": label,
            "diagnosis": truth[cid]["diagnosis"],
            "y_idx": y_idx,
            "code": code,
            "p_ids": p_ids,
            "c_ids": c_ids,
            "prompt_text": prompt_text,
            "view": view_obj if bucket == "check" else None,
        })
    return splits


def collate_train(batch, pad_id):
    """Left-pad so every completion sits at the right edge, allowing logits_to_keep = max_comp + 1."""
    seqs = [ex["p_ids"] + ex["c_ids"] for ex in batch]
    max_len = max(len(s) for s in seqs)
    max_comp = max(len(ex["c_ids"]) for ex in batch)
    keep = max_comp + 1
    B = len(batch)
    input_ids = torch.full((B, max_len), pad_id, dtype=torch.long)
    attn_mask = torch.zeros((B, max_len), dtype=torch.long)
    lm_targets = torch.full((B, keep), -100, dtype=torch.long)
    pos0 = torch.zeros(B, dtype=torch.long)
    y_cls = torch.zeros(B, dtype=torch.long)
    for i, ex in enumerate(batch):
        p, c = ex["p_ids"], ex["c_ids"]
        seq = p + c
        L = len(seq)
        offset = max_len - L
        input_ids[i, offset:] = torch.tensor(seq, dtype=torch.long)
        attn_mask[i, offset:] = 1
        pos0[i] = keep - len(c) - 1
        y_cls[i] = ex["y_idx"]
        # Auxiliary LM targets on completion tokens 1..len(c)-1 (aligned to the last `keep` positions)
        if len(c) > 1:
            lm_targets[i, keep - len(c) + 1 : keep] = torch.tensor(c[1:], dtype=torch.long)
    return input_ids, attn_mask, pos0, y_cls, lm_targets, keep


@torch.no_grad()
def predict_probs(model, examples, class_ids_t, pad_id, batch_size=32):
    model.eval()
    # Sort by prompt length for minimal padding, LEFT-pad so every prompt ends at index -1, and pass logits_to_keep=1.
    order = sorted(range(len(examples)), key=lambda i: len(examples[i]["p_ids"]))
    probs_out = np.zeros((len(examples), len(CLASS_CODES)), dtype=np.float64)
    logits_out = np.zeros((len(examples), len(CLASS_CODES)), dtype=np.float64)
    for start in range(0, len(order), batch_size):
        idxs = order[start : start + batch_size]
        seqs = [examples[i]["p_ids"] for i in idxs]
        max_len = max(len(s) for s in seqs)
        B = len(seqs)
        input_ids = torch.full((B, max_len), pad_id, dtype=torch.long, device="cuda")
        attn_mask = torch.zeros((B, max_len), dtype=torch.long, device="cuda")
        for b, s in enumerate(seqs):
            L = len(s)
            input_ids[b, max_len - L :] = torch.tensor(s, dtype=torch.long, device="cuda")
            attn_mask[b, max_len - L :] = 1
        out = model(input_ids=input_ids, attention_mask=attn_mask, use_cache=False, logits_to_keep=1)
        cls_logits = out.logits[:, -1, :][:, class_ids_t].float()
        cls_probs = F.softmax(cls_logits, dim=-1).cpu().numpy()
        cls_logits_np = cls_logits.cpu().numpy()
        for b, orig_i in enumerate(idxs):
            probs_out[orig_i] = cls_probs[b]
            logits_out[orig_i] = cls_logits_np[b]
    return probs_out, logits_out


def probs_to_metrics(examples, probs):
    y6 = np.array([ex["y_idx"] for ex in examples])
    ll = float(log_loss(y6, np.clip(probs, 1e-7, 1.0), labels=list(range(len(CLASS_CODES)))))
    acc6 = float((probs.argmax(axis=1) == y6).mean())
    # Map 6-class probs to 3-class probs: benign = N+L+C, insuff = U, mal = B+S
    p3 = np.column_stack([
        probs[:, 0] + probs[:, 1] + probs[:, 2],
        probs[:, 5],
        probs[:, 3] + probs[:, 4],
    ])
    y3 = np.array([ex["diagnosis"] for ex in examples])
    pred3 = np.array([CLASSES3[i] for i in p3.argmax(axis=1)])
    f1 = float(f1_score(y3, pred3, labels=CLASSES3, average="macro", zero_division=0))
    ben = y3 == "benign"
    mal = y3 == "malicious"
    fa = int(((pred3 == "malicious") & ben).sum())
    md = int(((pred3 == "malicious") & mal).sum())
    return {
        "log_loss_6": round(ll, 5),
        "acc_6": round(acc6, 4),
        "macro_f1_3": round(f1, 4),
        "fa": f"{fa}/{int(ben.sum())} ({100*fa/max(int(ben.sum()),1):.2f}%)",
        "mal_rec": f"{md}/{int(mal.sum())} ({100*md/max(int(mal.sum()),1):.1f}%)",
    }


@torch.no_grad()
def verify_generation_fidelity(model, tokenizer, examples, probs, task, sample_per_label=10):
    """Run real greedy generation on a stratified check sample to verify token-0 fidelity and citation validity."""
    model.eval()
    by_lbl = defaultdict(list)
    for i, ex in enumerate(examples):
        by_lbl[ex["detailed_label"]].append(i)
    rng = random.Random(39)
    chosen = []
    for lbl in sorted(by_lbl):
        pool = list(by_lbl[lbl])
        rng.shuffle(pool)
        chosen.extend(pool[:sample_per_label])
    token0_match = 0
    json_ok = 0
    cite_all_valid = 0
    for i in chosen:
        ex = examples[i]
        ids = torch.tensor([ex["p_ids"]], dtype=torch.long, device="cuda")
        gen = model.generate(input_ids=ids, max_new_tokens=220, do_sample=False, pad_token_id=tokenizer.eos_token_id)
        text = tokenizer.decode(gen[0, len(ex["p_ids"]):], skip_special_tokens=True).strip()
        pred_code = CLASS_CODES[int(probs[i].argmax())]
        if text.startswith(pred_code):
            token0_match += 1
        lines = text.splitlines()
        if len(lines) >= 2:
            try:
                obj = json.loads("\n".join(lines[1:]))
                json_ok += 1
                cites = obj.get("citations", [])
                if task == "single_agent":
                    ok_all = all(
                        any(verify_provenance_citations(ex["view"][r], [c])["all_valid"] for r in ROLES)
                        for c in cites
                    ) and len(cites) > 0
                else:
                    ok_all = verify_provenance_citations(ex["view"], cites)["all_valid"]
                if ok_all:
                    cite_all_valid += 1
            except Exception:
                pass
    n = len(chosen)
    return {
        "sampled": n,
        "token0_greedy_matches_forward_argmax": f"{token0_match}/{n}",
        "valid_json": f"{json_ok}/{n}",
        "all_citations_verified_own_view": f"{cite_all_valid}/{n}",
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--task", choices=(*ROLES, "single_agent"), required=True)
    ap.add_argument("--model-id", default="Qwen/Qwen3.5-9B")
    ap.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    ap.add_argument("--halves", type=Path, default=ROOT / "artifacts/dev/train_analysis_v1/relay_halves.json")
    ap.add_argument("--output-dir", type=Path, required=True)
    ap.add_argument("--epochs", type=int, default=4)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--alpha", type=int, default=32)
    ap.add_argument("--dropout", type=float, default=0.05)
    ap.add_argument("--aux-weight", type=float, default=0.1)
    ap.add_argument("--micro-batch", type=int, default=4)
    ap.add_argument("--effective-batch", type=int, default=16)
    ap.add_argument("--eval-batch", type=int, default=16)
    ap.add_argument("--seed", type=int, default=39)
    ap.add_argument("--verify-gen-per-label", type=int, default=10)
    args = ap.parse_args()

    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    torch.cuda.manual_seed_all(args.seed)

    t0 = time.perf_counter()
    tokenizer = AutoTokenizer.from_pretrained(args.model_id)
    pad_id = tokenizer.pad_token_id if tokenizer.pad_token_id is not None else tokenizer.eos_token_id
    class_ids = []
    for code in CLASS_CODES:
        toks = tokenizer.encode(code, add_special_tokens=False)
        if len(toks) != 1:
            raise RuntimeError(f"Class code {code!r} tokenized to {toks}, expected 1 token")
        class_ids.append(toks[0])
    class_ids_t = torch.tensor(class_ids, dtype=torch.long, device="cuda")

    splits = build_examples(args.archive, args.task, args.halves, tokenizer, class_ids)
    print(json.dumps({
        "task": args.task,
        "train": len(splits["train"]),
        "cal": len(splits["cal"]),
        "check": len(splits["check"]),
        "max_prompt_tok_train": max(len(x["p_ids"]) for x in splits["train"]),
        "med_prompt_tok_train": int(np.median([len(x["p_ids"]) for x in splits["train"]])),
    }), flush=True)

    base = AutoModelForCausalLM.from_pretrained(
        args.model_id, dtype=torch.bfloat16, device_map={"": 0}, attn_implementation="sdpa"
    )
    base.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    base.enable_input_require_grads()
    lora_cfg = LoraConfig(
        r=args.rank,
        lora_alpha=args.alpha,
        lora_dropout=args.dropout,
        task_type="CAUSAL_LM",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    )
    model = get_peft_model(base, lora_cfg)
    params = [p for p in model.parameters() if p.requires_grad]

    accum = max(1, args.effective_batch // args.micro_batch)
    steps_per_epoch = math.ceil(math.ceil(len(splits["train"]) / args.micro_batch) / accum)
    total_steps = steps_per_epoch * args.epochs
    optimizer = torch.optim.AdamW(params, lr=args.lr, weight_decay=0.01)
    scheduler = get_cosine_schedule_with_warmup(optimizer, max(5, total_steps // 10), total_steps)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    best_dir = args.output_dir / "best_adapter"
    best_cal_ll = float("inf")
    best_epoch = 0
    history = []

    torch.cuda.reset_peak_memory_stats()
    for epoch in range(1, args.epochs + 1):
        model.train()
        # Length-bucketed mini-batches shuffled each epoch for speed + randomness
        train_list = list(splits["train"])
        random.Random(args.seed + epoch).shuffle(train_list)
        # Sort within chunks of 64 to cut padding while preserving shuffle diversity
        micros = []
        for c0 in range(0, len(train_list), 64):
            chunk = sorted(train_list[c0 : c0 + 64], key=lambda x: len(x["p_ids"]) + len(x["c_ids"]))
            for j in range(0, len(chunk), args.micro_batch):
                micros.append(chunk[j : j + args.micro_batch])
        random.Random(args.seed + 100 + epoch).shuffle(micros)

        ep_cls_sum, ep_lm_sum, ep_n = 0.0, 0.0, 0
        optimizer.zero_grad(set_to_none=True)
        for mi, mb in enumerate(micros):
            input_ids, attn_mask, pos0, y_cls, lm_targets, keep = collate_train(mb, pad_id)
            input_ids, attn_mask = input_ids.cuda(), attn_mask.cuda()
            pos0, y_cls, lm_targets = pos0.cuda(), y_cls.cuda(), lm_targets.cuda()
            out = model(input_ids=input_ids, attention_mask=attn_mask, use_cache=False, logits_to_keep=keep)
            logits = out.logits
            B = input_ids.size(0)
            cls_logits = logits[torch.arange(B, device="cuda"), pos0, :][:, class_ids_t].float()
            loss_cls = F.cross_entropy(cls_logits, y_cls)
            if args.aux_weight > 0:
                shift_targets = lm_targets[:, 1:]
                valid_mask = shift_targets != -100
                if valid_mask.any():
                    loss_lm = F.cross_entropy(logits[:, :-1, :][valid_mask].float(), shift_targets[valid_mask])
                else:
                    loss_lm = torch.tensor(0.0, device="cuda")
                loss = loss_cls + args.aux_weight * loss_lm
            else:
                loss_lm = torch.tensor(0.0, device="cuda")
                loss = loss_cls
            (loss / accum).backward()
            ep_cls_sum += float(loss_cls) * B
            ep_lm_sum += float(loss_lm) * B
            ep_n += B
            if (mi + 1) % accum == 0 or (mi + 1) == len(micros):
                torch.nn.utils.clip_grad_norm_(params, 1.0)
                optimizer.step()
                scheduler.step()
                optimizer.zero_grad(set_to_none=True)

        cal_probs, _ = predict_probs(model, splits["cal"], class_ids_t, pad_id, args.eval_batch)
        cal_m = probs_to_metrics(splits["cal"], cal_probs)
        rec = {
            "epoch": epoch,
            "train_cls_loss": round(ep_cls_sum / ep_n, 5),
            "train_lm_loss": round(ep_lm_sum / ep_n, 5),
            "cal": cal_m,
            "elapsed_s": round(time.perf_counter() - t0, 1),
            "peak_gib": round(torch.cuda.max_memory_allocated() / 2**30, 2),
        }
        history.append(rec)
        print(json.dumps(rec), flush=True)
        if cal_m["log_loss_6"] < best_cal_ll:
            best_cal_ll = cal_m["log_loss_6"]
            best_epoch = epoch
            model.save_pretrained(best_dir)
            tokenizer.save_pretrained(best_dir)

    # Reload best calibration-selected adapter and score cal + check ONCE in exact bf16.
    del model
    torch.cuda.empty_cache()
    base = AutoModelForCausalLM.from_pretrained(
        args.model_id, dtype=torch.bfloat16, device_map={"": 0}, attn_implementation="sdpa"
    )
    best_model = PeftModel.from_pretrained(base, best_dir).eval()
    cal_probs, cal_logits = predict_probs(best_model, splits["cal"], class_ids_t, pad_id, args.eval_batch)
    chk_probs, chk_logits = predict_probs(best_model, splits["check"], class_ids_t, pad_id, args.eval_batch)
    cal_m = probs_to_metrics(splits["cal"], cal_probs)
    chk_m = probs_to_metrics(splits["check"], chk_probs)

    gen_check = {}
    if args.verify_gen_per_label > 0:
        gen_check = verify_generation_fidelity(best_model, tokenizer, splits["check"], chk_probs, args.task, args.verify_gen_per_label)

    for fname, exs, pr, lg in (("cal_probs.jsonl", splits["cal"], cal_probs, cal_logits),
                               ("check_probs.jsonl", splits["check"], chk_probs, chk_logits)):
        with (args.output_dir / fname).open("w", encoding="utf-8", newline="\n") as fh:
            for ex, p_row, l_row in zip(exs, pr, lg):
                fh.write(json.dumps({
                    "case_id": ex["case_id"],
                    "relay": ex["relay"],
                    "detailed_label": ex["detailed_label"],
                    "diagnosis": ex["diagnosis"],
                    "probs": {c: round(float(v), 6) for c, v in zip(CLASS_CODES, p_row)},
                    "logits": {c: round(float(v), 5) for c, v in zip(CLASS_CODES, l_row)},
                }) + "\n")

    summary = {
        "task": args.task,
        "model_id": args.model_id,
        "best_epoch": best_epoch,
        "best_cal_log_loss_6": best_cal_ll,
        "cal_metrics": cal_m,
        "check_metrics_standalone": chk_m,
        "generation_fidelity_check": gen_check,
        "total_seconds": round(time.perf_counter() - t0, 1),
        "peak_memory_gib": round(torch.cuda.max_memory_allocated() / 2**30, 2),
        "history": history,
        "args": {k: str(v) for k, v in vars(args).items()},
    }
    (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    print("FINAL:", json.dumps({k: summary[k] for k in ("task", "best_epoch", "cal_metrics", "check_metrics_standalone", "generation_fidelity_check", "total_seconds")}), flush=True)


if __name__ == "__main__":
    main()
