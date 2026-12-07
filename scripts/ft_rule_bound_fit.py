"""T33 correction: proven rule-imposed bound (scripts/ft_rule_bound.py logic) on the relay_train fit-half windows used by
scripts/ft_design_audit.py, for each audited arbiter variant. Malicious is reachable only with a verifiable supporting
witness rule and witness coverage >= theta_high, plus (A0/A1) assessable benign roles and mean coverage >= K_min, plus
(A0/A2) the witness gate; benign only with a supporting benign rule at coverage >= theta_benign. Per-class F1 <=
2R/(1+R) under perfect precision. An upper bound for any specialist outputs, not an achievable score."""
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts"))
from evidence_audit import deterministic  # noqa: E402
from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.decision import load_policy  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402
LABELS = ["benign", "malicious", "insufficient_evidence"]
policy = load_policy(ROOT / "artifacts/dev/ft1/policy.json")
halves = json.loads((ROOT / "artifacts/dev/train_analysis_v1/relay_halves.json").read_text(encoding="utf-8"))["case_half"]
truth = {t["case_id"]: t for t in load_truth(DEFAULT_ARCHIVE, TRAIN_SPLIT)}
audit = json.loads((ROOT / "artifacts/dev/ft_audit/design_audit.json").read_text(encoding="utf-8"))
rows = [(truth[c.case_id], deterministic(c, policy)) for c in iter_cases(DEFAULT_ARCHIVE, TRAIN_SPLIT) if halves[c.case_id] == "fit"]
report = {"windows": len(rows), "b2_oof_macro_f1": audit["b2_oof"]["macro_f1"], "variants": {}}
for a in ("A0", "A1", "A2", "A3"):
    reach, sup, miss = dict.fromkeys(LABELS, 0), dict.fromkeys(LABELS, 0), {}
    for t, d in rows:
        y = t["diagnosis"]; sup[y] += 1
        if d["status"] == "invalid_input": ok = False
        elif d["triaged"]: ok = y == "benign"
        elif y == "malicious":
            m = d["malicious_conditions"]
            ok = m["witness_supporting_rule"] and m["witness_coverage_ge_theta_high"]
            if a in ("A0", "A1"): ok = ok and m["benign_roles_assessable"] and m["mean_coverage_ge_K_min"]
            if a in ("A0", "A2"): ok = ok and d["gate"]["passed"]
        elif y == "benign": ok = d["benign_reachable"]
        else: ok = True
        reach[y] += ok
        if not ok: miss[t["detailed_label"]] = miss.get(t["detailed_label"], 0) + 1
    r = {l: reach[l] / sup[l] for l in LABELS}
    report["variants"][a] = {"reachable_correct": {l: f"{reach[l]}/{sup[l]}" for l in LABELS}, "unreachable_by_label": miss,
                             "proven_macro_f1_max": round(sum(2 * v / (1 + v) for v in r.values()) / 3, 4)}
    print(a, report["variants"][a])
(ROOT / "artifacts/dev/ft_audit/rule_bound_fit.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
