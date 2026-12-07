"""T29 measurement of the declared G candidates (artifacts/dev/rule_candidates/G_declaration.json).

--part train: M1 (deterministic gate passes on every valid relay_train check-half window) and M2 (exact replay of
the saved collaborative and verifier_off reports of the 300-window check-half baseline run), with the declared
eligibility checks E1-E5. --part validation: M3, the same replay on validation pass 1 traces (validation-informed
under SPLIT_PROTOCOL.md Amendment 1; a development estimate, not used to choose between G1 and G2).
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, VALIDATION_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.decision import load_policy, witness_gate  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402
from iov_diagnosis.select_policy import load_traces, replay  # noqa: E402

DECLARATION = ROOT / "artifacts/dev/rule_candidates/G_declaration.json"
BENIGN = ("honest_congestion_full_queue", "honest_link_degradation", "honest_normal")
MALICIOUS = ("malicious_blackhole", "malicious_selective_forwarding")
UNCERTAIN = "uncertain_needs_more_evidence"


def policies():
    base = load_policy(ROOT / "configs/decision_policy.json")
    settings = json.loads(DECLARATION.read_text(encoding="utf-8"))["settings"]
    return {"current": base, **{name: {**base, **values} for name, values in settings.items()}}


def replay_run(run_dir, split, pols):
    cases = {c.case_id: c for c in iter_cases(DEFAULT_ARCHIVE, split)}
    truth = {t["case_id"]: t for t in load_truth(DEFAULT_ARCHIVE, split)}
    out = {}
    for method in ("collaborative", "verifier_off"):
        manifest, traces = load_traces(run_dir, method)
        mismatches = [cid for cid, (r, t) in traces.items() if r["execution_status"] == "completed"
                      and replay(cases[cid], r, t, pols["current"]) != r["diagnosis"]]
        res = {"run_id": manifest["run_id"], "windows": len(traces), "current_replay_mismatches": mismatches, "settings": {}}
        base = {cid: replay(cases[cid], r, t, pols["current"]) for cid, (r, t) in traces.items()}
        for name, pol in pols.items():
            pred = {cid: replay(cases[cid], r, t, pol) for cid, (r, t) in traces.items()}
            if name != "current":
                changed = [c for c in pred if pred[c] != base[c]]
                low_loss = [c for c in changed if pred[c] == "malicious" and low_loss_monitor(cases[c], pol)]
                res.setdefault("paired_changes_vs_current", {})[name] = {
                    "recovered_attacks": by_label([c for c in changed if truth[c]["diagnosis"] == "malicious" and pred[c] == "malicious"], truth),
                    "lost_attacks": by_label([c for c in changed if truth[c]["diagnosis"] == "malicious" and base[c] == "malicious"], truth),
                    "new_benign_accusations": by_label([c for c in changed if truth[c]["diagnosis"] == "benign" and pred[c] == "malicious"], truth),
                    "new_uncertain_accusations": by_label([c for c in changed if truth[c]["diagnosis"] == "insufficient_evidence" and pred[c] == "malicious"], truth),
                    "other_changes": dict(Counter(f"{base[c]} -> {pred[c]}" for c in changed if pred[c] != "malicious" and base[c] != "malicious")),
                    "new_accusations_despite_fresh_visible_low_loss_monitor": by_label(low_loss, truth),
                    "changed_case_ids": sorted(changed)}
            label_outcomes = {}
            for label in sorted({truth[c]["detailed_label"] for c in pred}):
                label_outcomes[label] = dict(Counter(pred[c] or "failed" for c in pred if truth[c]["detailed_label"] == label))
            benign = [c for c in pred if truth[c]["diagnosis"] == "benign"]
            mal = [c for c in pred if truth[c]["diagnosis"] == "malicious"]
            unc = [c for c in pred if truth[c]["diagnosis"] == "insufficient_evidence"]
            res["settings"][name] = {
                "benign_false_accusations": f"{sum(pred[c] == 'malicious' for c in benign)}/{len(benign)}",
                "malicious_detected": f"{sum(pred[c] == 'malicious' for c in mal)}/{len(mal)}",
                "uncertain_accused": f"{sum(pred[c] == 'malicious' for c in unc)}/{len(unc)}",
                "insufficient_outputs": sum(p == "insufficient_evidence" for p in pred.values()),
                "decided_coverage": round(sum(p in ("benign", "malicious") for p in pred.values()) / len(pred), 4),
                "by_detailed_label": label_outcomes}
        out[method] = res
    return out


def by_label(ids, truth):
    return {"total": len(ids), **dict(Counter(truth[c]["detailed_label"] for c in ids))}


def low_loss_monitor(case, policy):
    """True when the window passes only by the single-monitor path although a fresh, visible monitor reports
    shortfall below gate_contradiction_shortfall (the current gate's contradiction standard)."""
    gate = witness_gate(case, policy)
    return bool(gate.get("single_monitor_path", {}).get("passed")) and bool(gate.get("contradictory_reliable_reports"))


def count(value):
    return int(value.split("/")[0])


def part_train(pols, halves):
    truth = {t["case_id"]: t["detailed_label"] for t in load_truth(DEFAULT_ARCHIVE, TRAIN_SPLIT)}
    passes = {name: Counter() for name in pols}
    despite_low = {name: Counter() for name in pols}
    total = Counter()
    for case in iter_cases(DEFAULT_ARCHIVE, TRAIN_SPLIT):
        if halves[case.case_id] != "check" or case.status == "invalid_input":
            continue
        label = truth[case.case_id]
        total[label] += 1
        for name, pol in pols.items():
            gate = witness_gate(case, pol)
            passes[name][label] += gate["passed"]
            despite_low[name][label] += bool(gate.get("single_monitor_path", {}).get("passed")) and bool(gate.get("contradictory_reliable_reports"))
    m1 = {name: {label: f"{passes[name][label]}/{total[label]}" for label in sorted(total)} for name in pols}
    m1["passes_despite_fresh_visible_low_loss_monitor"] = {name: dict(despite_low[name]) for name in pols if name != "current"}
    m2 = replay_run(ROOT / "artifacts/local/runs/rule_baseline_check300", TRAIN_SPLIT, pols)
    benign_total = sum(total[l] for l in BENIGN)
    eligibility = {}
    for name in pols:
        if name == "current":
            continue
        added_benign = sum(passes[name][l] - passes["current"][l] for l in BENIGN)
        added_mal = sum(passes[name][l] - passes["current"][l] for l in MALICIOUS)
        added_unc = passes[name][UNCERTAIN] - passes["current"][UNCERTAIN]
        fa = count(m2["collaborative"]["settings"][name]["benign_false_accusations"])
        fa0 = count(m2["collaborative"]["settings"]["current"]["benign_false_accusations"])
        checks = {
            "E1 added benign gate passes <= 3% of check-half benign windows": added_benign <= 0.03 * benign_total,
            "E2 added malicious gate passes >= 5 x added benign gate passes": added_mal >= 5 * added_benign,
            "E3 added uncertain gate passes <= 10% of check-half uncertain windows": added_unc <= 0.10 * total[UNCERTAIN],
            "E4 replay benign false accusations <= 7 and <= baseline + 3": fa <= 7 and fa <= fa0 + 3,
            "E5 current replay reproduces every recorded diagnosis": not m2["collaborative"]["current_replay_mismatches"],
        }
        eligibility[name] = {"added_gate_passes": {"benign": added_benign, "malicious": added_mal, "uncertain": added_unc,
                                                   "benign_windows": benign_total, "uncertain_windows": total[UNCERTAIN]},
                             "checks": checks, "eligible": all(checks.values())}
    return {"M1_check_half_gate_passes": m1, "M2_replay_check300": m2, "eligibility": eligibility}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--part", choices=("train", "validation"), required=True)
    parser.add_argument("--halves", type=Path, default=ROOT / "artifacts/dev/train_analysis_v1/relay_halves.json")
    args = parser.parse_args()
    pols = policies()
    out_dir = ROOT / "artifacts/dev/rule_candidates/G_results"
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.part == "train":
        halves = json.loads(args.halves.read_text(encoding="utf-8"))["case_half"]
        report = part_train(pols, halves)
        path = out_dir / "train_report.json"
    else:
        report = {"note": "M3: validation-informed development estimate (Amendment 1); not used to choose between G1 and G2",
                  "M3_validation_replay": replay_run(ROOT / "artifacts/local/runs/relay_validation_gpu", VALIDATION_SPLIT, pols)}
        path = out_dir / "validation_report.json"
    path.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items()}, indent=1)[:6000])


if __name__ == "__main__":
    main()
