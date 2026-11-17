"""T19: hash-checked offline workflow playback and explicit training capture."""

import argparse
import base64
from copy import deepcopy
import hashlib
import html
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from iov_diagnosis.artifacts import write_json
from iov_diagnosis.batch import expected_keys, validate_record
from iov_diagnosis.diagnose import digest
from iov_diagnosis.ollama import strict_json, validate_config


ROLES = ("link", "congestion", "mobility", "witness")
LABELS = ("benign", "malicious", "insufficient_evidence")


def read(path, limit=67108864):
    path = Path(path)
    if path.stat().st_size > limit:
        raise ValueError("Saved artifact exceeds demo size limit")
    return strict_json(path.read_text(encoding="utf-8-sig"))


def config(path=ROOT / "configs/demo.json"):
    value = read(path)
    if value.get("version") != 1 or value.get("source_stage") != "bounded_collaborative_diagnosis":
        raise ValueError("Unknown demo configuration")
    for key in ("max_source_bytes", "max_export_bytes", "max_cases", "max_frames", "max_attempts", "play_interval_ms", "child_timeout_s"):
        if type(value[key]) is not int or value[key] < 1:
            raise ValueError("Invalid demo limit: " + key)
    return value


def pick(value, keys):
    return {k: deepcopy(value[k]) for k in keys if k in value} if isinstance(value, dict) else {}


def local_file(folder, name):
    folder = Path(folder).resolve()
    path = (folder / name).resolve()
    if not path.is_relative_to(folder):
        raise ValueError("Source path escapes the supplied run")
    return path


def fresh(folder, sources=()):
    folder = Path(folder).resolve()
    if folder.exists():
        raise ValueError("Use a new demo directory; existing sources/exports are preserved")
    for source in sources:
        source = Path(source).resolve()
        if folder == source or folder in source.parents or source in folder.parents:
            raise ValueError("Demo output overlaps a source")
    return folder


def standalone(folder, limits):
    folder = Path(folder).resolve()
    manifest = read(local_file(folder, "run_manifest.json"), limits["max_source_bytes"])
    required = ("trace.json", "prediction.json", "reports.json")
    if set(manifest["artifacts_sha256"]) != set(required) or manifest["task"] != "T09":
        raise ValueError("Expected a committed T09 collaborative bundle")
    data = {}
    for name in required:
        path = local_file(folder, name)
        data[name] = read(path, limits["max_source_bytes"])
        if digest(path) != manifest["artifacts_sha256"][name]:
            raise ValueError("Source artifact hash mismatch: " + name)
    trace, prediction, reports = (data[n] for n in required)
    for key in ("run_id", "origin", "execution_status"):
        if manifest[key] != trace[key] or prediction[key] != trace[key]:
            raise ValueError("Run metadata disagrees across saved artifacts")
    for key in ("case_id", "split"):
        if prediction[key] != trace[key] or reports[key] != trace[key]:
            raise ValueError("Case identity disagrees across saved artifacts")
    for key in ("diagnosis", "decision", "simulated_ledger_event", "agent_calls", "tool_calls"):
        if prediction[key] != trace[key]:
            raise ValueError("Prediction and trace disagree: " + key)
    if reports["reports"] != trace["reports"] or reports["execution_status"] != trace["execution_status"]:
        raise ValueError("Report bundle disagrees with trace")
    provenance = pick(manifest, ("git_revision", "recorded_at_utc", "purpose", "archive_sha256", "config_sha256", "workflow_sha256",
                                 "policy_sha256", "contract_sha256", "prompt_sha256", "environment_sha256", "fixture_sha256", "source_sha256"))
    provenance.update(source_kind="T09 bundle", source_manifest_sha256=digest(folder / "run_manifest.json"),
                      artifacts_sha256=manifest["artifacts_sha256"])
    return project(trace, "collaborative", provenance, limits)


