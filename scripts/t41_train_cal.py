"""T41 Stage 1: Train one bf16 LoRA model on exact 142 Train_R relays and score 35 Cal_R relays.

STRICT DATA BOUNDARY:
- Reads ONLY relay_train from DEFAULT_ARCHIVE via the committed split_manifest.json.
- NEVER opens relay_validation or any test split.
- Saves LoRA adapter + deterministic SHA-256 hashes, Cal_R exact 6-way logprobs, and
  60-window live greedy generation provenance check (max_new_tokens=300, tol=1e-6).
"""

import argparse
from collections import defaultdict
import hashlib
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
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer, get_cosine_schedule_with_warmup

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.evidence import ROLES  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402
from scripts.train_analysis import scoring_side  # noqa: E402
from scripts.t41_views import (  # noqa: E402
    CLASS_CODES,
    LABEL_TO_CODE,
    ROLE_RATIONALE,
    build_single_agent_messages,
    build_specialist_messages,
    multi_view_citations_target,
    own_view_citations_target,
    verify_multi_view_citations,
    verify_provenance_citations,
)

CLASSES3 = ["benign", "insufficient_evidence", "malicious"]
DEFAULT_MANIFEST = ROOT / "artifacts/dev/t41_final_142_35/split_manifest.json"


def sha256_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_lines(items):
    return hashlib.sha256(("\n".join(items) + "\n").encode("utf-8")).hexdigest()


