import json,sys
from collections import Counter,defaultdict
sys.path.insert(0,'.')
from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT
from iov_diagnosis.scoring import load_truth
from iov_diagnosis.select_policy import load_traces
truth={t["case_id"]:t for t in load_truth(DEFAULT_ARCHIVE,TRAIN_SPLIT)}
def stance(rep):
    if rep is None: return "none"
    if rep.get("abstain"): return "abstain"
    s=rep.get("score")
    return "supports" if s>=0.5 else "opposes"
for run in sys.argv[1:]:
    from pathlib import Path; _,tr=load_traces(Path(run),"collaborative")
    print("=== ",run)
    st=defaultdict(Counter); just=defaultdict(Counter); gate=defaultdict(Counter); bca=defaultdict(Counter)
    for c,(r,t) in tr.items():
        lab=truth[c]["detailed_label"]
        if t.get("triage") and t["triage"].get("triaged"): just[lab]["TRIAGED->"+str(r["diagnosis"])]+=1; continue
        for a in t.get("attempts",[]):
            if a.get("phase")!="first": continue
            st[(lab,a["role"])][stance(a["trace"].get("report"))]+=1
        arb=(t.get("arbitrations") or [{}])[-1]
        just[lab][r["diagnosis"]+" | "+str(arb.get("justification"))[:45]]+=1
        gate[lab][str((arb.get("witness_gate") or {}).get("passed"))]+=1
        bca[lab][str(arb.get("benign_causes_assessed"))]+=1
    for lab in sorted({k[0] for k in st}):
        print(lab)
        for role in ("link","congestion","mobility","witness"): print("   ",role,dict(st[(lab,role)]))
        print("    gate",dict(gate[lab])," benign_assessed",dict(bca[lab]))
        for k,v in just[lab].most_common(5): print("     ",v,k)
