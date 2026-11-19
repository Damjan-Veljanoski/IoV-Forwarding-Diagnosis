"""T34 decision-weighted variant of scripts/train_lora.py (declared in
artifacts/dev/ft_audit/declaration_t34_weighted_overfit.json). Runs in WSL.

train_lora.py is not modified. This wrapper replaces its batch_loss so each example's loss is
mean completion-token cross-entropy + lambda x cross-entropy of the decision digit (the first completion token after
'"score": 0.', found with the same rule as scripts/ft_decision_probe.py). lambda = 0 reproduces train_lora.py.
Requires --micro-batch 1. The logged 'loss' in train_log.json is the weighted objective; decision_ce.json records
the plain mean token loss and the digit loss per micro-batch.
"""

import json
import sys
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import train_lora  # noqa: E402

KEY = '"score": 0.'
STATE = {"lambda": None, "tokenizer": None, "positions": {}, "records": []}


def digit_position(c):
    key = tuple(c)
    if key not in STATE["positions"]:
        tok = STATE["tokenizer"]
        pieces = [tok.decode(c[:i + 1]) for i in range(len(c))]
        k = next((i for i, s in enumerate(pieces) if KEY in s and len(s) > s.index(KEY) + len(KEY)), None)
        if k is None:
            raise RuntimeError("decision digit position not found in a completion")
        STATE["positions"][key] = k
    return STATE["positions"][key]


def weighted_batch_loss(model, batch, pad_id):
    if len(batch) != 1:
        raise RuntimeError("train_lora_weighted.py requires --micro-batch 1")
    (p, c), = batch
    ids = torch.tensor([p + c]).cuda()
    logits = model(input_ids=ids, logits_to_keep=len(c) + 1).logits[0, :-1, :].float()
    ce = torch.nn.functional.cross_entropy(logits, torch.tensor(c).cuda(), reduction="none")
    k = digit_position(c)
    n = len(c)
    STATE["records"].append({"mean_ce": round(float(ce.mean()), 5), "digit_ce": round(float(ce[k]), 5), "tokens": n})
    # train_lora.main divides by n: (sum + lambda * n * ce_k) / n = mean + lambda * ce_k.
    return ce.sum() + STATE["lambda"] * n * ce[k], n


def main():
    argv = sys.argv[1:]
    if "--decision-weight" not in argv:
        raise SystemExit("--decision-weight is required")
    i = argv.index("--decision-weight")
    STATE["lambda"] = float(argv[i + 1])
    del argv[i:i + 2]
    sys.argv = [sys.argv[0]] + argv
    out = Path(argv[argv.index("--output-dir") + 1])
    model_dir = Path(argv[argv.index("--model-dir") + 1])
    STATE["tokenizer"] = train_lora.AutoTokenizer.from_pretrained(model_dir)
    train_lora.batch_loss = weighted_batch_loss
    train_lora.main()
    (out / "decision_ce.json").write_text(json.dumps({"decision_weight": STATE["lambda"], "micro_batches": STATE["records"]}, indent=0) + "\n",
                                          encoding="utf-8")


if __name__ == "__main__":
    main()