def batch_case(folder, case_key, limits):
    folder = Path(folder).resolve()
    manifest = read(local_file(folder, "run_manifest.json"), limits["max_source_bytes"])
    p = manifest["protocol"]
    if not isinstance(case_key, str) or len(case_key) != 64 or any(c not in "0123456789abcdef" for c in case_key):
        raise ValueError("Use an exact batch case_key SHA-256")
    entry = next((e for e in expected_keys(p["split"], p["case_ids"], p["methods"], p["repeats"]) if e["case_key"] == case_key), None)
    if not entry or entry["method"] not in ("collaborative", "verifier_off"):
        raise ValueError("Batch replay requires a collaborative or verifier_off terminal key")
    record_path = local_file(folder, "records/" + case_key + ".json")
    record = read(record_path, limits["max_source_bytes"])
    if digest(record_path) != manifest["terminal_sha256"].get(case_key):
        raise ValueError("Uncommitted/tampered batch terminal")
    validate_record(folder, record, entry, manifest)
    attempt = "cases/" + case_key + "/attempt_000001/"
    if read(local_file(folder, attempt + "outcome.json"), limits["max_source_bytes"]) != record:
        raise ValueError("Batch terminal/outcome disagreement")
    trace_path = local_file(folder, attempt + "trace.json")
    trace = read(trace_path, limits["max_source_bytes"])
    for key in ("case_id", "split", "run_id", "execution_status", "diagnosis"):
        if trace[key] != record[key]:
            raise ValueError("Batch trace/terminal metadata mismatch")
    provenance = pick(p, ("inputs_sha256", "contract_sha256", "dependency_lock_sha256", "runtime", "source_sha256", "prompt_sha256"))
    provenance.update(source_kind="T10 batch terminal", case_key=case_key, repetition=record["repetition"],
                      protocol_sha256=manifest["protocol_sha256"], freeze_sha256=manifest.get("freeze_sha256"),
                      source_manifest_sha256=digest(folder / "run_manifest.json"), terminal_sha256=digest(record_path), trace_sha256=digest(trace_path))
    return project(trace, entry["method"], provenance, limits)


def view(value):
    if not value:
        return None
    result = pick(value, ("role", "cause", "status"))
    result["coverage"] = pick(value.get("coverage"), ("present", "expected", "fraction"))
    loss = value.get("loss_summary", {})
    result["loss_summary"] = {k: pick(loss[k], ("reference", "status", "value", "source_references", "unit", "provenance"))
                              for k in ("observed_shortfall_fraction", "loss_timing", "affected_packets_or_types") if k in loss}
    result["observations"] = []
    for observation in value.get("observations", []):
        item = pick(observation, ("reference", "status", "unit", "provenance", "reason", "time_basis"))
        if "value" in observation:
            raw = observation["value"]
            item["value"] = [pick(x, ("t_s", "value")) if isinstance(x, dict) else x for x in raw] if isinstance(raw, list) else raw
        if "summary" in observation:
            item["summary"] = pick(observation["summary"], ("count", "mean", "min", "max", "std", "observed_total_heading_change_deg"))
        result["observations"].append(item)
    return result


def report(value):
    if not value:
        return None
    result = pick(value, ("agent", "cause", "score", "confidence", "coverage", "abstain", "rationale"))
    result["evidence_cited"] = [pick(c, ("field", "value", "supports", "stance")) for c in value.get("evidence_cited", [])]
    return result


def verification(value):
    if not value:
        return None
    result = pick(value, ("agent", "cause", "verification", "coverage", "coverage_matches", "assessed", "abstain", "requery", "verification_mode"))
    result["passed_citations"] = [pick(c, ("field", "value", "supports", "stance")) for c in value.get("passed_citations", [])]
    result["checks"] = [pick(c, ("field", "exists_in_own_view", "value_match", "direction", "stale_or_unknown_age", "passed")) for c in value.get("checks", [])]
    return result


def decision(value):
    result = pick(value, ("diagnosis", "execution_status", "justification", "cause_support", "agent_weights", "K", "benign_causes_assessed", "debate_requested", "debate_rounds_used", "debate_condition_after_review"))
    if "witness_gate" in value:
        gate = value["witness_gate"]
        result["witness_gate"] = pick(gate, ("passed", "mode", "monitor_policy", "limitations"))
        for name in ("qualifying_monitors", "monitor_checks"):
            result["witness_gate"][name] = [pick(m, ("monitor", "source", "reference", "shortfall", "rssi", "age", "age_basis", "rejected_reasons")) for m in gate.get(name, [])]
    return result


