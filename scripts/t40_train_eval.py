"""T40 bf16 LoRA training & exact 6-way logprob evaluation with 3-fold OOF and Round-2 Collaborative Judge.

Modes:
  - oof     : 3-fold relay-grouped OOF over all 88 fit-half relays for one specialist role.
  - b3_cal  : single-agent trained on folds {0,1} (59 relays), scored on fold {2} (29 relays) for FAR calibration.
  - r2_cal  : Round-2 collaborative judge trained on folds {0,1} using honest OOF R1 reports, scored on fold {2}.
  - full    : Final model trained on all 88 fit-half relays, scored on all 3,247 check-half windows + 60-window 1e-6 gen check.
  - r2_full : Final Round-2 collaborative judge trained on all 88 fit-half relays using honest OOF R1 reports,
              scored on all 3,247 check-half windows using final Round-1 specialist check probabilities + 60-window gen check.
"""

import argparse
from collections import Counter, defaultdict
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
from scripts.t40_views import (  # noqa: E402
    CLASS_CODES,
    CODE_TO_DIAGNOSIS,
    LABEL_TO_CODE,
    build_r2_judge_messages,
    build_single_agent_messages,
    build_specialist_messages,
    multi_view_citations_target,
    own_view_citations_target,
    verify_multi_view_citations,
    verify_provenance_citations,
)

CLASSES3 = ["benign", "insufficient_evidence", "malicious"]
SHORT_RATIONALE = {
    "N": "Low shortfall and normal own-view metrics consistent with normal forwarding.",
    "L": "Observed shortfall aligns with degraded link RSSI without malicious pattern.",
    "C": "Observed shortfall aligns with elevated queue occupancy, drop or forwarding delay.",
    "B": "Near-complete forwarding drop without benign congestion or link explanation.",
    "S": "Substantial selective packet loss inconsistent with benign queue or link causes.",
    "U": "Available own-view evidence is ambiguous or insufficient for a confident verdict.",
}


def assign_fit_folds(fit_cases, relays, truth, n_folds=3, seed=630):
    """Deterministic greedy class-balanced relay-grouped fold assignment over all 88 fit-half relays."""
    by_relay = defaultdict(list)
    for c in fit_cases:
        by_relay[relays[c.case_id]].append(truth[c.case_id]["detailed_label"])
    rng = random.Random(seed)
    relay_list = sorted(by_relay)
    rng.shuffle(relay_list)
    # Sort descending by relay window count so large relays balance cleanly across folds
    relay_list.sort(key=lambda r: (-len(by_relay[r]), r))

    fold_counts = [Counter() for _ in range(n_folds)]
    fold_totals = [0] * n_folds
    relay_fold = {}
    for r in relay_list:
        rc = Counter(by_relay[r])
        best_f = min(
            range(n_folds),
            key=lambda f: (
                sum((fold_counts[f][k] + rc[k]) ** 2 for k in set(fold_counts[f]) | set(rc)),
                fold_totals[f],
                f,
            ),
        )
        relay_fold[r] = best_f
        fold_counts[best_f].update(rc)
        fold_totals[best_f] += len(by_relay[r])
    return relay_fold


def load_jsonl_map(path):
    rows = [json.loads(ln) for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln.strip()]
    return {r["case_id"]: r for r in rows}


def load_r1_probs_dir(r1_dir, filename):
    by_role = {r: load_jsonl_map(Path(r1_dir) / r / filename) for r in ROLES}
    ids = set(by_role["link"])
    out = {}
    for cid in ids:
        out[cid] = {r: by_role[r][cid]["probs"] for r in ROLES if cid in by_role[r]}
    return out


def encode_prompt(tokenizer, msgs):
    text = tokenizer.apply_chat_template(
        msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False
    )
    return tokenizer.encode(text, add_special_tokens=False)


