"""T32 training data for the first fine-tuning run (declared in artifacts/dev/ft1/declaration.json).

Builds chat examples from relay_train FIT-half relays only. Prompts are produced by the project's own request
builders (iov_diagnosis.diagnose.build_request and the single-agent request in iov_diagnosis.single), so training
prompts are byte-identical to inference prompts under the candidate policy. Targets: the supplied label decides the
generating cause; citations are the role's own rule_checks entries (values and stances calculated); confidence and
rationale are generated. Every specialist target is checked with the real verifier (verify_report) and every
single-agent target with the SingleReport schema. Labels never enter a prompt: the builder asserts that no label
string appears in any prompt.
"""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.decision import domain_rules, load_policy, rule_checks, triage, verify_report  # noqa: E402
from iov_diagnosis.diagnose import build_request  # noqa: E402
from iov_diagnosis.evidence import CAUSE_BY_ROLE, EVIDENCE_TOOLS  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402
from iov_diagnosis.single import PROMPT as SINGLE_PROMPT, SingleReport, all_evidence  # noqa: E402

ROLES = ("link", "congestion", "witness")
CAUSE_OF_LABEL = {"honest_link_degradation": "link", "honest_congestion_full_queue": "congestion",
                  "malicious_selective_forwarding": "malicious", "malicious_blackhole": "malicious",
                  "honest_normal": None, "uncertain_needs_more_evidence": "insufficient"}
ROLE_OF_CAUSE = {"link": "link", "congestion": "congestion", "malicious": "witness"}
FORBIDDEN = ("honest_", "malicious_", "uncertain_needs", "true_behavior", "ground_truth", "generation_case")


def usable(checks):
    return [c for c in checks if c["available"] and c.get("verifiable", True)]


def rationale(cited, checks):
    statements = {c["reference"]: c["statement"] for c in checks}
    return " ".join(statements[c["field"]] + "." for c in cited)[:1900] or "No rule-bearing evidence decides this cause."


def specialist_target(case, role, label, policy):
    view = EVIDENCE_TOOLS[role](case)
    checks = rule_checks(view, role, policy)
    cause = CAUSE_BY_ROLE[role]
    generating = CAUSE_OF_LABEL[label]
    holds = [c for c in usable(checks) if c["holds"]]
    against = [c for c in usable(checks) if not c["holds"]]
    base = {"agent": role, "cause": cause, "coverage": view["coverage"]["fraction"]}
    if generating == cause and holds:
        cited = [{"field": c["reference"], "value": c["value"], "supports": cause, "stance": "supports"} for c in holds[:3]]
        report = {**base, "score": 0.85, "confidence": 0.85, "evidence_cited": cited, "abstain": False, "kind": "supports"}
    elif generating not in (cause, "insufficient") and against:
        cited = [{"field": c["reference"], "value": c["value"], "supports": cause, "stance": "opposes"} for c in against[:3]]
        report = {**base, "score": 0.1, "confidence": 0.85, "evidence_cited": cited, "abstain": False, "kind": "opposes"}
    else:
        cited = []
        report = {**base, "score": 0.5, "confidence": 0.3, "evidence_cited": [], "abstain": True, "kind": "abstain"}
    kind = report.pop("kind")
    ordered = {"agent": report["agent"], "cause": report["cause"], "score": report["score"], "confidence": report["confidence"],
               "coverage": report["coverage"], "evidence_cited": report["evidence_cited"], "abstain": report["abstain"],
               "rationale": rationale(cited, checks)}
    verified = verify_report(case, role, ordered, policy)
    if kind != "abstain" and not verified["assessed"]:
        raise AssertionError(f"Target fails the verifier: {case.case_id} {role} {kind}")
    return view, ordered, kind


