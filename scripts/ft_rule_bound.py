"""T32: proven rule-imposed bound (scripts/rule_ceiling.py logic) on the 300 relay_train check-half windows under the
ft1 candidate policy. Malicious is reachable only with a verifiable supporting witness rule, coverage and the gate;
benign only with a supporting benign rule; per-class F1 <= 2R/(1+R) under perfect precision."""
import json
from pathlib import Path
import sys
from sklearn.metrics import f1_score
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts"))
from evidence_audit import deterministic  # noqa: E402
from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.decision import load_policy  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402
LABELS = ["benign", "malicious", "insufficient_evidence"]
ids = set(json.loads((ROOT / "artifacts/dev/rule_candidates/baseline_check300/cases.json").read_text(encoding="utf-8")))
truth = {t["case_id"]: t for t in load_truth(DEFAULT_ARCHIVE, TRAIN_SPLIT)}
policy = load_policy(ROOT / "artifacts/dev/ft1/policy.json")
two_monitor = {k: v for k, v in policy.items() if not k.startswith("gate_single_monitor")}
report = {"windows": len(ids), "policy": "artifacts/dev/ft1/policy.json", "c0_macro_f1": 0.9275, "variants": {}}
for name, pol in (("candidate_gate", policy), ("two_monitor_gate", two_monitor)):
    y, constructed = [], []; reach = dict.fromkeys(LABELS, 0); sup = dict.fromkeys(LABELS, 0); miss = {}
    for case in iter_cases(DEFAULT_ARCHIVE, TRAIN_SPLIT):
        if case.case_id not in ids: continue
        t = truth[case.case_id]["diagnosis"]; y.append(t); sup[t] += 1; d = deterministic(case, pol)
        if d["status"] == "invalid_input": ok, pred = False, "failed"
        elif d["triaged"]: ok, pred = t == "benign", "benign"
        else:
            ok = d["malicious_reachable"] if t == "malicious" else d["benign_reachable"] if t == "benign" else True
            pred = t if ok else "insufficient_evidence"
        reach[t] += ok; constructed.append(pred)
        if not ok: lab = truth[case.case_id]["detailed_label"]; miss[lab] = miss.get(lab, 0) + 1
    r = {l: reach[l] / sup[l] for l in LABELS}; f = {l: 2 * v / (1 + v) for l, v in r.items()}
    report["variants"][name] = {"reachable_correct": {l: f"{reach[l]}/{sup[l]}" for l in LABELS}, "unreachable_by_label": miss,
                                "proven_macro_f1_max": round(sum(f.values()) / 3, 4),
                                "constructed_assignment_macro_f1": round(f1_score(y, constructed, labels=LABELS, average="macro", zero_division=0), 4)}
    print(name, report["variants"][name])
(ROOT / "artifacts/dev/ft1/rule_bound_check300.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
