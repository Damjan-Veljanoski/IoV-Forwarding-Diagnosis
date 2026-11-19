"""T34 follow-up: for the 54 trained overfit examples, group by role and rule-outcome pattern (usable rule checks,
indices collapsed, holds/fails) and compare targets with the weighted-loss probe predictions. Shows whether residual
errors sit where same-pattern examples carry different targets, and the best score a rule-pattern-only predictor could
reach on these 54 (majority target per group). Labels are read for analysis only."""
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts"))
from build_ft_data import usable  # noqa: E402
from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.decision import load_policy, rule_checks  # noqa: E402
from iov_diagnosis.evidence import EVIDENCE_TOOLS  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402

policy = load_policy(ROOT / "artifacts/dev/ft1/policy.json")
rows = [json.loads(l) for l in (ROOT / "artifacts/local/ft_audit/probe.jsonl").read_text(encoding="utf-8").splitlines()]
train = [r for r in rows if r["subset"] == "train"]
ids = {r["case_id"] for r in train}
cases = {c.case_id: c for c in iter_cases(DEFAULT_ARCHIVE, TRAIN_SPLIT) if c.case_id in ids}
label = {t["case_id"]: t["detailed_label"] for t in load_truth(DEFAULT_ARCHIVE, TRAIN_SPLIT)}
probe = {(r["case_id"], r["task"]): r for r in json.loads((ROOT / "artifacts/dev/ft_audit/probe_overfit54_dw1.json").read_text(encoding="utf-8"))}

groups = defaultdict(list)
for r in train:
    u = usable(rule_checks(EVIDENCE_TOOLS[r["task"]](cases[r["case_id"]]), r["task"], policy))
    sig = sorted({re.sub(r"\[\d*\]", "[]", x["reference"]) + ("=holds" if x["holds"] else "=fails") for x in u})
    q = probe[(r["case_id"], r["task"])]
    groups[(r["task"], "; ".join(sig))].append({"case_id": r["case_id"], "target_kind": r["kind"], "label": label[r["case_id"]],
                                                 "predicted_digit": q["score"]["argmax"], "target_digit": q["score"]["target"],
                                                 "correct": bool(q["score"]["correct"]), "p_target": q["score"]["p_target"],
                                                 "stance_present": "stance" in q})
report = {"groups": [], "rule_pattern_majority_correct": 0, "model_correct": 0, "errors_in_mixed_target_groups": 0, "errors": 0}
for (role, sig), ex in sorted(groups.items()):
    kinds = Counter(e["target_kind"] for e in ex)
    report["rule_pattern_majority_correct"] += kinds.most_common(1)[0][1]
    report["model_correct"] += sum(e["correct"] for e in ex)
    errs = sum(not e["correct"] for e in ex)
    report["errors"] += errs
    report["errors_in_mixed_target_groups"] += errs if len(kinds) > 1 else 0
    report["groups"].append({"role": role, "rule_pattern": sig, "targets": dict(kinds), "correct": f"{sum(e['correct'] for e in ex)}/{len(ex)}",
                             "examples": ex})
report["stance_missing_only_on_abstain"] = all(e["stance_present"] or e["target_kind"] == "abstain" for g in report["groups"] for e in g["examples"])
(ROOT / "artifacts/dev/ft_audit/overfit_t34_signature_check.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
print({k: v for k, v in report.items() if k != "groups"})
for g in report["groups"]:
    print(g["role"], g["targets"], g["correct"])