def single_target(case, label, policy):
    evidence = all_evidence(case, policy)
    diagnosis = {"link": "benign", "congestion": "benign", "malicious": "malicious", None: "benign",
                 "insufficient": "insufficient_evidence"}[CAUSE_OF_LABEL[label]]
    generating = CAUSE_OF_LABEL[label]
    checks = evidence["rule_checks"]
    if generating in ROLE_OF_CAUSE:
        pool = [c for c in usable(checks[ROLE_OF_CAUSE[generating]]) if c["holds"]]
    elif generating is None:
        pool = [c for c in usable(checks["witness"]) if not c["holds"]]
    else:
        pool = []
    cited = [{"field": c["reference"], "value": c["value"]} for c in pool[:3]]
    statements = " ".join(c["statement"] + "." for c in pool[:3])
    report = {"diagnosis": diagnosis, "confidence": 0.5 if diagnosis == "insufficient_evidence" else 0.85,
              "evidence_cited": cited, "rationale": (statements or "The observations do not decide between the causes.")[:1900]}
    SingleReport.model_validate(report)
    return evidence, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", type=Path, default=ROOT / "artifacts/dev/ft1/policy.json")
    parser.add_argument("--model-config", type=Path, default=ROOT / "configs/diagnosis.json")
    parser.add_argument("--halves", type=Path, default=ROOT / "artifacts/dev/train_analysis_v1/relay_halves.json")
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts/local/ft1/train.jsonl")
    parser.add_argument("--manifest", type=Path, default=ROOT / "artifacts/dev/ft1/data_manifest.json")
    parser.add_argument("--per-role-label", type=int, default=100)
    parser.add_argument("--single-per-label", type=int, default=90)
    args = parser.parse_args()
    policy = load_policy(args.policy)
    config = json.loads(args.model_config.read_text(encoding="utf-8"))
    halves = json.loads(args.halves.read_text(encoding="utf-8"))["case_half"]
    truth = {t["case_id"]: t["detailed_label"] for t in load_truth(DEFAULT_ARCHIVE, TRAIN_SPLIT)}
    cases = {c.case_id: c for c in iter_cases(DEFAULT_ARCHIVE, TRAIN_SPLIT)
             if halves[c.case_id] == "fit" and c.status != "invalid_input" and not triage(c, policy)["closed"]}
    by_label = defaultdict(list)
    for cid in sorted(cases):
        by_label[truth[cid]].append(cid)
    rng_s, rng_b = random.Random(32), random.Random(33)
    examples, kinds = [], Counter()
    for role in ROLES:
        for label in sorted(by_label):
            for cid in rng_s.sample(by_label[label], min(args.per_role_label, len(by_label[label]))):
                view, report, kind = specialist_target(cases[cid], role, label, policy)
                request = build_request(view, role, config, policy)
                examples.append({"case_id": cid, "task": role, "messages": request["messages"],
                                 "completion": json.dumps(report, allow_nan=False)})
                kinds[(role, label, kind)] += 1
    single_prompt = SINGLE_PROMPT.read_text(encoding="utf-8").replace("$THRESHOLDS", domain_rules(policy)) + \
        "\nSchema:\n" + json.dumps(SingleReport.model_json_schema())
    for label in sorted(by_label):
        for cid in rng_b.sample(by_label[label], min(args.single_per_label, len(by_label[label]))):
            evidence, report = single_target(cases[cid], label, policy)
            messages = [{"role": "system", "content": single_prompt},
                        {"role": "user", "content": json.dumps(evidence, allow_nan=False)}]
            examples.append({"case_id": cid, "task": "single_agent", "messages": messages,
                             "completion": json.dumps(report, allow_nan=False)})
            kinds[("single_agent", label, report["diagnosis"])] += 1
    for ex in examples:
        prompt = json.dumps(ex["messages"])
        hit = [w for w in FORBIDDEN if w in prompt]
        if hit:
            raise AssertionError(f"Label-like text {hit} in a prompt for {ex['case_id']}")
        if halves[ex["case_id"]] != "fit":
            raise AssertionError("Non-fit window in training data")
    random.Random(34).shuffle(examples)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="\n") as handle:
        for ex in examples:
            handle.write(json.dumps(ex, allow_nan=False) + "\n")
    digest = hashlib.sha256(args.output.read_bytes()).hexdigest()
    manifest = {"declaration": "artifacts/dev/ft1/declaration.json", "policy": args.policy.as_posix(),
                "output": args.output.relative_to(ROOT).as_posix(), "sha256": digest, "examples": len(examples),
                "by_task": dict(Counter(e["task"] for e in examples)),
                "eligible_fit_windows_by_label": {k: len(v) for k, v in sorted(by_label.items())},
                "target_kinds": {" | ".join(k): v for k, v in sorted(kinds.items())},
                "case_ids": sorted({e["case_id"] for e in examples})}
    args.manifest.write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in manifest.items() if k != "case_ids"}, indent=1))


if __name__ == "__main__":
    main()