def hash_directory(dir_path):
    """Deterministic file-level and combined SHA-256 hashes for a saved adapter directory."""
    dir_path = Path(dir_path)
    files = sorted(p for p in dir_path.rglob("*") if p.is_file())
    if not files:
        raise RuntimeError(f"Adapter directory is empty: {dir_path}")
    file_hashes = {p.relative_to(dir_path).as_posix(): sha256_file(p) for p in files}
    combined = hashlib.sha256(
        json.dumps(file_hashes, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return file_hashes, combined


def load_verified_manifest(manifest_path, archive):
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    assert manifest["source_partition"] == TRAIN_SPLIT, "T41 manifest must come strictly from relay_train"
    assert sha256_lines(manifest["train_relays"]) == manifest["train_relays_sha256"]
    assert sha256_lines(manifest["cal_relays"]) == manifest["cal_relays_sha256"]
    assert sha256_lines(manifest["train_case_ids_archive"]) == manifest["train_case_ids_archive_sha256"]
    assert sha256_lines(manifest["cal_case_ids_archive"]) == manifest["cal_case_ids_archive_sha256"]
    train_rel_set = set(manifest["train_relays"])
    cal_rel_set = set(manifest["cal_relays"])
    assert len(train_rel_set) == 142 and len(cal_rel_set) == 35
    assert train_rel_set.isdisjoint(cal_rel_set), "Train_R and Cal_R relays overlap!"

    _, relays, _ = scoring_side(archive)
    truth = {t["case_id"]: t for t in load_truth(archive, TRAIN_SPLIT)}
    cases_map = {c.case_id: c for c in iter_cases(archive, TRAIN_SPLIT) if c.status != "invalid_input"}

    for cid in manifest["train_case_ids_archive"]:
        assert cid in cases_map and relays[cid] in train_rel_set
    for cid in manifest["cal_case_ids_archive"]:
        assert cid in cases_map and relays[cid] in cal_rel_set

    train_cases = [cases_map[cid] for cid in manifest["train_case_ids_archive"]]
    cal_cases = [cases_map[cid] for cid in manifest["cal_case_ids_archive"]]
    return manifest, train_cases, cal_cases, relays, truth


def encode_prompt(tokenizer, msgs):
    text = tokenizer.apply_chat_template(
        msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False
    )
    return tokenizer.encode(text, add_special_tokens=False)


def build_labeled_example(case, relay_id, truth_row, task, tokenizer, class_ids):
    lbl = truth_row["detailed_label"]
    code = LABEL_TO_CODE[lbl]
    cls_idx = CLASS_CODES.index(code)

    if task == "single_agent":
        view_obj, msgs = build_single_agent_messages(case)
        cites = multi_view_citations_target(view_obj)
    else:
        view_obj, msgs = build_specialist_messages(case, task)
        cites = own_view_citations_target(view_obj, task)

    p_ids = encode_prompt(tokenizer, msgs)
    rationale = ROLE_RATIONALE[task][code]
    json_line = json.dumps({"citations": cites, "rationale": rationale}, separators=(",", ":"))
    tail_ids = tokenizer.encode("\n" + json_line, add_special_tokens=False) + [tokenizer.eos_token_id]
    ans_ids = [class_ids[cls_idx]] + tail_ids

    return {
        "case_id": case.case_id,
        "relay": relay_id,
        "detailed_label": lbl,
        "diagnosis": truth_row["diagnosis"],
        "code": code,
        "cls_idx": cls_idx,
        "p_ids": p_ids,
        "ans_ids": ans_ids,
        "view": view_obj,
    }


def collate_train(batch, pad_id):
    """Pure left-padding so every completion sits at the right edge (clean for Qwen3.5 GatedDeltaNet)."""
    seqs = [x["p_ids"] + x["ans_ids"] for x in batch]
    max_len = max(len(s) for s in seqs)
    max_comp = max(len(x["ans_ids"]) for x in batch)
    keep = max_comp + 1
    B = len(batch)
    input_ids = torch.full((B, max_len), pad_id, dtype=torch.long)
    attn_mask = torch.zeros((B, max_len), dtype=torch.long)
    lm_targets = torch.full((B, keep), -100, dtype=torch.long)
    pos0 = torch.zeros(B, dtype=torch.long)
    cls_targets = torch.zeros(B, dtype=torch.long)
    for i, (seq, x) in enumerate(zip(seqs, batch)):
        c = x["ans_ids"]
        L = len(seq)
        offset = max_len - L
        input_ids[i, offset:] = torch.tensor(seq, dtype=torch.long)
        attn_mask[i, offset:] = 1
        pos0[i] = keep - len(c) - 1
        cls_targets[i] = x["cls_idx"]
        if len(c) > 1:
            lm_targets[i, keep - len(c) + 1 : keep] = torch.tensor(c[1:], dtype=torch.long)
    return input_ids, attn_mask, pos0, cls_targets, lm_targets, keep


def collate_eval(batch, pad_id):
    max_p = max(len(x["p_ids"]) for x in batch)
    B = len(batch)
    input_ids = torch.full((B, max_p), pad_id, dtype=torch.long)
    attn_mask = torch.zeros((B, max_p), dtype=torch.long)
    for i, x in enumerate(batch):
        p = x["p_ids"]
        p_start = max_p - len(p)
        input_ids[i, p_start:max_p] = torch.tensor(p, dtype=torch.long)
        attn_mask[i, p_start:max_p] = 1
    return input_ids, attn_mask


@torch.no_grad()
def evaluate_probs(model, examples, pad_id, class_ids_t, batch_size=32):
    model.eval()
    order = sorted(range(len(examples)), key=lambda i: len(examples[i]["p_ids"]))
    probs_out = np.zeros((len(examples), 6), dtype=np.float64)
    logits_out = np.zeros((len(examples), 6), dtype=np.float64)
    for s in range(0, len(order), batch_size):
        idxs = order[s:s + batch_size]
        batch = [examples[i] for i in idxs]
        inp, am = collate_eval(batch, pad_id)
        inp, am = inp.cuda(non_blocking=True), am.cuda(non_blocking=True)
        out = model(input_ids=inp, attention_mask=am, use_cache=False, logits_to_keep=1)
        cls_logits = out.logits[:, -1, :].index_select(-1, class_ids_t).float()
        probs = F.softmax(cls_logits, dim=-1).cpu().numpy().astype(np.float64)
        probs = probs / np.clip(probs.sum(axis=1, keepdims=True), 1e-12, None)
        lgs = cls_logits.cpu().numpy().astype(np.float64)
        for j, orig_i in enumerate(idxs):
            probs_out[orig_i] = probs[j]
            logits_out[orig_i] = lgs[j]
    return probs_out, logits_out


def compute_metrics(examples, probs):
    probs = probs / np.clip(probs.sum(axis=1, keepdims=True), 1e-12, None)
    y6 = np.array([x["cls_idx"] for x in examples])
    y3 = np.array([x["diagnosis"] for x in examples])
    ll6 = float(log_loss(y6, np.clip(probs, 1e-7, 1.0), labels=list(range(6))))
    acc6 = float((probs.argmax(axis=1) == y6).mean())
    p3 = np.column_stack([probs[:, 0] + probs[:, 1] + probs[:, 2], probs[:, 5], probs[:, 3] + probs[:, 4]])
    pred3 = np.array([CLASSES3[i] for i in p3.argmax(axis=1)], dtype=object)
    mf1 = float(f1_score(y3, pred3, labels=CLASSES3, average="macro", zero_division=0))
    ben = y3 == "benign"
    mal = y3 == "malicious"
    fa = int(((pred3 == "malicious") & ben).sum())
    fa_d = int(ben.sum())
    md = int(((pred3 == "malicious") & mal).sum())
    md_d = int(mal.sum())
    return {
        "n": int(len(examples)),
        "log_loss_6": round(ll6, 5),
        "acc_6": round(acc6, 4),
        "macro_f1_3": round(mf1, 4),
        "fa": f"{fa}/{fa_d} ({100*fa/max(fa_d,1):.2f}%)",
        "mal_rec": f"{md}/{md_d} ({100*md/max(md_d,1):.1f}%)",
    }


def save_probs_jsonl(path, examples, probs, logits):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        for ex, p, lg in zip(examples, probs, logits):
            row = {
                "case_id": ex["case_id"],
                "relay": ex["relay"],
                "detailed_label": ex["detailed_label"],
                "diagnosis": ex["diagnosis"],
                "prompt_tokens": len(ex["p_ids"]),
                "probs": {CLASS_CODES[i]: round(float(p[i]), 6) for i in range(6)},
                "logits": {CLASS_CODES[i]: round(float(lg[i]), 5) for i in range(6)},
            }
            fh.write(json.dumps(row) + "\n")
    tmp.replace(path)


@torch.no_grad()
def verify_generation_fidelity(model, tokenizer, examples, probs, task, out_jsonl, per_label=10, max_new_tokens=300, seed=41):
    """Run live greedy generation (max_new_tokens=300) and verify exact 1e-6 own-view provenance copying.

    Truncated or unparsed JSON outputs strictly count as failures in all_citations_verified_1e6.
    """
    model.eval()
    rng = random.Random(seed)
    by_lbl = defaultdict(list)
    for i, ex in enumerate(examples):
        by_lbl[ex["detailed_label"]].append(i)
    chosen = []
    for lbl in sorted(by_lbl):
        idxs = list(by_lbl[lbl])
        rng.shuffle(idxs)
        chosen.extend(idxs[:per_label])

    token0_match = 0
    json_ok = 0
    cite_all_valid = 0
    total_cites = 0
    passed_cites = 0
    truncated = 0
    records = []

    for i in chosen:
        ex = examples[i]
        fwd_top = CLASS_CODES[int(probs[i].argmax())]
        inp = torch.tensor([ex["p_ids"]], dtype=torch.long, device="cuda")
        am = torch.ones_like(inp)
        gen = model.generate(
            input_ids=inp,
            attention_mask=am,
            max_new_tokens=max_new_tokens,
            do_sample=False,
            pad_token_id=tokenizer.eos_token_id,
        )
        gen_toks = gen[0, inp.shape[1]:]
        hit_limit = int(gen_toks.shape[0]) >= max_new_tokens and int(gen_toks[-1].item()) != tokenizer.eos_token_id
        if hit_limit:
            truncated += 1
        text = tokenizer.decode(gen_toks, skip_special_tokens=True).strip()
        lines = text.splitlines()
        first = lines[0].strip() if lines else ""
        t0_ok = (first == fwd_top)
        if t0_ok:
            token0_match += 1
        j_ok = False
        c_ok = False
        vres = {"passed": 0, "total": 0, "all_valid": False}
        if len(lines) >= 2:
            try:
                obj = json.loads("\n".join(lines[1:]))
                j_ok = True
                json_ok += 1
                cites = obj.get("citations", [])
                if task == "single_agent":
                    vres = verify_multi_view_citations(ex["view"], cites, tol=1e-6)
                else:
                    vres = verify_provenance_citations(ex["view"], cites, tol=1e-6)
                total_cites += vres["total"]
                passed_cites += vres["passed"]
                c_ok = bool(vres["all_valid"])
                if c_ok:
                    cite_all_valid += 1
            except Exception:
                pass
        records.append({
            "case_id": ex["case_id"],
            "detailed_label": ex["detailed_label"],
            "true_code": ex["code"],
            "forward_top1": fwd_top,
            "greedy_top1": first,
            "token0_match": t0_ok,
            "completion_tokens": int(gen_toks.shape[0]),
            "truncated": hit_limit,
            "valid_json": j_ok,
            "citations_passed_1e6": vres["passed"],
            "citations_total": vres["total"],
            "all_citations_verified_1e6": c_ok,
            "raw_text": text,
        })

    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_jsonl.with_suffix(out_jsonl.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")
    tmp.replace(out_jsonl)

    n = len(chosen)
    return {
        "sampled": n,
        "max_new_tokens": max_new_tokens,
        "tolerance": 1e-6,
        "truncated": truncated,
        "token0_greedy_matches_forward_argmax": f"{token0_match}/{n}",
        "valid_json": f"{json_ok}/{n}",
        "all_citations_verified_1e6": f"{cite_all_valid}/{n}",
        "all_citations_verified_count": cite_all_valid,
        "per_citation_verified_1e6_parsed_context": f"{passed_cites}/{total_cites}",
    }


def make_lora_model(model_id, rank, alpha, dropout):
    base = AutoModelForCausalLM.from_pretrained(
        model_id, dtype=torch.bfloat16, device_map={"": 0}, attn_implementation="sdpa"
    )
    base.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    base.enable_input_require_grads()
    lora_cfg = LoraConfig(
        r=rank,
        lora_alpha=alpha,
        lora_dropout=dropout,
        task_type="CAUSAL_LM",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    )
    return get_peft_model(base, lora_cfg)


def train_one_model(
    model_id,
    train_examples,
    pad_id,
    class_ids_t,
    epochs,
    lr,
    rank,
    alpha,
    dropout,
    aux_weight,
    micro_batch,
    effective_batch,
    seed,
):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)

    model = make_lora_model(model_id, rank, alpha, dropout)
    params = [p for p in model.parameters() if p.requires_grad]
    accum = max(1, effective_batch // micro_batch)
    steps_per_epoch = math.ceil(math.ceil(len(train_examples) / micro_batch) / accum)
    total_steps = steps_per_epoch * epochs
    optimizer = torch.optim.AdamW(params, lr=lr, weight_decay=0.01)
    scheduler = get_cosine_schedule_with_warmup(optimizer, max(5, total_steps // 10), total_steps)

    rng = random.Random(seed)
    history = []
    t0 = time.perf_counter()

    for epoch in range(1, epochs + 1):
        model.train()
        order = list(range(len(train_examples)))
        rng.shuffle(order)
        batches = []
        for c0 in range(0, len(order), 64):
            chunk = sorted(
                order[c0:c0 + 64],
                key=lambda i: len(train_examples[i]["p_ids"]) + len(train_examples[i]["ans_ids"]),
            )
            for j in range(0, len(chunk), micro_batch):
                batches.append(chunk[j:j + micro_batch])
        rng.shuffle(batches)

        optimizer.zero_grad(set_to_none=True)
        ep_cls_sum, ep_lm_sum, ep_n = 0.0, 0.0, 0

        for b_idx, idxs in enumerate(batches):
            batch = [train_examples[i] for i in idxs]
            inp, am, pos0, cls_t, lm_targets, keep = collate_train(batch, pad_id)
            inp = inp.cuda(non_blocking=True)
            am = am.cuda(non_blocking=True)
            pos0 = pos0.cuda(non_blocking=True)
            cls_t = cls_t.cuda(non_blocking=True)
            lm_targets = lm_targets.cuda(non_blocking=True)

            out = model(input_ids=inp, attention_mask=am, use_cache=False, logits_to_keep=keep)
            logits = out.logits
            B = inp.size(0)
            pos0_logits = logits[torch.arange(B, device=inp.device), pos0, :].index_select(-1, class_ids_t).float()
            loss_cls = F.cross_entropy(pos0_logits, cls_t)

            if aux_weight > 0:
                shift_targets = lm_targets[:, 1:]
                valid_mask = shift_targets != -100
                if valid_mask.any():
                    loss_lm = F.cross_entropy(logits[:, :-1, :][valid_mask].float(), shift_targets[valid_mask])
                else:
                    loss_lm = torch.tensor(0.0, device=inp.device)
                loss = loss_cls + aux_weight * loss_lm
            else:
                loss_lm = torch.tensor(0.0, device=inp.device)
                loss = loss_cls

            (loss / accum).backward()
            ep_cls_sum += loss_cls.detach().item() * B
            ep_lm_sum += loss_lm.detach().item() * B
            ep_n += B

            if (b_idx + 1) % accum == 0 or (b_idx + 1) == len(batches):
                torch.nn.utils.clip_grad_norm_(params, 1.0)
                optimizer.step()
                scheduler.step()
                optimizer.zero_grad(set_to_none=True)

        rec = {
            "epoch": epoch,
            "train_cls_loss": round(ep_cls_sum / max(ep_n, 1), 5),
            "train_lm_loss": round(ep_lm_sum / max(ep_n, 1), 5),
            "elapsed_s": round(time.perf_counter() - t0, 1),
            "peak_gib": round(torch.cuda.max_memory_allocated() / (1024 ** 3), 2),
        }
        history.append(rec)
        print(json.dumps(rec), flush=True)
    return model, history


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--task", choices=(*ROLES, "single_agent"), required=True)
    ap.add_argument("--model-id", default="Qwen/Qwen3.5-9B")
    ap.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    ap.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    ap.add_argument("--output-dir", type=Path, required=True)
    ap.add_argument("--epochs", type=int, default=4)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--alpha", type=int, default=32)
    ap.add_argument("--dropout", type=float, default=0.05)
    ap.add_argument("--aux-weight", type=float, default=0.2)
    ap.add_argument("--micro-batch", type=int, default=16)
    ap.add_argument("--effective-batch", type=int, default=16)
    ap.add_argument("--eval-batch", type=int, default=32)
    ap.add_argument("--seed", type=int, default=41)
    ap.add_argument("--verify-gen-per-label", type=int, default=10)
    ap.add_argument("--max-new-tokens", type=int, default=300)
    args = ap.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    cal_path = args.output_dir / "cal_probs.jsonl"
    summary_path = args.output_dir / "summary.json"
    adapter_dir = args.output_dir / "adapter"

    manifest, train_cases, cal_cases, relays, truth = load_verified_manifest(args.manifest, args.archive)

    if (
        cal_path.exists()
        and summary_path.exists()
        and adapter_dir.exists()
        and len(cal_path.read_text(encoding="utf-8").splitlines()) == len(cal_cases)
    ):
        print(f"SKIP {args.task} (seed={args.seed}): already complete ({len(cal_cases)} Cal_R rows)", flush=True)
        return

    t0_all = time.perf_counter()
    tokenizer = AutoTokenizer.from_pretrained(args.model_id)
    pad_id = tokenizer.pad_token_id if tokenizer.pad_token_id is not None else tokenizer.eos_token_id
    class_ids = []
    for code in CLASS_CODES:
        toks = tokenizer.encode(code, add_special_tokens=False)
        if len(toks) != 1:
            raise RuntimeError(f"Class code {code!r} tokenized to {toks}, expected 1 token")
        class_ids.append(toks[0])
    class_ids_t = torch.tensor(class_ids, dtype=torch.long, device="cuda")

    tr_ex = [build_labeled_example(c, relays[c.case_id], truth[c.case_id], args.task, tokenizer, class_ids) for c in train_cases]
    cal_ex = [build_labeled_example(c, relays[c.case_id], truth[c.case_id], args.task, tokenizer, class_ids) for c in cal_cases]
    tr_toks = [len(x["p_ids"]) for x in tr_ex]
    cal_toks = [len(x["p_ids"]) for x in cal_ex]
    print(json.dumps({
        "stage": "t41_train_cal_relay_train_only",
        "task": args.task,
        "seed": args.seed,
        "manifest_id": manifest["manifest_id"],
        "train_n": len(tr_ex),
        "cal_n": len(cal_ex),
        "train_med_tok": int(np.median(tr_toks)),
        "train_max_tok": int(max(tr_toks)),
        "cal_med_tok": int(np.median(cal_toks)),
    }), flush=True)

    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    model, hist = train_one_model(
        args.model_id, tr_ex, pad_id, class_ids_t,
        args.epochs, args.lr, args.rank, args.alpha, args.dropout,
        args.aux_weight, args.micro_batch, args.effective_batch, args.seed,
    )
    pure_train_s = float(hist[-1]["elapsed_s"]) if hist else round(time.perf_counter() - t0_all, 1)

    model.save_pretrained(adapter_dir)
    adapter_files_sha256, adapter_sha256 = hash_directory(adapter_dir)

    t0_cal = time.perf_counter()
    probs_cal, logits_cal = evaluate_probs(model, cal_ex, pad_id, class_ids_t, args.eval_batch)
    cal_m = compute_metrics(cal_ex, probs_cal)
    save_probs_jsonl(cal_path, cal_ex, probs_cal, logits_cal)
    cal_probs_sha256 = sha256_file(cal_path)
    cal_eval_s = round(time.perf_counter() - t0_cal, 1)

    t0_gen = time.perf_counter()
    gen_check = verify_generation_fidelity(
        model, tokenizer, cal_ex, probs_cal, args.task,
        args.output_dir / "cal_gen_check.jsonl",
        per_label=args.verify_gen_per_label,
        max_new_tokens=args.max_new_tokens,
        seed=args.seed,
    )
    cal_gen_s = round(time.perf_counter() - t0_gen, 1)

    summary = {
        "stage": "t41_train_cal_relay_train_only",
        "source_partition": TRAIN_SPLIT,
        "manifest_id": manifest["manifest_id"],
        "manifest_sha256": sha256_file(args.manifest),
        "task": args.task,
        "model_id": args.model_id,
        "seed": args.seed,
        "epochs": args.epochs,
        "lr": args.lr,
        "lora": {"rank": args.rank, "alpha": args.alpha, "dropout": args.dropout},
        "aux_weight": args.aux_weight,
        "micro_batch": args.micro_batch,
        "effective_batch": args.effective_batch,
        "max_new_tokens": args.max_new_tokens,
        "train_n": len(tr_ex),
        "cal_n": len(cal_ex),
        "train_med_prompt_tokens": int(np.median(tr_toks)),
        "train_max_prompt_tokens": int(max(tr_toks)),
        "cal_med_prompt_tokens": int(np.median(cal_toks)),
        "adapter_sha256": adapter_sha256,
        "adapter_files_sha256": adapter_files_sha256,
        "cal_probs_sha256": cal_probs_sha256,
        "cal_metrics_standalone": cal_m,
        "cal_generation_fidelity_1e6": gen_check,
        "history": hist,
        "pure_train_seconds": round(pure_train_s, 1),
        "cal_forward_eval_seconds": cal_eval_s,
        "cal_gen_check_seconds": cal_gen_s,
        "total_seconds": round(time.perf_counter() - t0_all, 1),
    }
    tmp = summary_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    tmp.replace(summary_path)
    print("FINAL_T41_TRAIN_CAL:", json.dumps({
        "task": args.task,
        "seed": args.seed,
        "adapter_sha256": adapter_sha256[:16],
        "cal_standalone": cal_m,
        "cal_gen_1e6": gen_check["all_citations_verified_1e6"],
        "pure_train_s": summary["pure_train_seconds"],
        "total_s": summary["total_seconds"],
    }), flush=True)


if __name__ == "__main__":
    main()