def project(trace, method, provenance, limits):
    if trace.get("trace_version") != 1 or trace.get("stage") != limits["source_stage"] or trace.get("origin") not in ("mock", "live"):
        raise ValueError("Unsupported workflow trace/origin")
    status, diagnosis = trace["execution_status"], trace["diagnosis"]
    if status == "running" or (status == "completed" and diagnosis not in LABELS) or (status != "completed" and diagnosis is not None):
        raise ValueError("Incomplete workflow or failure promoted to a diagnosis")
    if trace["decision"]["diagnosis"] != diagnosis or trace["decision"]["execution_status"] != status:
        raise ValueError("Final decision metadata disagrees with trace")
    attempts = trace["attempts"]
    if not isinstance(attempts, list) or len(attempts) > limits["max_attempts"]:
        raise ValueError("Unsupported attempt count")
    indexed = {}
    for attempt in attempts:
        key = (attempt["role"], attempt["phase"])
        if key in indexed or key[0] not in ROLES or key[1] not in ("first", "correction", "debate"):
            raise ValueError("Duplicate or unknown role/phase")
        indexed[key] = attempt
    first_view = next((view(a["trace"].get("evidence")) for a in attempts if a["trace"].get("evidence")), None)
    frames = [{"kind": "input", "label": "Observation window", "view": first_view,
               "note": "The first saved tool view and shared loss context are shown here. Each specialist's own evidence appears at its recorded step."}]
    arbitration_index, shown = 0, set()
    for event in trace["events"]:
        action = event["action"]
        if action == "graph_node" and event["node"] in ("initial", "correct", "debate"):
            labels = {"initial": ("Four specialist views", "Each role assessed its own assigned cause using its scoped evidence."),
                      "correct": ("Bounded correction", "Affected roles had at most one correction attempt each."),
                      "debate": ("One debate round", "Peers shared frozen own-cause scores and passed citations. A changed score required verified own-view evidence.")}
            label, description = labels[event["node"]]
            frames.append({"kind": "transition", "label": label, "description": description})
        elif action == "attempt_complete":
            key = (event["role"], event["phase"])
            if key not in indexed:
                raise ValueError("Event references a missing attempt")
            if key in shown:
                raise ValueError("Duplicate completed-attempt event")
            shown.add(key)
            attempt = indexed[key]; a = attempt["trace"]
            peers = []
            if a.get("request"):
                user = strict_json(a["request"]["messages"][1]["content"])
                peers = [{**pick(p, ("cause", "score")), "passed_citations": [pick(c, ("field", "value", "supports", "stance")) for c in p.get("passed_citations", [])]}
                         for p in user.get("orchestration_context", {}).get("peers", [])]
            frames.append({"kind": "attempt", "label": key[0].title() + " · " + key[1], "role": key[0], "phase": key[1],
                           "status": a["execution_status"], "view": view(a.get("evidence")), "report": report(a.get("report")),
                           "verification": verification(a.get("verification")), "guard": verification(attempt.get("debate_guard")), "peers": peers})
        elif action == "first_arbitration":
            if arbitration_index >= len(trace["arbitrations"]):
                raise ValueError("Missing recorded arbitration")
            frames.append({"kind": "arbitration", "label": "First arbitration", "decision": decision(trace["arbitrations"][arbitration_index])})
            arbitration_index += 1
        elif action in ("correction_complete", "revision_disposition"):
            kind = "correction" if action == "correction_complete" else "revision"
            frames.append({"kind": kind, "label": event["role"].title()+" · "+("correction result" if kind == "correction" else "revision result"),
                           "disposition": pick(event, ("role", "accepted", "reason"))})
    if shown != set(indexed):
        raise ValueError("Saved event stream omits an attempt")
    frames.append({"kind": "final", "label": "Final recorded outcome"})
    if len(frames) > limits["max_frames"]:
        raise ValueError("Saved replay exceeds frame limit")
    budget = trace.get("budget", {})
    return {"case_id": trace["case_id"], "split": trace["split"], "run_id": trace["run_id"], "origin": trace["origin"], "method": method,
            "status": status, "diagnosis": diagnosis, "model": trace.get("model_config", {}).get("model", "Unknown"),
            "verifier_enabled": trace.get("verifier_enabled", True), "frames": frames, "decision": decision(trace["decision"]),
            "ledger": pick(trace.get("simulated_ledger_event", {}), ("event_id", "diagnosis", "execution_status", "reputation_loss", "payment_withheld", "payment_earned", "rediagnose")),
            "budget": pick(budget, ("local_wait_expired", "stop_reason")),
            "cost": {**{k: trace.get(k) for k in ("agent_calls", "tool_calls", "runtime_s")},
                     "known_token_subtotal": budget.get("known_token_subtotal"), "unmeasured_calls": budget.get("unmeasured_calls")},
            "policy": pick(trace.get("policy", {}), ("version", "status", "allow_local_monitor", "theta_high", "theta_benign", "kappa_min", "K_min", "verification_min", "citation_tolerance", "debate_margin", "weak_rssi_dbm", "queue_percent", "queue_drop_percent", "delay_ms", "route_changes", "speed_mps", "heading_change_deg", "witness_shortfall", "witness_fraction_spread", "ledger_reputation_penalty")),
            "limits": pick(trace.get("workflow_config", {}), ("version", "max_calls", "max_turns", "max_corrections", "max_debate_rounds", "max_seconds", "max_total_tokens", "debate_margin", "simulated_reward")),
            "limitations": deepcopy(trace.get("limitations", [])), "provenance": provenance}


