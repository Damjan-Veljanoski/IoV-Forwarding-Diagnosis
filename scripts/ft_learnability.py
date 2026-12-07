"""T32 diagnostic: can a role's own rule-check evidence predict its fine-tuning target kind? Fits a small classifier on
fit-half windows (features: the role's rule_checks values and holds flags; missing kept as NaN) and scores the
check-half windows. Target schemes as in scripts/ft_oracle_ceiling.py. Labels are used only to build targets."""
import json
import re
from pathlib import Path
import sys
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import balanced_accuracy_score, confusion_matrix

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts"))
from build_ft_data import CAUSE_OF_LABEL, usable  # noqa: E402
from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.decision import load_policy, rule_checks, triage  # noqa: E402
from iov_diagnosis.evidence import CAUSE_BY_ROLE, EVIDENCE_TOOLS  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402

policy = load_policy(ROOT / "artifacts/dev/ft1/policy.json")
truth = {t["case_id"]: t["detailed_label"] for t in load_truth(DEFAULT_ARCHIVE, TRAIN_SPLIT)}
halves = json.loads((ROOT / "artifacts/dev/train_analysis_v1/relay_halves.json").read_text(encoding="utf-8"))["case_half"]
check = set(json.loads((ROOT / "artifacts/dev/rule_candidates/baseline_check300/cases.json").read_text(encoding="utf-8")))
cases = [c for c in iter_cases(DEFAULT_ARCHIVE, TRAIN_SPLIT) if c.status != "invalid_input" and not triage(c, policy)["closed"]]
out = {}
for scheme in ("ft1", "evidence_benign"):
    for role in ("link", "congestion", "witness"):
        rows = []
        for c in cases:
            checks = rule_checks(EVIDENCE_TOOLS[role](c), role, policy)
            cause, gen = CAUSE_BY_ROLE[role], CAUSE_OF_LABEL[truth[c.case_id]]
            u = usable(checks); holds = [x for x in u if x["holds"]]; against = [x for x in u if not x["holds"]]
            if scheme == "ft1" or role == "witness":
                kind = "supports" if gen == cause and holds else "opposes" if gen not in (cause, "insufficient") and against else "abstain"
            else:
                kind = ("supports" if holds else "abstain") if gen == cause else ("opposes" if against else "abstain")
            # Indexed references (e.g. watchdog_reports[0]) are pooled per field: max, min, count of values; holds count.
            pooled = {}
            for x in checks:
                ref = re.sub(r"\[\d*\]", "[]", x["reference"]); v = x.get("value")
                d = pooled.setdefault(ref, {"v": [], "h": []})
                if isinstance(v, (int, float)) and not isinstance(v, bool): d["v"].append(float(v))
                if x in u: d["h"].append(float(bool(x["holds"])))
            feats = {}
            for ref, d in pooled.items():
                feats[ref + "|max"] = max(d["v"]) if d["v"] else np.nan; feats[ref + "|min"] = min(d["v"]) if d["v"] else np.nan
                feats[ref + "|n"] = len(d["v"]); feats[ref + "|holds"] = sum(d["h"]) if d["h"] else np.nan
            rows.append((c.case_id, feats, kind))
        keys = sorted({k for _, f, _ in rows for k in f})
        X = np.array([[f.get(k, np.nan) for k in keys] for _, f, _ in rows]); y = np.array([k for *_, k in rows])
        fit = np.array([halves[cid] == "fit" for cid, _, _ in rows]); te = np.array([cid in check for cid, _, _ in rows])
        clf = HistGradientBoostingClassifier(max_iter=200, random_state=0).fit(X[fit], y[fit])
        p = clf.predict(X[te]); labs = sorted(set(y))
        key = f"{scheme}|{role}"
        out[key] = {"fit_n": int(fit.sum()), "check_n": int(te.sum()), "target_counts_check": {str(l): int((y[te] == l).sum()) for l in labs},
                    "balanced_accuracy": round(balanced_accuracy_score(y[te], p), 3), "labels": [str(l) for l in labs],
                    "confusion": confusion_matrix(y[te], p, labels=labs).tolist()}
        print(key, out[key])
(ROOT / "artifacts/dev/ft1/learnability.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
