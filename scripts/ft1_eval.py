"""T32 evaluation of the first fine-tuning run (declared in artifacts/dev/ft1/declaration.json).

Scores the fine-tuned batch run on the 300 relay_train check-half windows against C0 (B2 fitted on the fit half,
artifacts/dev/hybrid/report.json) and the zero-shot run on the same windows. Gate variants (candidate gate, the
two-monitor gate without the single-monitor path, and no gate) are exact replays of the saved collaborative reports
and are diagnostics only."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from sklearn.metrics import f1_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.decision import arbitrate, load_policy, witness_gate  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402
from iov_diagnosis.select_policy import load_traces  # noqa: E402

LABELS = ["benign", "malicious", "insufficient_evidence"]


def summary(pred, truth):
    ids = sorted(pred)
    y = [truth[c]["diagnosis"] for c in ids]
    p = [pred[c] or "failed" for c in ids]
    benign = [c for c in ids if truth[c]["diagnosis"] == "benign"]
    mal = [c for c in ids if truth[c]["diagnosis"] == "malicious"]
    unc = [c for c in ids if truth[c]["diagnosis"] == "insufficient_evidence"]
    return {"windows": len(ids), "macro_f1": round(f1_score(y, p, labels=LABELS, average="macro", zero_division=0), 4),
            "benign_false_accusations": f"{sum(pred[c] == 'malicious' for c in benign)}/{len(benign)}",
            "malicious_detected": f"{sum(pred[c] == 'malicious' for c in mal)}/{len(mal)}",
            "uncertain_accused": f"{sum(pred[c] == 'malicious' for c in unc)}/{len(unc)}",
            "insufficient_outputs": sum(v == "insufficient_evidence" for v in pred.values()),
            "failures": sum(v is None for v in pred.values()),
            "by_detailed_label": {lab: dict(Counter(pred[c] or "failed" for c in ids if truth[c]["detailed_label"] == lab))
                                  for lab in sorted({truth[c]["detailed_label"] for c in ids})}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--policy", type=Path, default=ROOT / "artifacts/dev/ft1/policy.json")
    parser.add_argument("--zero-shot-run", type=Path, default=ROOT / "artifacts/local/runs/rule_baseline_check300")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    truth = {t["case_id"]: t for t in load_truth(DEFAULT_ARCHIVE, TRAIN_SPLIT)}
    cases = {c.case_id: c for c in iter_cases(DEFAULT_ARCHIVE, TRAIN_SPLIT)}
    policy = load_policy(args.policy)
    report = {"declaration": "artifacts/dev/ft1/declaration.json", "policy": args.policy.as_posix(), "methods": {}, "zero_shot": {}}
    c0 = json.loads((ROOT / "artifacts/dev/hybrid/report.json").read_text(encoding="utf-8"))["results"]["C0_B2"]
    report["C0_B2_fit_half"] = {k: c0[k] for k in ("macro_f1", "benign_false_accusations", "malicious_detected", "uncertain_accused", "insufficient_outputs")}
    for method in ("collaborative", "single_agent", "verifier_off"):
        manifest, traces = load_traces(args.run_dir, method)
        pred = {c: r["diagnosis"] if r["execution_status"] == "completed" else None for c, (r, _) in traces.items()}
        records = [r for r, _ in traces.values()]
        report["run_id"] = manifest["run_id"]
        entry = summary(pred, truth)
        entry["mean_runtime_s"] = round(sum(r["runtime_s"] for r in records) / len(records), 2)
        entry["mean_prompt_tokens"] = round(sum(r["prompt_tokens"] or 0 for r in records) / len(records), 1)
        entry["execution_status"] = dict(Counter(r["execution_status"] for r in records))
        if method != "single_agent":
            variants = {}
            two_monitor = {k: v for k, v in policy.items() if not k.startswith("gate_single_monitor")}
            for name, fn in (("candidate_gate", lambda c, t: arbitrate(t["verified_reports"], witness_gate(cases[c], policy), policy)),
                             ("two_monitor_gate", lambda c, t: arbitrate(t["verified_reports"], witness_gate(cases[c], two_monitor), policy)),
                             ("no_gate", lambda c, t: arbitrate(t["verified_reports"], {"passed": True}, policy))):
                vp = {}
                for c, (r, t) in traces.items():
                    if r["execution_status"] != "completed":
                        vp[c] = None
                    elif (t.get("decision") or {}).get("triaged"):
                        vp[c] = "benign"
                    else:
                        vp[c] = fn(c, t)["diagnosis"]
                variants[name] = {k: v for k, v in summary(vp, truth).items() if k != "by_detailed_label"}
            entry["gate_variants_replay"] = variants
            entry["replay_matches_recorded"] = variants["candidate_gate"]["macro_f1"] == entry["macro_f1"]
            checks = [c for _, t in traces.values() for a in t.get("attempts", []) if a.get("phase") == "first"
                      for c in ((a.get("trace") or {}).get("verification") or {}).get("checks", [])]
            entry["first_round_citation_pass_rate"] = round(sum(c["passed"] for c in checks) / len(checks), 4) if checks else None
        report["methods"][method] = entry
    for method in ("collaborative", "single_agent"):
        _, traces = load_traces(args.zero_shot_run, method)
        report["zero_shot"][method] = {k: v for k, v in summary({c: r["diagnosis"] if r["execution_status"] == "completed" else None
                                                                 for c, (r, _) in traces.items()}, truth).items() if k != "by_detailed_label"}
    best = max(report["methods"][m]["macro_f1"] for m in ("collaborative", "single_agent"))
    report["beats_C0_on_macro_f1"] = {m: report["methods"][m]["macro_f1"] > c0["macro_f1"] for m in ("collaborative", "single_agent")}
    report["gap_to_C0_best_method"] = round(best - c0["macro_f1"], 4)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    for m, e in report["methods"].items():
        print(m, {k: e[k] for k in ("macro_f1", "benign_false_accusations", "malicious_detected", "uncertain_accused", "insufficient_outputs", "failures")})
        if "gate_variants_replay" in e:
            for g, v in e["gate_variants_replay"].items():
                print("   ", g, {k: v[k] for k in ("macro_f1", "benign_false_accusations", "malicious_detected", "uncertain_accused")})
    print("C0", report["C0_B2_fit_half"]); print("zero-shot", report["zero_shot"])


if __name__ == "__main__":
    main()