def build_example(case, relay_id, truth_row, task, tokenizer, class_ids, r1_probs=None, include_no_r1=False):
    lbl = truth_row["detailed_label"]
    code = LABEL_TO_CODE[lbl]
    cls_idx = CLASS_CODES.index(code)

    if task == "single_agent":
        views, msgs = build_single_agent_messages(case)
        cites = multi_view_citations_target(views)
        view_obj = views
    elif task == "r2_judge":
        views, msgs = build_r2_judge_messages(case, r1_probs_by_role=r1_probs)
        cites = multi_view_citations_target(views)
        view_obj = views
    else:
        view, msgs = build_specialist_messages(case, task)
        cites = own_view_citations_target(view, task)
        view_obj = view

    p_ids = encode_prompt(tokenizer, msgs)
    p_ids_no_r1 = None
    if task == "r2_judge" and include_no_r1:
        _, msgs_no = build_r2_judge_messages(case, r1_probs_by_role=None, views_override=views)
        p_ids_no_r1 = encode_prompt(tokenizer, msgs_no)

    json_line = json.dumps({"citations": cites, "rationale": SHORT_RATIONALE[code]}, separators=(",", ":"))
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
        "p_ids_no_r1": p_ids_no_r1,
        "ans_ids": ans_ids,
        "view": view_obj,
    }


def load_partition_cases(archive, halves_path):
    halves = json.loads(Path(halves_path).read_text(encoding="utf-8"))["case_half"]
    _, relays, _ = scoring_side(archive)
    truth = {t["case_id"]: t for t in load_truth(archive, TRAIN_SPLIT)}
    fit_cases, check_cases = [], []
    for case in iter_cases(archive, TRAIN_SPLIT):
        if case.status == "invalid_input" or case.case_id not in halves:
            continue
        if halves[case.case_id] == "fit":
            fit_cases.append(case)
        elif halves[case.case_id] == "check":
            check_cases.append(case)
    fit_cases.sort(key=lambda c: c.case_id)
    check_cases.sort(key=lambda c: c.case_id)
    return fit_cases, check_cases, relays, truth


def collate_train(batch, pad_id, r1_dropout=0.0, rng=None):
    """Pure left-padding so every completion sits at the right edge (clean for Qwen3.5 GatedDeltaNet)."""
    chosen_p = []
    for x in batch:
        if r1_dropout > 0.0 and x["p_ids_no_r1"] is not None and rng is not None and rng.random() < r1_dropout:
            chosen_p.append(x["p_ids_no_r1"])
        else:
            chosen_p.append(x["p_ids"])
    seqs = [p + x["ans_ids"] for p, x in zip(chosen_p, batch)]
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
                "probs": {CLASS_CODES[i]: round(float(p[i]), 6) for i in range(6)},
                "logits": {CLASS_CODES[i]: round(float(lg[i]), 5) for i in range(6)},
            }
            fh.write(json.dumps(row) + "\n")
    tmp.replace(path)


@torch.no_grad()
def verify_generation_fidelity(model, tokenizer, examples, probs, task, out_jsonl, per_label=10, seed=40):
    """Run live greedy generation on stratified check windows and verify exact 1e-6 own-view citations."""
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
    records = []

    for i in chosen:
        ex = examples[i]
        fwd_top = CLASS_CODES[int(probs[i].argmax())]
        inp = torch.tensor([ex["p_ids"]], dtype=torch.long, device="cuda")
        am = torch.ones_like(inp)
        gen = model.generate(
            input_ids=inp,
            attention_mask=am,
            max_new_tokens=220,
            do_sample=False,
            pad_token_id=tokenizer.eos_token_id,
        )
        text = tokenizer.decode(gen[0, inp.shape[1]:], skip_special_tokens=True).strip()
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
                if task in ("single_agent", "r2_judge"):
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
            "valid_json": j_ok,
            "citations_passed_1e6": vres["passed"],
            "citations_total": vres["total"],
            "all_citations_verified_1e6": c_ok,
            "raw_text": text,
        })

    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    with out_jsonl.open("w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")

    n = len(chosen)
    return {
        "sampled": n,
        "tolerance": 1e-6,
        "token0_greedy_matches_forward_argmax": f"{token0_match}/{n}",
        "valid_json": f"{json_ok}/{n}",
        "all_citations_verified_1e6": f"{cite_all_valid}/{n}",
        "per_citation_verified_1e6": f"{passed_cites}/{total_cites}",
    }


