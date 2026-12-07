"""T33: render the probe-set prompts with the HF chat template exactly as training and the HF probe did."""
import json, sys
from transformers import AutoTokenizer
tok = AutoTokenizer.from_pretrained(sys.argv[1]); out = []
for line in open(sys.argv[2], encoding="utf-8"):
    ex = json.loads(line)
    out.append(tok.apply_chat_template(ex["messages"], add_generation_prompt=True, tokenize=False, enable_thinking=False))
json.dump(out, open(sys.argv[3], "w", encoding="utf-8"))
print(len(out), repr(out[0][-120:]))
