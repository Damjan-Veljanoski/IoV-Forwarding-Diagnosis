"""Rule-imposed ceiling on relay_validation (validation-informed, Amendment 1; no model outputs are read).

Uses the deterministic reachability of scripts/evidence_audit.py under the current triage, rule table and gate:
a malicious window can be accused only if the witness has a verifiable supporting rule, the coverage conditions
hold and the gate passes; a benign window can be cleared only if some benign role has a supporting rule with
coverage >= theta_benign; triaged windows are closed as benign.

Two quantities per policy:
- proven_upper_bound: every class gets perfect precision and its maximum reachable recall R; per-class F1 is then
  at most 2R / (1 + R). Macro-F1 of any model under these rules cannot exceed the mean.
- constructed_assignment: macro-F1 of one feasible assignment (correct whenever reachable, insufficient evidence
  otherwise). Achievable in principle, but not proven maximal.
"""

import argparse
import json
from pathlib import Path
import sys

from sklearn.metrics import f1_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from evidence_audit import deterministic  # noqa: E402
from iov_diagnosis.data import DEFAULT_ARCHIVE, VALIDATION_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.decision import load_policy  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402

LABELS = ["benign", "malicious", "insufficient_evidence"]
POLICIES = {"development": ROOT / "configs/decision_policy.json",
            "selected_17_nov": ROOT / "artifacts/validation/policy_selection/selected_policy.json"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts/dev/evidence_audit/ceiling.json")
    args = parser.parse_args()
    truth = {t["case_id"]: t for t in load_truth(DEFAULT_ARCHIVE, VALIDATION_SPLIT)}
    cases = list(iter_cases(DEFAULT_ARCHIVE, VALIDATION_SPLIT))
    report = {"split": VALIDATION_SPLIT, "windows": len(cases), "note": __doc__.strip().splitlines()[0], "policies": {}}
    for name, path in POLICIES.items():
        policy = load_policy(path)
        y, constructed = [], []
        reachable = {label: 0 for label in LABELS}
        support = {label: 0 for label in LABELS}
        for case in cases:
            t = truth[case.case_id]["diagnosis"]
            y.append(t)
            support[t] += 1
            d = deterministic(case, policy)
            if d["status"] == "invalid_input":
                ok, pred = False, "failed"
            elif d["triaged"]:
                ok, pred = t == "benign", "benign"
            else:
                ok = d["malicious_reachable"] if t == "malicious" else d["benign_reachable"] if t == "benign" else True
                pred = t if ok else "insufficient_evidence"
            reachable[t] += ok
            constructed.append(pred)
        recall = {label: reachable[label] / support[label] for label in LABELS}
        f1_bound = {label: 2 * r / (1 + r) for label, r in recall.items()}
        report["policies"][name] = {
            "policy_file": path.relative_to(ROOT).as_posix(),
            "reachable_correct": {label: f"{reachable[label]}/{support[label]}" for label in LABELS},
            "proven_upper_bound": {"per_class_f1_max": {k: round(v, 4) for k, v in f1_bound.items()},
                                   "macro_f1_max": round(sum(f1_bound.values()) / len(LABELS), 4)},
            "constructed_assignment_macro_f1": round(f1_score(y, constructed, labels=LABELS, average="macro", zero_division=0), 4)}
    report["b2_validation_macro_f1"] = 0.9235
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(report["policies"], indent=1))


if __name__ == "__main__":
    main()
