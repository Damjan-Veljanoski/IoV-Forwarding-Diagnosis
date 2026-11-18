"""T32 design exploration on the relay_train FIT half only: proven macro-F1 upper bound (perfect precision,
maximum reachable recall per class) under candidate rule tables and gates, as in scripts/rule_ceiling.py.
A higher bound only means the rules no longer forbid correct answers; it says nothing about precision."""
import itertools, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts"))
from evidence_audit import deterministic
from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases
from iov_diagnosis.decision import load_policy
from iov_diagnosis.scoring import load_truth
halves = json.loads((ROOT / "artifacts/dev/train_analysis_v1/relay_halves.json").read_text())["case_half"]
truth = {t["case_id"]: t["diagnosis"] for t in load_truth(DEFAULT_ARCHIVE, TRAIN_SPLIT)}
cases = [c for c in iter_cases(DEFAULT_ARCHIVE, TRAIN_SPLIT) if halves[c.case_id] == "fit"]
base = load_policy(ROOT / "configs/decision_policy.json")
G1 = {"gate_single_monitor_shortfall": 0.65, "gate_single_monitor_max_queue_drop_claim": 40, "gate_single_monitor_max_heading_change": 75}
def bound(pol):
    reach = {"benign": 0, "malicious": 0, "insufficient_evidence": 0}; tot = dict(reach)
    for c in cases:
        t = truth[c.case_id]; tot[t] += 1; d = deterministic(c, pol)
        if d["status"] == "invalid_input": continue
        if d["triaged"]: reach[t] += t == "benign"; continue
        reach[t] += d["malicious_reachable"] if t == "malicious" else d["benign_reachable"] if t == "benign" else 1
    r = {k: reach[k] / tot[k] for k in reach}
    return round(sum(2 * v / (1 + v) for v in r.values()) / 3, 4), {k: f"{reach[k]}/{tot[k]}" for k in reach}
rows = []
variants = [("current", {}), ("G1", G1)]
for ws, gw, rssi, head in itertools.product((0.6, 0.45, 0.35), (0.6, 0.45), (-80, -72), (100, 70)):
    v = {**G1, "witness_shortfall": ws, "gate_witness_shortfall": gw, "gate_contradiction_shortfall": min(gw, 0.6) - 0.2 if gw < 0.6 else 0.6,
         "weak_rssi_dbm": rssi, "heading_change_deg": head, "gate_single_monitor_shortfall": max(0.65, ws)}
    variants.append((f"G1 ws{ws} gw{gw} rssi{rssi} head{head}", v))
for name, v in variants:
    b, r = bound({**base, **v}); rows.append({"variant": name, "bound": b, "reachable": r}); print(f"{name:42s} bound {b}  {r}", flush=True)
out = ROOT / "artifacts/dev/rule_v2/explore_fit.json"; out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")
