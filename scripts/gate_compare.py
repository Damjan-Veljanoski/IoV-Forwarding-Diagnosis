"""Apply the declared witness-gate threshold comparison (artifacts/dev/gate_thresholds/declaration.json).

Development only (relay_train). Replays the saved collaborative verified reports of one complete run under the
current gate (A), a separate lower contradiction threshold (B) and contradiction plus confirmation thresholds (C),
with every other policy setting held at the committed development values. Also reports, as structural evidence
without any model output, the gate pass rate by truth class over every relay_train window.
"""

import argparse
from collections import Counter
import itertools
import json
from pathlib import Path
import sys

from sklearn.metrics import f1_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from iov_diagnosis.data import DEFAULT_ARCHIVE, DEFAULT_POLICY, iter_cases  # noqa: E402
from iov_diagnosis.decision import load_policy, triage, witness_gate  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402
from iov_diagnosis.select_policy import load_traces, replay  # noqa: E402

CLASSES = ["benign", "malicious", "insufficient_evidence"]


def candidates():
    yield "A", {"gate_witness_shortfall": 0.6, "gate_contradiction_shortfall": 0.6}
    for c in (0.2, 0.3, 0.4):
        yield "B", {"gate_witness_shortfall": 0.6, "gate_contradiction_shortfall": c}
    for c, w in itertools.product((0.2, 0.3, 0.4), (0.4, 0.5)):
        yield "C", {"gate_witness_shortfall": w, "gate_contradiction_shortfall": c}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--declaration", type=Path, default=ROOT / "artifacts/dev/gate_thresholds/declaration.json")
    parser.add_argument("--run-dir", type=Path, default=ROOT / "artifacts/local/runs/compare_b15_B")
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts/dev/gate_thresholds/report.json")
    args = parser.parse_args()
    declaration = json.loads(args.declaration.read_text(encoding="utf-8"))
    manifest, traces = load_traces(args.run_dir, "collaborative")
    if manifest["protocol"]["split"] != "relay_train":
        raise SystemExit("Development comparison runs on relay_train only")
    truth = {t["case_id"]: t for t in load_truth(DEFAULT_ARCHIVE, "relay_train")}
    base = load_policy(DEFAULT_POLICY)
    all_cases = list(iter_cases(DEFAULT_ARCHIVE, "relay_train"))
    cases = {c.case_id: c for c in all_cases if c.case_id in traces}
    ids = sorted(traces)
    rows = []
    for variant, keys in candidates():
        policy = {**base, **keys}
        pred = {cid: replay(cases[cid], *traces[cid], policy) for cid in ids}
        y = [truth[c]["diagnosis"] for c in ids]
        p = [pred[c] or "failed" for c in ids]
        gates = Counter()
        for cid in ids:
            if not (traces[cid][1].get("decision") or {}).get("triaged"):
                gates[(truth[cid]["diagnosis"], witness_gate(cases[cid], policy)["passed"])] += 1
        structural = Counter()
        for case in all_cases:
            if case.status == "invalid_input" or triage(case, policy)["closed"]:
                continue
            structural[(truth[case.case_id]["diagnosis"], witness_gate(case, policy)["passed"])] += 1
        rows.append({
            "variant": variant, **keys,
            "false_accusations": sum(t == "benign" and q == "malicious" for t, q in zip(y, p)),
            "benign": y.count("benign"),
            "malicious_detected": sum(t == "malicious" and q == "malicious" for t, q in zip(y, p)),
            "malicious": y.count("malicious"),
            "malicious_on_insufficient_truth": sum(t == "insufficient_evidence" and q == "malicious" for t, q in zip(y, p)),
            "insufficient_outcomes": p.count("insufficient_evidence"),
            "macro_f1": f1_score(y, p, labels=CLASSES, average="macro", zero_division=0),
            "gate_passed_by_truth_nontriaged": {f"{t}:{ok}": n for (t, ok), n in sorted(gates.items())},
            "structural_relay_train_gate_pass_rate": {
                t: structural[(t, True)] / (structural[(t, True)] + structural[(t, False)]) for t in CLASSES
                if structural[(t, True)] + structural[(t, False)]},
            "recorded_match": sum(pred[c] == traces[c][0]["diagnosis"] for c in ids),
        })
    a = rows[0]
    if a["recorded_match"] != len(ids):
        raise SystemExit(f"Variant A reproduces only {a['recorded_match']}/{len(ids)} recorded diagnoses")

    def safe(r):
        return r["false_accusations"] == 0 and r["malicious_on_insufficient_truth"] == 0

    qualifying_b = [r for r in rows if r["variant"] == "B" and safe(r) and r["malicious_detected"] >= a["malicious_detected"] + 2]
    reference = max((r["malicious_detected"] for r in qualifying_b), default=a["malicious_detected"])
    qualifying_c = [r for r in rows if r["variant"] == "C" and safe(r) and r["malicious_detected"] >= reference + 2]
    decision = {"add_gate_contradiction_shortfall": bool(qualifying_b) or bool(qualifying_c),
                "add_gate_witness_shortfall": bool(qualifying_c)}
    report = {"declaration": declaration, "run_id": manifest["run_id"], "cases": len(ids), "candidates": rows,
              "qualifying_B": [r["gate_contradiction_shortfall"] for r in qualifying_b],
              "qualifying_C": [(r["gate_contradiction_shortfall"], r["gate_witness_shortfall"]) for r in qualifying_c],
              "decision": decision}
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    for r in rows:
        print(r["variant"], "confirm", r["gate_witness_shortfall"], "contra", r["gate_contradiction_shortfall"],
              "| FA %d/%d mal %d/%d mal-on-insuff %d insuff %d F1 %.3f" % (
                  r["false_accusations"], r["benign"], r["malicious_detected"], r["malicious"],
                  r["malicious_on_insufficient_truth"], r["insufficient_outcomes"], r["macro_f1"]),
              "| gate", r["gate_passed_by_truth_nontriaged"],
              "| relay_train pass", {k: round(v, 3) for k, v in r["structural_relay_train_gate_pass_rate"].items()})
    print(decision)


if __name__ == "__main__":
    main()
