"""T32 diagnostic: on given training examples, report the trained (4-bit base + LoRA adapter) model's per-token loss over the
completion, the loss at the decision token (the first score digit after '"score": 0.'), and its greedy completion."""
import argparse, json
from pathlib import Path
import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model-dir", type=Path, required=True); ap.add_argument("--adapter", type=Path)
    ap.add_argument("--data", type=Path, required=True); ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    torch.backends.cuda.enable_math_sdp(False)
    import transformers.integrations.sdpa_attention as m; m.use_gqa_in_sdpa = lambda *x, **k: False
    tok = AutoTokenizer.from_pretrained(a.model_dir)
    q = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16, bnb_4bit_use_double_quant=True)
    model = AutoModelForCausalLM.from_pretrained(a.model_dir, quantization_config=q, dtype=torch.bfloat16, device_map={"": 0}, attn_implementation="sdpa")
    if a.adapter: model = PeftModel.from_pretrained(model, a.adapter)
    model.eval(); out = []
    for line in a.data.read_text(encoding="utf-8").splitlines():
        ex = json.loads(line)
        prompt = tok.apply_chat_template(ex["messages"], add_generation_prompt=True, tokenize=False, enable_thinking=False)
        p = tok(prompt, add_special_tokens=False)["input_ids"]; c = tok(ex["completion"] + tok.eos_token, add_special_tokens=False)["input_ids"]
        ids = torch.tensor([p + c]).cuda()
        with torch.no_grad():
            logits = model(input_ids=ids, logits_to_keep=len(c) + 1).logits[0, :-1].float()
        lp = torch.log_softmax(logits, -1); tgt = torch.tensor(c).cuda()
        tok_loss = -lp[torch.arange(len(c)), tgt]
        # decision position: first completion token after the text '"score": '
        pieces = [tok.decode(c[:i + 1]) for i in range(len(c))]
        key = '"score": 0.'
        k = next(i for i, s in enumerate(pieces) if key in s and len(s) > s.index(key) + len(key))
        top = torch.topk(lp[k], 5)
        with torch.no_grad():
            g = model.generate(input_ids=torch.tensor([p]).cuda(), max_new_tokens=60, do_sample=False)
        out.append({"case_id": ex["case_id"], "task": ex["task"], "target": ex["completion"][:90],
                    "mean_loss": round(float(tok_loss.mean()), 4), "n_tokens": len(c), "decision_index": k,
                    "decision_target": tok.decode([c[k]]), "decision_loss": round(float(tok_loss[k]), 4),
                    "decision_top5": [(tok.decode([int(i)]), round(float(v.exp()), 3)) for v, i in zip(top.values, top.indices)],
                    "greedy": tok.decode(g[0, len(p):], skip_special_tokens=True)[:120]})
        print(json.dumps(out[-1]), flush=True)
    a.output.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")

if __name__ == "__main__":
    main()
