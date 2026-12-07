"""T32 serving check: does a model converted by our HF -> GGUF (llama.cpp Q4_K_M) -> Ollama pipeline reproduce the
official Ollama qwen3.5:9b on real requests? Replays recorded requests from the relay_train baseline run against both
model names with identical options and compares the answers (exact text, and parsed score or diagnosis)."""

import argparse
import glob
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def chat(base_url, request, model):
    body = json.dumps({**request, "model": model}).encode()
    req = urllib.request.Request(base_url + "/api/chat", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as response:
        return json.loads(response.read())["message"]["content"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=ROOT / "artifacts/local/runs/rule_baseline_check300")
    parser.add_argument("--reference", default="qwen3.5:9b")
    parser.add_argument("--candidate", default="iov-qwen35-base-q4km")
    parser.add_argument("--specialist", type=int, default=12)
    parser.add_argument("--single", type=int, default=4)
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts/dev/ft1/serving_check.json")
    args = parser.parse_args()
    requests = []
    for path in sorted(glob.glob(str(args.run_dir / "records" / "*.json"))):
        record = json.loads(Path(path).read_text(encoding="utf-8"))
        if record["agent_calls"] == 0:
            continue
        trace = json.loads((args.run_dir / "cases" / record["case_key"] / f"attempt_{record['attempt']:06d}" / "trace.json").read_text(encoding="utf-8"))
        if record["method"] == "single_agent" and sum(r[0] == "single" for r in requests) < args.single:
            requests.append(("single", record["case_id"], trace["request"]))
        elif record["method"] == "collaborative" and sum(r[0] != "single" for r in requests) < args.specialist:
            t = trace["attempts"][0]["trace"]
            requests.append((t["role"], record["case_id"], t["request"]))
        if len(requests) >= args.specialist + args.single:
            break
    base_url = json.loads((ROOT / "configs/diagnosis.json").read_text(encoding="utf-8"))["base_url"]
    rows = []
    for kind, cid, request in requests:
        a, b = chat(base_url, request, args.reference), chat(base_url, request, args.candidate)
        pa, pb = json.loads(a), json.loads(b)
        key = "diagnosis" if kind == "single" else "score"
        rows.append({"case_id": cid, "kind": kind, "identical_text": a == b, f"reference_{key}": pa.get(key), f"candidate_{key}": pb.get(key),
                     "same_decision_field": pa.get(key) == pb.get(key)})
        print(json.dumps(rows[-1]), flush=True)
    report = {"reference": args.reference, "candidate": args.candidate, "requests": len(rows),
              "identical_text": sum(r["identical_text"] for r in rows), "same_decision_field": sum(r["same_decision_field"] for r in rows), "rows": rows}
    args.output.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print({k: v for k, v in report.items() if k != "rows"})


if __name__ == "__main__":
    main()
