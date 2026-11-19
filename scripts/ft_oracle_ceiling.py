"""T32 diagnostic: what would collaborative score on the 300 relay_train check-half windows if the specialists
reproduced their fine-tuning targets exactly? Targets are built for the check-half windows with the same label-driven
rules as scripts/build_ft_data.py (ft1) or an alternative scheme, passed through the real verifier, witness gate and
arbiter under the ft1 candidate policy. Mobility (never trained) is taken from a recorded run. Uses labels by design:
this is an upper bound for a target scheme, not a method, and never enters the inference path."""

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from build_ft_data import CAUSE_OF_LABEL, rationale, usable  # noqa: E402
from ft1_eval import summary  # noqa: E402
from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.decision import arbitrate, load_policy, rule_checks, triage, verify_report, witness_gate  # noqa: E402
from iov_diagnosis.evidence import CAUSE_BY_ROLE, EVIDENCE_TOOLS  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402
from iov_diagnosis.select_policy import load_traces  # noqa: E402


def target(case, role, label, policy, scheme):
    view = EVIDENCE_TOOLS[role](case)
    checks = rule_checks(view, role, policy)
    cause, generating = CAUSE_BY_ROLE[role], CAUSE_OF_LABEL[label]
    holds = [c for c in usable(checks) if c["holds"]]
    against = [c for c in usable(checks) if not c["holds"]]
    if scheme == "ft1" or role == "witness":
        kind = "supports" if generating == cause and holds else "opposes" if generating not in (cause, "insufficient") and against else "abstain"
    elif scheme == "evidence_benign":   # link/congestion: label decides only their own cause; otherwise their evidence decides
        kind = ("supports" if holds else "abstain") if generating == cause else ("opposes" if against else "abstain")
    elif scheme == "rules":             # every role: rules only, no label
        kind = "supports" if holds else "opposes" if against else "abstain"
    if scheme == "rules" and role == "witness":
        kind = "supports" if holds else "opposes" if against else "abstain"
    cited = {"supports": holds, "opposes": against, "abstain": []}[kind][:3]
    score, conf = {"supports": (0.85, 0.85), "opposes": (0.1, 0.85), "abstain": (0.5, 0.3)}[kind]
    cited = [{"field": c["reference"], "value": c["value"], "supports": cause, "stance": kind} for c in cited]
    report = {"agent": role, "cause": cause, "score": score, "confidence": conf, "coverage": view["coverage"]["fraction"],
              "evidence_cited": cited, "abstain": kind == "abstain", "rationale": rationale(cited, checks)}
    return verify_report(case, role, report, policy)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--policy", type=Path, default=ROOT / "artifacts/dev/ft1/policy.json")
    ap.add_argument("--mobility-runs", nargs="+", type=Path,
                    default=[ROOT / "artifacts/local/runs/ft1_check300", ROOT / "artifacts/local/runs/rule_baseline_check300"])
    ap.add_argument("--output", type=Path, default=ROOT / "artifacts/dev/ft1/oracle_ceiling.json")
    a = ap.parse_args()
    policy = load_policy(a.policy)
    truth = {t["case_id"]: t for t in load_truth(DEFAULT_ARCHIVE, TRAIN_SPLIT)}
    ids = json.loads((ROOT / "artifacts/dev/rule_candidates/baseline_check300/cases.json").read_text(encoding="utf-8"))
    ids = ids["case_ids"] if isinstance(ids, dict) else ids
    cases = {c.case_id: c for c in iter_cases(DEFAULT_ARCHIVE, TRAIN_SPLIT) if c.case_id in set(ids)}
    out = {"policy": a.policy.as_posix(), "windows": len(cases), "note": "label-derived upper bound; not a method", "results": {}}
    # Validation of the replay path: recorded verified reports must reproduce each run's scored macro-F1.
    for run in [*a.mobility_runs, ROOT / "artifacts/local/runs/zeroshot_candpolicy_check300"]:
        if not run.exists(): continue
        _, traces = load_traces(run, "collaborative")
        pred = {}
        for cid, (r, t) in traces.items():
            if r["execution_status"] != "completed": pred[cid] = None
            elif (t.get("decision") or {}).get("triaged"): pred[cid] = "benign"
            else: pred[cid] = arbitrate(t["verified_reports"], witness_gate(cases[cid], policy), policy)["diagnosis"]
        s = summary(pred, truth); out["results"][f"recorded|candidate_gate|run={run.name}"] = s
        print(f"recorded|{run.name}", {k: s[k] for k in ("macro_f1", "malicious_detected", "failures")})
    for run in a.mobility_runs:
        _, traces = load_traces(run, "collaborative")
        mobility = {c: (t.get("verified_reports") or {}).get("mobility") for c, (r, t) in traces.items()}
        for scheme in ("ft1", "evidence_benign", "rules"):
            for gate_name in ("candidate_gate", "no_gate"):
                pred = {}
                for cid, case in cases.items():
                    if case.status == "invalid_input":
                        pred[cid] = "insufficient_evidence"; continue
                    if triage(case, policy)["closed"]:
                        pred[cid] = "benign"; continue
                    label = truth[cid]["detailed_label"]
                    verified = {role: target(case, role, label, policy, scheme) for role in ("link", "congestion", "witness")}
                    verified["mobility"] = mobility.get(cid)
                    gate = witness_gate(case, policy) if gate_name == "candidate_gate" else {"passed": True}
                    pred[cid] = arbitrate(verified, gate, policy)["diagnosis"]
                key = f"{scheme}|{gate_name}|mobility_from={run.name}"
                out["results"][key] = summary(pred, truth)
                s = out["results"][key]
                print(key, {k: s[k] for k in ("macro_f1", "benign_false_accusations", "malicious_detected", "uncertain_accused", "insufficient_outputs")})
    a.output.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