def make_lora_model(model_id, rank, alpha, dropout):
    base = AutoModelForCausalLM.from_pretrained(
        model_id, dtype=torch.bfloat16, device_map={"": 0}, attn_implementation="sdpa"
    )
    if hasattr(base, "activation_checkpointing_enable"):
        base.activation_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    else:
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
    r1_dropout=0.0,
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
        # Length-bucketed mini-batches shuffled each epoch for speed + randomness
        order = list(range(len(train_examples)))
        rng.shuffle(order)
        batches = []
        for c0 in range(0, len(order), 64):
            chunk = sorted(order[c0:c0 + 64], key=lambda i: len(train_examples[i]["p_ids"]) + len(train_examples[i]["ans_ids"]))
            for j in range(0, len(chunk), micro_batch):
                batches.append(chunk[j:j + micro_batch])
        rng.shuffle(batches)

        optimizer.zero_grad(set_to_none=True)
        ep_cls_sum, ep_lm_sum, ep_n = 0.0, 0.0, 0

        for b_idx, idxs in enumerate(batches):
            batch = [train_examples[i] for i in idxs]
            inp, am, pos0, cls_t, lm_targets, keep = collate_train(batch, pad_id, r1_dropout=r1_dropout, rng=rng)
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
    ap.add_argument("--mode", choices=("oof", "b3_cal", "r2_cal", "full", "r2_full"), required=True)
    ap.add_argument("--task", choices=(*ROLES, "single_agent", "r2_judge"), required=True)
    ap.add_argument("--model-id", default="Qwen/Qwen3.5-9B")
    ap.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    ap.add_argument("--halves", type=Path, default=ROOT / "artifacts/dev/train_analysis_v1/relay_halves.json")
    ap.add_argument("--output-dir", type=Path, required=True)
    ap.add_argument("--r1-oof-dir", type=Path, default=None)
    ap.add_argument("--r1-check-dir", type=Path, default=None)
    ap.add_argument("--folds", type=int, default=3)
    ap.add_argument("--cal-fold", type=int, default=2)
    ap.add_argument("--epochs", type=int, default=4)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--alpha", type=int, default=32)
    ap.add_argument("--dropout", type=float, default=0.05)
    ap.add_argument("--aux-weight", type=float, default=0.2)
    ap.add_argument("--r1-dropout", type=float, default=0.25)
    ap.add_argument("--micro-batch", type=int, default=16)
    ap.add_argument("--effective-batch", type=int, default=16)
    ap.add_argument("--eval-batch", type=int, default=32)
    ap.add_argument("--seed", type=int, default=40)
    ap.add_argument("--verify-gen-per-label", type=int, default=10)
    args = ap.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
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

    fit_cases, check_cases, relays, truth = load_partition_cases(args.archive, args.halves)
    relay_fold = assign_fit_folds(fit_cases, relays, truth, n_folds=args.folds, seed=630)
    (args.output_dir / "fit_folds.json").write_text(json.dumps(relay_fold, indent=1) + "\n", encoding="utf-8")

    # ------------------------------------------------------------------
    # MODE: oof (3-fold relay-grouped OOF over all 88 fit-half relays)
    # ------------------------------------------------------------------
    if args.mode == "oof":
        oof_path = args.output_dir / "oof_probs.jsonl"
        if oof_path.exists() and len(oof_path.read_text(encoding="utf-8").splitlines()) == len(fit_cases):
            print(f"SKIP {args.task} oof: already complete ({len(fit_cases)} rows)", flush=True)
            return
        fit_examples = [build_example(c, relays[c.case_id], truth[c.case_id], args.task, tokenizer, class_ids) for c in fit_cases]
        print(json.dumps({
            "mode": "oof", "task": args.task, "fit_n": len(fit_examples),
            "med_tok": int(np.median([len(x["p_ids"]) for x in fit_examples])),
            "max_tok": max(len(x["p_ids"]) for x in fit_examples),
        }), flush=True)

        all_oof_rows = []
        fold_summaries = {}
        for f in range(args.folds):
            fp = args.output_dir / f"fold_{f}_probs.jsonl"
            val_ex = [x for x in fit_examples if relay_fold[x["relay"]] == f]
            tr_ex = [x for x in fit_examples if relay_fold[x["relay"]] != f]
            if fp.exists() and len(fp.read_text(encoding="utf-8").splitlines()) == len(val_ex):
                print(f"RESUME {args.task} fold {f}: loading existing {fp}", flush=True)
                all_oof_rows.extend([ln for ln in fp.read_text(encoding="utf-8").splitlines() if ln.strip()])
                continue
            print(f"=== OOF {args.task} fold {f}/{args.folds}: train={len(tr_ex)} val={len(val_ex)} ===", flush=True)
            torch.cuda.empty_cache()
            torch.cuda.reset_peak_memory_stats()
            model, hist = train_one_model(
                args.model_id, tr_ex, pad_id, class_ids_t,
                args.epochs, args.lr, args.rank, args.alpha, args.dropout,
                args.aux_weight, args.micro_batch, args.effective_batch, seed=args.seed + f,
            )
            probs, logits = evaluate_probs(model, val_ex, pad_id, class_ids_t, args.eval_batch)
            m = compute_metrics(val_ex, probs)
            save_probs_jsonl(fp, val_ex, probs, logits)
            all_oof_rows.extend([ln for ln in fp.read_text(encoding="utf-8").splitlines() if ln.strip()])
            fold_summaries[f"fold_{f}"] = {"metrics": m, "history": hist}
            print(f"FOLD {f} DONE: {json.dumps(m)}", flush=True)
            del model
            torch.cuda.empty_cache()

        oof_path.write_text("\n".join(all_oof_rows) + "\n", encoding="utf-8")
        oof_map = load_jsonl_map(oof_path)
        ordered_p = np.array([[oof_map[x["case_id"]]["probs"][k] for k in CLASS_CODES] for x in fit_examples])
        overall = compute_metrics(fit_examples, ordered_p)
        summary = {
            "mode": "oof", "task": args.task, "folds": args.folds,
            "oof_overall": overall, "fold_summaries": fold_summaries,
            "total_seconds": round(time.perf_counter() - t0_all, 1),
        }
        (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
        print("FINAL_OOF:", json.dumps(summary["oof_overall"]), "sec=", summary["total_seconds"], flush=True)
        return

    # ------------------------------------------------------------------
    # MODE: b3_cal or r2_cal (train folds != cal_fold, eval cal_fold)
    # ------------------------------------------------------------------
    if args.mode in ("b3_cal", "r2_cal"):
        cal_path = args.output_dir / "cal_probs.jsonl"
        val_cases = [c for c in fit_cases if relay_fold[relays[c.case_id]] == args.cal_fold]
        tr_cases = [c for c in fit_cases if relay_fold[relays[c.case_id]] != args.cal_fold]
        if cal_path.exists() and len(cal_path.read_text(encoding="utf-8").splitlines()) == len(val_cases):
            print(f"SKIP {args.mode}: already complete ({len(val_cases)} rows)", flush=True)
            return

        r1_oof = load_r1_probs_dir(args.r1_oof_dir, "oof_probs.jsonl") if args.mode == "r2_cal" else None
        tr_ex = [
            build_example(c, relays[c.case_id], truth[c.case_id], args.task, tokenizer, class_ids,
                          r1_probs=(r1_oof[c.case_id] if r1_oof else None),
                          include_no_r1=(args.mode == "r2_cal"))
            for c in tr_cases
        ]
        val_ex = [
            build_example(c, relays[c.case_id], truth[c.case_id], args.task, tokenizer, class_ids,
                          r1_probs=(r1_oof[c.case_id] if r1_oof else None),
                          include_no_r1=False)
            for c in val_cases
        ]
        print(json.dumps({
            "mode": args.mode, "task": args.task, "train_n": len(tr_ex), "cal_n": len(val_ex),
            "med_tok": int(np.median([len(x["p_ids"]) for x in tr_ex])),
            "max_tok": max(len(x["p_ids"]) for x in tr_ex),
        }), flush=True)

        model, hist = train_one_model(
            args.model_id, tr_ex, pad_id, class_ids_t,
            args.epochs, args.lr, args.rank, args.alpha, args.dropout,
            args.aux_weight, args.micro_batch, args.effective_batch,
            seed=args.seed, r1_dropout=(args.r1_dropout if args.mode == "r2_cal" else 0.0),
        )
        probs, logits = evaluate_probs(model, val_ex, pad_id, class_ids_t, args.eval_batch)
        m = compute_metrics(val_ex, probs)
        save_probs_jsonl(cal_path, val_ex, probs, logits)
        summary = {
            "mode": args.mode, "task": args.task, "cal_fold": args.cal_fold,
            "cal_metrics": m, "history": hist,
            "total_seconds": round(time.perf_counter() - t0_all, 1),
        }
        (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
        print("FINAL_CAL:", json.dumps(m), "sec=", summary["total_seconds"], flush=True)
        return

    # ------------------------------------------------------------------
    # MODE: full or r2_full (train all 88 fit relays, eval all 3,247 check)
    # ------------------------------------------------------------------
    chk_path = args.output_dir / "check_probs.jsonl"
    if chk_path.exists() and (args.output_dir / "summary.json").exists():
        print(f"SKIP {args.mode} {args.task}: already complete", flush=True)
        return

    r1_oof = load_r1_probs_dir(args.r1_oof_dir, "oof_probs.jsonl") if args.mode == "r2_full" else None
    tr_ex = [
        build_example(c, relays[c.case_id], truth[c.case_id], args.task, tokenizer, class_ids,
                      r1_probs=(r1_oof[c.case_id] if r1_oof else None),
                      include_no_r1=(args.mode == "r2_full"))
        for c in fit_cases
    ]
    print(json.dumps({
        "mode": args.mode, "task": args.task, "train_n": len(tr_ex), "check_n": len(check_cases),
        "med_tok": int(np.median([len(x["p_ids"]) for x in tr_ex])),
        "max_tok": max(len(x["p_ids"]) for x in tr_ex),
    }), flush=True)

    model, hist = train_one_model(
        args.model_id, tr_ex, pad_id, class_ids_t,
        args.epochs, args.lr, args.rank, args.alpha, args.dropout,
        args.aux_weight, args.micro_batch, args.effective_batch,
        seed=args.seed, r1_dropout=(args.r1_dropout if args.mode == "r2_full" else 0.0),
    )
    model.save_pretrained(args.output_dir / "adapter")

    # If r2_full, wait cleanly until all 4 final Round-1 specialists have written check_probs.jsonl
    r1_chk = None
    if args.mode == "r2_full":
        assert args.r1_check_dir is not None
        waited = 0
        while not all((args.r1_check_dir / r / "check_probs.jsonl").exists() for r in ROLES):
            if waited % 60 == 0:
                missing = [r for r in ROLES if not (args.r1_check_dir / r / "check_probs.jsonl").exists()]
                print(f"[r2_full] waiting for Round-1 check_probs.jsonl: missing={missing} ({waited}s)", flush=True)
            time.sleep(10)
            waited += 10
        # Brief settle to ensure file write flush
        time.sleep(3)
        r1_chk = load_r1_probs_dir(args.r1_check_dir, "check_probs.jsonl")

    chk_ex = [
        build_example(c, relays[c.case_id], truth[c.case_id], args.task, tokenizer, class_ids,
                      r1_probs=(r1_chk[c.case_id] if r1_chk else None),
                      include_no_r1=False)
        for c in check_cases
    ]
    probs_chk, logits_chk = evaluate_probs(model, chk_ex, pad_id, class_ids_t, args.eval_batch)
    chk_m = compute_metrics(chk_ex, probs_chk)
    save_probs_jsonl(chk_path, chk_ex, probs_chk, logits_chk)

    gen_check = verify_generation_fidelity(
        model, tokenizer, chk_ex, probs_chk, args.task,
        args.output_dir / "gen_check.jsonl",
        per_label=args.verify_gen_per_label, seed=args.seed,
    )
    summary = {
        "mode": args.mode,
        "task": args.task,
        "model_id": args.model_id,
        "epochs": args.epochs,
        "train_n": len(tr_ex),
        "check_metrics_standalone": chk_m,
        "generation_fidelity_check_1e6": gen_check,
        "history": hist,
        "total_seconds": round(time.perf_counter() - t0_all, 1),
    }
    (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    print("FINAL_FULL:", json.dumps({
        "task": args.task,
        "check": chk_m,
        "gen_1e6": gen_check,
        "sec": summary["total_seconds"],
    }), flush=True)


if __name__ == "__main__":
    main()
