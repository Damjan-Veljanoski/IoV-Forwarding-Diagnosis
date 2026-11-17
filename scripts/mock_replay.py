"""MOCK decision-structure replay on relay_train (T24 development; no model calls, not a result).

Each specialist is replaced by an idealised rule follower: it cites every rule-bearing
reference in its own view with the correct stance (verification 1), reports the tool's
coverage, confidence 0.8, and scores its cause 0.15 + 0.7 x (share of its rule-bearing
references that favour the cause). The real arbiter and witness gate then decide. This
shows what the decision structure and rule thresholds can achieve with perfectly
rule-following agents, so that rule thresholds can be chosen on the fit half of
relay_train and checked on the other half. LLM behaviour will differ.
"""

import argparse
import itertools
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from iov_diagnosis.data import DEFAULT_ARCHIVE, iter_cases  # noqa: E402
from iov_diagnosis.decision import arbitrate, citation_index, supports_cause, witness_gate  # noqa: E402
from iov_diagnosis.evidence import CAUSE_BY_ROLE, EVIDENCE_TOOLS, shared_loss_summary  # noqa: E402

TRUTH = {"honest_normal": "benign", "honest_link_degradation": "benign", "honest_congestion_full_queue": "benign",
         "malicious_blackhole": "malicious", "malicious_selective_forwarding": "malicious",
         "uncertain_needs_more_evidence": "insufficient_evidence"}
CLASSES = ("benign", "malicious", "insufficient_evidence")


def mock_verified(view, role, policy):
    index = citation_index(view)
    references = [r for r, v in index.items() if supports_cause(r, v, role, policy) is not None]
    if role == "witness":
        duration = index.get("window.duration_s")
        references = [r for r in references if "watchdog_reports[" not in r
                      or (index.get(r.rsplit(".", 1)[0] + ".report_age_s") is not None
                          and index[r.rsplit(".", 1)[0] + ".report_age_s"] <= duration)]
    favour = [supports_cause(r, index[r], role, policy) for r in references]
    coverage = view["coverage"]["fraction"]
    if not references or coverage == 0:
        return {"agent": role, "cause": CAUSE_BY_ROLE[role], "score": 0., "confidence": 0., "coverage": coverage,
                "verification": 0., "assessed": False, "abstain": True, "passed_citations": []}
    score = 0.15 + 0.7 * sum(favour) / len(favour)
    return {"agent": role, "cause": CAUSE_BY_ROLE[role], "score": score, "confidence": 0.8, "coverage": coverage,
            "verification": 1., "assessed": True, "abstain": False, "passed_citations": []}


def metrics(pairs):
    confusion = Counter(pairs)
    f1 = []
    for c in CLASSES:
        tp = confusion[(c, c)]
        fp = sum(confusion[(t, c)] for t in CLASSES if t != c)
        fn = sum(confusion[(c, p)] for p in (*CLASSES, None) if p != c)
        prec = tp / (tp + fp) if tp + fp else 0.
        rec = tp / (tp + fn) if tp + fn else 0.
        f1.append(2 * prec * rec / (prec + rec) if prec + rec else 0.)
    benign = sum(v for (t, _), v in confusion.items() if t == "benign")
    malicious = sum(v for (t, _), v in confusion.items() if t == "malicious")
    return {"macro_f1": sum(f1) / 3, "f1": dict(zip(CLASSES, f1)),
            "far": confusion[("benign", "malicious")] / benign if benign else None,
            "malicious_recall": confusion[("malicious", "malicious")] / malicious if malicious else None,
            "decided": sum(v for (_, p), v in confusion.items() if p in ("benign", "malicious")) / len(pairs),
            "confusion": {f"{t}->{p}": v for (t, p), v in sorted(confusion.items(), key=str)}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--features", type=Path, default=ROOT / "artifacts/dev/train_analysis_v1/features.jsonl")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--max-far", type=float, default=0.05)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit("Output exists")
    meta = {}
    for line in args.features.open(encoding="utf-8"):
        row = json.loads(line)
        meta[row["case_id"]] = (TRUTH[row["label"]], row["half"])
    cases = list(iter_cases(DEFAULT_ARCHIVE, "relay_train"))
    views = {c.case_id: {role: EVIDENCE_TOOLS[role](c) for role in EVIDENCE_TOOLS} for c in cases}
    shortfall = {c.case_id: shared_loss_summary(c)["observed_shortfall_fraction"]["value"] for c in cases}

    fixed = {"citation_tolerance": 1e-6, "debate_margin": 0.15, "kappa_min": 0.5, "K_min": 0.5,
             "queue_percent": 80, "queue_drop_percent": 60, "delay_ms": 100,
             "route_changes": 6, "speed_mps": 18, "heading_change_deg": 100, "allow_local_monitor": True,
             "witness_fraction_spread": 1.0, "negligible_loss_fraction": 0.12}
    rule_grid = {"weak_rssi_dbm": [-70, -75, -80], "witness_shortfall": [0.3, 0.4, 0.5, 0.6]}
    decision_grid = {"theta_high": [0.2, 0.3, 0.4, 0.5, 0.6], "theta_benign": [0.2, 0.3, 0.4, 0.5, 0.6]}
    results = []
    for weak, ws in itertools.product(rule_grid["weak_rssi_dbm"], rule_grid["witness_shortfall"]):
        policy = {**fixed, "weak_rssi_dbm": weak, "witness_shortfall": ws, "gate_witness_shortfall": ws, "gate_contradiction_shortfall": ws}
        prepared = []
        for c in cases:
            verified = {role: mock_verified(views[c.case_id][role], role, policy) for role in EVIDENCE_TOOLS}
            prepared.append((c, verified, witness_gate(c, policy)))
        for th, tb in itertools.product(decision_grid["theta_high"], decision_grid["theta_benign"]):
            p = {**policy, "theta_high": th, "theta_benign": tb}
            pairs = {"fit": [], "check": []}
            for c, verified, gate in prepared:
                truth, half = meta[c.case_id]
                s = shortfall[c.case_id]
                pred = "benign" if s is not None and s <= p["negligible_loss_fraction"] else arbitrate(verified, gate, p)["diagnosis"]
                pairs[half].append((truth, pred))
            results.append({"weak_rssi_dbm": weak, "witness_shortfall": ws, "theta_high": th, "theta_benign": tb,
                            "fit": metrics(pairs["fit"]), "check": metrics(pairs["check"])})
    eligible = [r for r in results if r["fit"]["far"] <= args.max_far]
    eligible.sort(key=lambda r: (-r["fit"]["macro_f1"], -r["fit"]["malicious_recall"]))
    out = {"kind": "MOCK idealised rule-following specialists; not a measured result", "fixed": fixed,
           "rule_grid": rule_grid, "decision_grid": decision_grid, "max_far": args.max_far,
           "selection": "max fit-half macro-F1 subject to fit-half FAR <= max_far; tie-break malicious recall",
           "top": eligible[:10], "all": results}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    for r in eligible[:10]:
        print(r["weak_rssi_dbm"], r["witness_shortfall"], r["theta_high"], r["theta_benign"],
              "fit", round(r["fit"]["macro_f1"], 3), round(r["fit"]["far"], 3), round(r["fit"]["malicious_recall"], 3), round(r["fit"]["decided"], 3),
              "check", round(r["check"]["macro_f1"], 3), round(r["check"]["far"], 3), round(r["check"]["malicious_recall"], 3))


if __name__ == "__main__":
    main()
