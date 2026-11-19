"""T33: pre-export vs served comparison on identical prompts. For each probe example (artifacts/local/ft_audit/probe.jsonl):
HF = ft1 adapter on the NF4 base, teacher-forced score-digit argmax (artifacts/dev/ft_audit/probe_ft1.json; the score
digit precedes the citations, so this equals HF greedy); served chat = the exact system request (build_request) to
Ollama /api/chat; served raw = the HF-rendered prompt string to /api/generate with raw=true, no schema."""
import json, re, sys, urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases
from iov_diagnosis.decision import load_policy
from iov_diagnosis.diagnose import build_request
from iov_diagnosis.evidence import EVIDENCE_TOOLS

policy = load_policy(ROOT / "artifacts/dev/ft1/policy.json"); config = json.loads((ROOT / "artifacts/dev/ft1/model.json").read_text())
probe = [json.loads(l) for l in (ROOT / "artifacts/local/ft_audit/probe.jsonl").read_text(encoding="utf-8").splitlines()]
hf = json.loads((ROOT / "artifacts/dev/ft_audit/probe_ft1.json").read_text(encoding="utf-8"))
raw_prompts = json.loads((ROOT / "artifacts/local/ft_audit/probe_prompts_hf.json").read_text(encoding="utf-8"))
need = {e["case_id"] for e in probe}
cases = {c.case_id: c for c in iter_cases(DEFAULT_ARCHIVE, TRAIN_SPLIT) if c.case_id in need}
DIGIT = {"8": "supports", "1": "opposes", "5": "abstain"}

def stance(rep):
    if rep is None: return "unparsed"
    return "abstain" if rep.get("abstain") else "supports" if rep.get("score", 0) >= 0.5 else "opposes"

def post(path, body):
    r = urllib.request.Request(config["base_url"] + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=600))

def parse(text):
    m = re.search(r"\{.*\}", text, re.S)
    try: return json.loads(m.group(0)) if m else None
    except ValueError: return None

def run(i):
    e = probe[i]; req = build_request(EVIDENCE_TOOLS[e["task"]](cases[e["case_id"]]), e["task"], config, policy)
    same = req["messages"] == e["messages"]
    chat = parse(post("/api/chat", req)["message"]["content"])
    raw = post("/api/generate", {"model": config["model"], "prompt": raw_prompts[i], "raw": True, "stream": False,
                                 "options": {**config["options"], "num_predict": 400}})["response"]
    return {"case_id": e["case_id"], "task": e["task"], "subset": e["subset"], "target": e["kind"], "messages_identical": same,
            "hf": DIGIT.get(hf[i]["score"]["argmax"], "other:" + hf[i]["score"]["argmax"]), "hf_p_target": hf[i]["score"]["p_target"],
            "served_chat": stance(chat), "served_raw": stance(parse(raw)), "raw_head": raw[:80]}

assert all(h["case_id"] == p["case_id"] and h["task"] == p["task"] for h, p in zip(hf, probe))
with ThreadPoolExecutor(4) as pool:
    rows = list(pool.map(run, range(len(probe))))
s = {"n": len(rows), "messages_identical": sum(r["messages_identical"] for r in rows)}
for a, b in (("hf", "served_chat"), ("hf", "served_raw"), ("served_raw", "served_chat"), ("target", "hf"), ("target", "served_chat")):
    s[f"agree_{a}_{b}"] = sum(r[a] == r[b] for r in rows)
s["hf_vs_chat_pairs"] = {f"{k[0]}->{k[1]}": v for k, v in Counter((r["hf"], r["served_chat"]) for r in rows).items()}
s["by_role_target_correct"] = {f"{t}|{k}": {m: sum(r[m] == r["target"] for r in rows if r["task"] == t and r["target"] == k) for m in ("hf", "served_chat", "served_raw")}
                               for t in ("link", "congestion", "witness") for k in ("supports", "opposes", "abstain")}
print(json.dumps(s, indent=1))
(ROOT / "artifacts/dev/ft_audit/export_fidelity.json").write_text(json.dumps({"summary": s, "rows": rows}, indent=1) + "\n", encoding="utf-8")