def export(cases, output, limits, source_folders, demo_config=ROOT / "configs/demo.json"):
    output = fresh(output, source_folders)
    if not cases or len(cases) > limits["max_cases"]:
        raise ValueError("Invalid replay gallery size")
    data = {"version": 1, "play_interval_ms": limits["play_interval_ms"], "cases": cases}
    serialized = json.dumps(data, ensure_ascii=False, allow_nan=False)
    if len(serialized.encode()) > limits["max_export_bytes"]:
        raise ValueError("Projected replay exceeds export size limit")
    assets = ROOT / "assets/demo"
    css, js = ((assets / name).read_text(encoding="utf-8") for name in ("style.css", "viewer.js"))
    sha = lambda s: base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()
    csp = "default-src 'none'; script-src 'sha256-"+sha(js)+"'; style-src 'sha256-"+sha(css)+"'; connect-src 'none'; base-uri 'none'; form-action 'none'"
    page = '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="Content-Security-Policy" content="'+html.escape(csp, quote=True)+'"><title>IoV saved workflow replay</title><style>'+css+'</style></head><body><header><div class="eyebrow">IoV forwarding diagnosis · recorded replay</div><h1>From observations to a traceable decision</h1><p>Explore scoped evidence, verified findings and the saved coordination path.</p></header><main><div class="toolbar"><label for="case-select" class="case-title">Saved case</label><select id="case-select"></select><span id="case-id" class="small muted"></span><span id="origin" class="badge mode"></span></div><div class="layout"><nav class="card" aria-label="Replay steps"><h2>Workflow</h2><ol id="steps" class="steps"></ol></nav><section><div class="card"><div class="controls"><button id="previous" type="button">Previous</button><button id="play" type="button" aria-pressed="false">Play</button><button id="next" type="button">Next</button><input id="slider" aria-label="Replay step" type="range" min="0" value="0"><span id="step-count" class="small muted"></span></div><div id="stage" aria-live="polite"></div></div></section><aside id="summary" class="card sidebar"></aside></div><footer>Offline playback of hash-checked saved artifacts. No model calls, policy recomputation, scoring or ledger writes during playback. Source provenance and unknown usage remain visible. Case data stays in this local file.</footer><noscript>Enable JavaScript to use step playback. replay.json contains the projected record.</noscript></main><template id="replay-data">'+html.escape(serialized)+'</template><script>'+js+'</script></body></html>'
    output.mkdir(parents=True)
    # Preserve exact LF bytes used for inline CSP hashes on every platform.
    (output / "index.html").write_bytes(page.encode("utf-8"))
    write_json(output / "replay.json", data)
    write_json(output / "demo_manifest.json", {"version": 1, "kind": "recorded_workflow_replay", "cases": len(cases),
        "source_runs": [{"run_id": c["run_id"], "case_id": c["case_id"], "origin": c["origin"], "provenance": c["provenance"]} for c in cases],
        "demo_config_sha256": digest(demo_config), "tool_sha256": digest(Path(__file__)),
        "asset_sha256": {name: digest(assets / name) for name in ("style.css", "viewer.js")},
        "artifacts_sha256": {name: digest(output / name) for name in ("index.html", "replay.json")},
        "actions": {"model_calls": 0, "source_mutations": 0, "ledger_writes": 0, "truth_used": False}})
    return output


