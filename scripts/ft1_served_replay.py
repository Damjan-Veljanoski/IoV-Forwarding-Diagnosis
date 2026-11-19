"""Replay fit-half (training) and check-half requests for congestion/link on malicious windows against served ft1."""
import json, sys, urllib.request, random
from collections import Counter
sys.path.insert(0,'.')
from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases
from iov_diagnosis.decision import load_policy
from iov_diagnosis.diagnose import build_request
from iov_diagnosis.evidence import EVIDENCE_TOOLS
from iov_diagnosis.scoring import load_truth
truth={t["case_id"]:t["detailed_label"] for t in load_truth(DEFAULT_ARCHIVE,TRAIN_SPLIT)}
rows=[json.loads(l) for l in open('artifacts/local/ft1/train.jsonl',encoding='utf-8')]
policy=load_policy('artifacts/dev/ft1/policy.json'); config=json.load(open('artifacts/dev/ft1/model.json'))
cases={c.case_id:c for c in iter_cases(DEFAULT_ARCHIVE,TRAIN_SPLIT)}
def st(rep): return "abstain" if rep.get("abstain") else ("supports" if rep["score"]>=0.5 else "opposes")
def chat(req):
    b=json.dumps(req).encode(); r=urllib.request.Request(config["base_url"]+"/api/chat",data=b,headers={"Content-Type":"application/json"})
    return json.loads(json.load(urllib.request.urlopen(r,timeout=600))["message"]["content"])
rng=random.Random(1); res=Counter(); same_prompt=0
pick=[r for r in rows if r["task"]=="congestion" and truth[r["case_id"]] in ("malicious_blackhole","malicious_selective_forwarding")]
for r in rng.sample(pick, 12):
    req=build_request(EVIDENCE_TOOLS["congestion"](cases[r["case_id"]]),"congestion",config,policy)
    same_prompt += req["messages"]==r["messages"]
    got=chat(req); tgt=json.loads(r["completion"])
    res[(st(tgt),st(got))]+=1
print("train congestion/malicious (target,got):",dict(res),"prompt identical:",same_prompt,"/12")
print("request keys:", list(req), {k:req[k] for k in req if k not in ("messages","format")}, "format" in req)
