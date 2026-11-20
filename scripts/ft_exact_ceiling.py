"""Exact maximum macro-F1 over every permitted final assignment, given each window's reachable outputs.

For each fit-half window (and the 300 check windows), the reachable outputs under perfect specialists are:
insufficient_evidence always (every role abstains); benign if deterministic()['benign_reachable']; malicious if the
witness supporting-rule and coverage conditions hold, plus (A0/A1) benign roles assessable and mean coverage >= K_min,
plus (A0/A2) the witness gate. Triaged windows are fixed to benign, invalid windows count as wrong.
A window whose true label is reachable is assigned that label: moving it elsewhere adds a false positive to another
class and a false negative to its own, which cannot raise any per-class F1. Every other window may take any output it
can reach; windows are grouped by (true label, reachable set) and every split of every group is enumerated.
The result is exact given these reachability conditions (scripts/evidence_audit.deterministic), which encode the
verifier and arbiter requirements; it is an upper bound for any specialist outputs under them."""
import itertools
import json
from collections import Counter
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts"))
from evidence_audit import deterministic  # noqa: E402
from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.decision import load_policy  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402

L = ("benign", "malicious", "insufficient_evidence")


def macro(conf):
    f = []
    for c in L:
        tp = conf.get((c, c), 0)
        fp = sum(v for (t, p), v in conf.items() if p == c and t != c)
        fn = sum(v for (t, p), v in conf.items() if t == c and p != c)
        f.append(2 * tp / (2 * tp + fp + fn) if tp + fp + fn else 0.0)
    return sum(f) / 3, f


def exact(rows, arbiter):
    fixed, groups = Counter(), Counter()
    for y, d in rows:
        if d["status"] == "invalid_input":
            fixed[(y, "failed")] += 1; continue
        if d["triaged"]:
            fixed[(y, "benign")] += 1; continue
        m = d["malicious_conditions"]
        mal = m["witness_supporting_rule"] and m["witness_coverage_ge_theta_high"]
        if arbiter in ("A0", "A1"):
            mal = mal and m["benign_roles_assessable"] and m["mean_coverage_ge_K_min"]
        if arbiter in ("A0", "A2"):
            mal = mal and d["gate"]["passed"]
        reach = {"insufficient_evidence"} | ({"benign"} if d["benign_reachable"] else set()) | ({"malicious"} if mal else set())
        if y in reach:
            fixed[(y, y)] += 1
        else:
            groups[(y, tuple(sorted(reach)))] += 1
    keys = list(groups)
    best = None
    # Each group splits its n windows over its allowed outputs; enumerate all compositions.
    def splits(n, k):
        if k == 1:
            yield (n,); return
        for i in range(n + 1):
            for rest in splits(n - i, k - 1):
                yield (i,) + rest
    for combo in itertools.product(*[list(splits(groups[g], len(g[1]))) for g in keys]):
        conf = Counter(fixed)
        for g, split in zip(keys, combo):
            for out, n in zip(g[1], split):
                conf[(g[0], out)] += n
        score, per = macro(conf)
        if best is None or score > best[0]:
            best = (score, per, {f"{g[0]} -> {dict(zip(g[1], s))}": groups[g] for g, s in zip(keys, combo)})
    fallback = Counter(fixed)
    for g in keys:
        fallback[(g[0], "insufficient_evidence")] += groups[g]
    return {"exact_max_macro_f1": round(best[0], 4), "per_class_f1": [round(x, 4) for x in best[1]],
            "best_assignment_of_unreachable": best[2], "insufficient_fallback_macro_f1": round(macro(fallback)[0], 4),
            "unreachable_groups": {f"{y} reach={list(r)}": n for (y, r), n in groups.items()}}


def main():
    policy = load_policy(ROOT / "artifacts/dev/ft1/policy.json")
    halves = json.loads((ROOT / "artifacts/dev/train_analysis_v1/relay_halves.json").read_text(encoding="utf-8"))["case_half"]
    check = set(json.loads((ROOT / "artifacts/dev/rule_candidates/baseline_check300/cases.json").read_text(encoding="utf-8")))
    truth = {t["case_id"]: t["diagnosis"] for t in load_truth(DEFAULT_ARCHIVE, TRAIN_SPLIT)}
    sets = {"fit_half_3061": [], "check300": []}
    for c in iter_cases(DEFAULT_ARCHIVE, TRAIN_SPLIT):
        if halves[c.case_id] == "fit":
            sets["fit_half_3061"].append((truth[c.case_id], deterministic(c, policy)))
        if c.case_id in check:
            sets["check300"].append((truth[c.case_id], deterministic(c, policy)))
    out = {"policy": "artifacts/dev/ft1/policy.json", "comparators": {"fit_half_3061": "B2 out of fold 0.8976", "check300": "C0 0.9275"}}
    for name, rows in sets.items():
        out[name] = {a: exact(rows, a) for a in ("A0", "A1", "A2", "A3")}
        for a, v in out[name].items():
            print(name, a, {k: v[k] for k in ("exact_max_macro_f1", "insufficient_fallback_macro_f1", "per_class_f1", "best_assignment_of_unreachable")})
    (ROOT / "artifacts/dev/ft_audit/exact_ceiling.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
