"""T34: summarise a teacher-forced decision probe (scripts/ft_decision_probe.py output) by subset, target kind and role,
side by side with the T33 baseline, and apply the declared acceptance (score digit correct >= 50/54 on trained examples)."""
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = {"baseline_T33": ROOT / "artifacts/dev/ft_audit/probe_overfit54.json",
        "weighted_T34": ROOT / "artifacts/dev/ft_audit/probe_overfit54_dw1.json"}


def tally(rows, key):
    out = {}
    for r in rows:
        k = r[key]
        c, n = out.get(k, (0, 0))
        out[k] = (c + bool(r["score"]["correct"]), n + 1)
    return {k: f"{c}/{n}" for k, (c, n) in sorted(out.items())}


report = {}
for name, path in RUNS.items():
    rows = json.loads(path.read_text(encoding="utf-8"))
    rep = {}
    for subset in ("train", "held_out"):
        s = [r for r in rows if r["subset"] == subset]
        rep[subset] = {"score_digit_correct": f"{sum(bool(r['score']['correct']) for r in s)}/{len(s)}",
                       "by_kind": tally(s, "kind"), "by_role": tally(s, "task"),
                       "predicted_digit": {d: sum(r["score"]["argmax"] == d for r in s) for d in sorted({r["score"]["argmax"] for r in s})},
                       "mean_completion_loss": round(statistics.mean(r["mean_loss"] for r in s), 4),
                       "mean_digit_loss": round(statistics.mean(r["score"]["loss"] for r in s), 4),
                       "abstain_correct": f"{sum(bool(r.get('abstain', {}).get('correct')) for r in s)}/{len(s)}",
                       "stance_correct": f"{sum(bool(r.get('stance', {}).get('correct')) for r in s)}/{len(s)}"}
    n_ok = int(rep["train"]["score_digit_correct"].split("/")[0])
    rep["acceptance_ge_50_of_54"] = n_ok >= 50
    report[name] = rep
out = ROOT / "artifacts/dev/ft_audit/overfit_t34_summary.json"
out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
json.dump(report, sys.stdout, indent=1)