def capture(args, limits):
    output = fresh(args.output_dir)
    if args.mode == "mock" and not (args.mock_reports or args.mock_script):
        raise ValueError("Mock capture requires an explicit fixture/script")
    if args.mode == "live":
        if args.mock_reports or args.mock_script or not args.environment:
            raise ValueError("Live capture requires environment evidence and no mock inputs")
        model, env = validate_config(read(args.config)), read(args.environment)
        if env.get("status") != "ready" or env.get("ollama", {}).get("status") != "inference_verified" or env["ollama"].get("selected_model", {}).get("name") != model["model"] or not env["ollama"]["selected_model"].get("digest"):
            raise ValueError("Live capture needs a passed environment record for this model")
    command = [sys.executable, "-m", "iov_diagnosis.collaborate", "--archive", str(args.archive), "--split", "medium_train",
               "--case-id", args.case_id, "--config", str(args.config), "--workflow", str(args.workflow), "--policy", str(args.policy),
               "--output-dir", str(output / "source")]
    for flag, value in (("mock-reports", args.mock_reports), ("mock-script", args.mock_script), ("environment", args.environment)):
        if value:
            command += ["--"+flag, str(value)]
    output.mkdir(parents=True)
    started = time.perf_counter()
    try:
        run = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=limits["child_timeout_s"], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        (output / "capture.log").write_text(run.stdout+run.stderr, encoding="utf-8")
        source = standalone(output / "source", limits)
        export([source], output / "replay", limits, [output / "source"], args.demo_config)
        outcome = {"status": source["status"], "diagnosis": source["diagnosis"], "source_exit_code": run.returncode,
                   "replay_manifest_sha256": digest(output / "replay/demo_manifest.json")}
    except subprocess.TimeoutExpired:
        outcome = {"status": "local_process_timeout", "diagnosis": None,
                   "note": "No committed replay exported. Child stopped locally; remote GPU cancellation is unknown."}
    except (OSError, ValueError, KeyError, TypeError) as error:
        outcome = {"status": "capture_or_integrity_error", "diagnosis": None, "error": str(error)}
    write_json(output / "capture_manifest.json", {"version": 1, "mode": args.mode, "command": command,
        "elapsed_s": time.perf_counter()-started, "demo_config_sha256": digest(args.demo_config), **outcome})
    return 0 if outcome["status"] == "completed" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo-config", type=Path, default=ROOT / "configs/demo.json")
    sub = parser.add_subparsers(dest="action", required=True)
    replay = sub.add_parser("replay")
    source = replay.add_mutually_exclusive_group(required=True)
    source.add_argument("--run-dir", type=Path, action="append")
    source.add_argument("--batch-dir", type=Path)
    replay.add_argument("--case-key")
    replay.add_argument("--output-dir", type=Path, required=True)
    run = sub.add_parser("run")
    run.add_argument("--mode", choices=("mock", "live"), required=True)
    run.add_argument("--archive", type=Path, default=ROOT / "Monitoring-Dataset 2.zip")
    run.add_argument("--case-id", required=True)
    for name, default in (("config", "configs/diagnosis.json"), ("workflow", "configs/orchestration.json"), ("policy", "configs/decision_policy.json")):
        run.add_argument("--"+name, type=Path, default=ROOT / default)
    fixtures = run.add_mutually_exclusive_group()
    fixtures.add_argument("--mock-reports", type=Path)
    fixtures.add_argument("--mock-script", type=Path)
    run.add_argument("--environment", type=Path)
    run.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        limits = config(args.demo_config)
        if args.action == "run":
            result = capture(args, limits)
            print(f"Capture status {read(args.output_dir / 'capture_manifest.json')['status']}; {args.output_dir}")
            return result
        if args.run_dir:
            if args.case_key:
                raise ValueError("case-key is only for batch replay")
            cases = [standalone(p, limits) for p in args.run_dir]
            folders = args.run_dir
        else:
            cases = [batch_case(args.batch_dir, args.case_key, limits)]
            folders = [args.batch_dir]
        destination = export(cases, args.output_dir, limits, folders, args.demo_config)
        print(f"Exported {len(cases)} saved run(s); offline replay {destination / 'index.html'}")
        return 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print("Demo refused: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
