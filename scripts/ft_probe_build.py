"""T33: build the ft1 decision-probe set (declared in artifacts/dev/ft_audit/declaration.json). Up to 6 examples per
role x ft1 target kind from the ft1 training file (train) and from check-half windows outside the 300 check set
(held_out), built with the same ft1 target rule and request builder. Labels only build targets."""
import json, random
from collections import defaultdict
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts"))
from build_ft_data import FORBIDDEN, specialist_target  # noqa: E402
from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.decision import load_policy, triage  # noqa: E402
from iov_diagnosis.diagnose import build_request  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402

N = 6
policy = load_policy(ROOT / "artifacts/dev/ft1/policy.json")
config = json.loads((ROOT / "configs/diagnosis.json").read_text(encoding="utf-8"))
halves = json.loads((ROOT / "artifacts/dev/train_analysis_v1/relay_halves.json").read_text(encoding="utf-8"))["case_half"]
check300 = set(json.loads((ROOT / "artifacts/dev/rule_candidates/baseline_check300/cases.json").read_text(encoding="utf-8")))
truth = {t["case_id"]: t["detailed_label"] for t in load_truth(DEFAULT_ARCHIVE, TRAIN_SPLIT)}
kind_of = lambda comp: "abstain" if comp["abstain"] else "supports" if comp["score"] >= 0.5 else "opposes"
pools = defaultdict(list)
for line in (ROOT / "artifacts/local/ft1/train.jsonl").read_text(encoding="utf-8").splitlines():
    ex = json.loads(line)
    if ex["task"] == "single_agent": continue
    pools[("train", ex["task"], kind_of(json.loads(ex["completion"])))].append(ex)
rng = random.Random(33)
held = [c for c in iter_cases(DEFAULT_ARCHIVE, TRAIN_SPLIT) if halves[c.case_id] == "check" and c.case_id not in check300
        and c.status != "invalid_input" and not triage(c, policy)["closed"]]
rng.shuffle(held)
for c in held:
    for role in ("link", "congestion", "witness"):
        view, report, kind = specialist_target(c, role, truth[c.case_id], policy)
        key = ("held_out", role, kind)
        if len(pools[key]) >= N: continue
        req = build_request(view, role, config, policy)
        if any(w in json.dumps(req["messages"]) for w in FORBIDDEN): raise AssertionError("label text in prompt")
        pools[key].append({"case_id": c.case_id, "task": role, "messages": req["messages"], "completion": json.dumps(report, allow_nan=False)})
out = []
for key in sorted(pools):
    sel = pools[key] if key[0] == "held_out" else rng.sample(pools[key], min(N, len(pools[key])))
    out += [{**ex, "subset": key[0], "kind": key[2]} for ex in sel]
    print(key, len(sel))
p = ROOT / "artifacts/local/ft_audit/probe.jsonl"; p.parent.mkdir(parents=True, exist_ok=True)
p.write_text("".join(json.dumps(x) + "\n" for x in out), encoding="utf-8")
print(len(out), "->", p)
