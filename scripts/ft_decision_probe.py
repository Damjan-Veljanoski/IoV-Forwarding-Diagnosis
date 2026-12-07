"""T33: teacher-forced decision-field probe of a LoRA adapter (declared in artifacts/dev/ft_audit/declaration.json).
For each example, at the first token after '"score": 0.', '"abstain": ' and the first '"stance": "', reports whether
the argmax token equals the target token and the target-token loss; also the mean completion loss. The score digit
precedes the citations in the template, so its teacher-forced argmax equals the greedy decision."""
import argparse, json
from pathlib import Path
import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

KEYS = {"score": '"score": 0.', "abstain": '"abstain": ', "stance": '"stance": "'}

def first_after(pieces, key):
    return next((i for i, s in enumerate(pieces) if key in s and len(s) > s.index(key) + len(key)), None)

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model-dir", type=Path, required=True); ap.add_argument("--adapter", type=Path, required=True)
    ap.add_argument("--data", type=Path, required=True); ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    torch.backends.cuda.enable_math_sdp(False)
    import transformers.integrations.sdpa_attention as m; m.use_gqa_in_sdpa = lambda *x, **k: False
    tok = AutoTokenizer.from_pretrained(a.model_dir)
    q = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16, bnb_4bit_use_double_quant=True)
    model = AutoModelForCausalLM.from_pretrained(a.model_dir, quantization_config=q, dtype=torch.bfloat16, device_map={"": 0}, attn_implementation="sdpa")
    model = PeftModel.from_pretrained(model, a.adapter).eval(); out = []
    for line in a.data.read_text(encoding="utf-8").splitlines():
        ex = json.loads(line)
        prompt = tok.apply_chat_template(ex["messages"], add_generation_prompt=True, tokenize=False, enable_thinking=False)
        p = tok(prompt, add_special_tokens=False)["input_ids"]; c = tok(ex["completion"] + tok.eos_token, add_special_tokens=False)["input_ids"]
        with torch.no_grad():
            logits = model(input_ids=torch.tensor([p + c]).cuda(), logits_to_keep=len(c) + 1).logits[0, :-1].float()
        lp = torch.log_softmax(logits, -1); tgt = torch.tensor(c).cuda()
        loss = -lp[torch.arange(len(c)), tgt]
        pieces = [tok.decode(c[:i + 1]) for i in range(len(c))]
        rec = {"case_id": ex["case_id"], "task": ex["task"], "subset": ex["subset"], "kind": ex["kind"],
               "mean_loss": round(float(loss.mean()), 4)}
        for name, key in KEYS.items():
            k = first_after(pieces, key)
            if k is None: continue
            am = int(lp[k].argmax())
            rec[name] = {"target": tok.decode([c[k]]), "argmax": tok.decode([am]), "correct": am == c[k],
                         "loss": round(float(loss[k]), 4), "p_target": round(float(lp[k, c[k]].exp()), 3)}
        out.append(rec); print(json.dumps(rec), flush=True)
    a.output.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")

if __name__ == "__main__":
    main()
