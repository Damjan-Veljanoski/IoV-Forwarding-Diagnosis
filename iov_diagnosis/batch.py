"""Matched, single-writer, case-resumable inference. Scoring is a separate module."""

import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import platform
import sys
import time
import zipfile

from .artifacts import write_json, write_jsonl
from .collaborate import scripted_transport
from .data import (SPLITS, DEFAULT_ARCHIVE, DEFAULT_POLICY, DEFAULT_RF_DIR, DEFAULT_THRESHOLD, DEFAULT_TRAIN_SPLIT,
                   DEVELOPMENT_SPLITS, ROOT, check_baselines, check_study_archive, iter_cases)
from .decision import CAUSE_BY_ROLE, load_policy, triage
from .diagnose import digest
from .ledger import MockLedger
from .ollama import ModelError, http_chat, strict_json, validate_config
from .random_forest import load_model, predict_forest
from .single import run_single
from .threshold import predict_threshold, validate_threshold
from .workflow import run_workflow, validate_workflow

METHODS = ("threshold", "random_forest", "single_agent", "collaborative", "verifier_off")
CPU = METHODS[:2]
COSTS = ("runtime_s", "agent_calls", "tool_calls", "prompt_tokens", "completion_tokens")
# The expected key being executed in this thread; lets predict() keep its (case, method, sink) signature.
CURRENT_ENTRY = ContextVar("batch_entry", default=None)


def hashed(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def read(path):
    return strict_json(Path(path).read_text(encoding="utf-8-sig"))


def key_for(split, case_id, method, repetition):
    return hashed([split, case_id, method, repetition])


def registry():
    value = read(ROOT / "configs/batch.json")
    if value["version"] != 1 or value["methods"] != list(METHODS) or value["cpu_repetitions"] != 1:
        raise ValueError("Unknown method registry")
    concurrency = value.get("concurrency", 1)
    if type(concurrency) is not int or not 1 <= concurrency <= 16:
        raise ValueError("Registry concurrency must be an integer from 1 to 16")
    return value


def phase_and_role(request):
    try:
        phase = json.loads(request["messages"][1]["content"])["orchestration_context"]["phase"]
        role = request["format"]["properties"]["agent"]["const"]
    except (KeyError, IndexError, TypeError, ValueError):
        return None, None
    return phase, role


def shared_first_round(folder, split, case_id, repetition):
    """Collaborative's committed first round for one case and repetition: all four roles, or None.

    Eligibility is transport-level only. Each role's call returned a complete response (done) whose answer text was
    stored (trace version 2) under an integrity-checked committed record. How the collaborative case ended, and
    whether its reports were valid or verified, do not matter; verifier_off applies its own checks to the same bytes."""
    key = key_for(split, case_id, "collaborative", repetition)
    record_path = folder / "records" / (key + ".json")
    trace_path = folder / "cases" / key / "attempt_000001" / "trace.json"
    if not record_path.exists() or not trace_path.exists() or digest(trace_path) != read(record_path).get("trace_sha256"):
        return None
    saved = {}
    for attempt in read(trace_path).get("attempts", []):
        if attempt.get("phase") != "first":
            continue
        role, trace = attempt.get("role"), attempt.get("trace") or {}
        meta, content = trace.get("response"), trace.get("response_content")
        if (role in saved or role not in CAUSE_BY_ROLE or not isinstance(meta, dict) or meta.get("done") is not True
                or not isinstance(content, str) or not isinstance(trace.get("request_sha256"), str)
                or type(trace.get("runtime_s")) not in (int, float)):
            return None
        response = {"done": True, "message": {"role": "assistant", "content": content},
                    "prompt_eval_count": meta.get("prompt_tokens"), "eval_count": meta.get("completion_tokens")}
        for source, target in (("returned_model", "model"), ("done_reason", "done_reason")):
            if isinstance(meta.get(source), str):
                response[target] = meta[source]
        saved[role] = {"response": response, "request_sha256": trace["request_sha256"], "runtime_s": trace["runtime_s"],
                       "attempt_index": attempt.get("index"), "prompt_tokens": meta.get("prompt_tokens"),
                       "completion_tokens": meta.get("completion_tokens")}
    return saved if set(saved) == set(CAUSE_BY_ROLE) else None


def replaying(shared, transport, state):
    """Serve verifier_off's first-round calls from the shared set; later phases call the model. A first-round request
    that does not match the stored request byte-for-byte is a failure, never a silent fresh call."""
    def wrapped(config, request):
        phase, role = phase_and_role(request)
        if phase != "first":
            return transport(config, request)
        saved = shared.get(role)
        sent = hashlib.sha256(json.dumps(request, allow_nan=False).encode("utf-8")).hexdigest()
        if saved is None or role in state["served"] or sent != saved["request_sha256"]:
            state["mismatch"] = True
            raise ModelError("shared_first_round_mismatch", "First-round request differs from the shared collaborative request")
        state["served"].append(role)
        state["debit"] += saved["runtime_s"]
        return deepcopy(saved["response"])
    return wrapped


@contextmanager
def writer_lock(folder):
    """Kernel releases the byte/flock lock after process death; file may remain."""
    path = folder / ".batch.lock"
    with path.open("a+b") as lock:
        lock.seek(0, 2)
        if lock.tell() == 0:
            lock.write(b"0"); lock.flush()
        lock.seek(0)
        if sys.platform == "win32":
            import msvcrt
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                raise ValueError("Batch already has a writer") from None
            try:
                yield
            finally:
                lock.seek(0); msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise ValueError("Batch already has a writer") from None
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)


def expected_keys(split, cases, methods, repeats):
    return [{"case_id": case_id, "method": method, "repetition": rep,
             "case_key": key_for(split, case_id, method, rep)}
            for case_id in cases for rep in range(repeats) for method in methods if rep == 0 or method not in CPU]


def protocol_for(archive, split, cases, methods, repeats, model_path, workflow_path, policy_path,
                 threshold_path, rf_dir, mock_path, environment_path):
    concurrency = registry().get("concurrency", 1)
    inputs = {"registry": digest(ROOT / "configs/batch.json"), "archive": digest(archive)}
    if mock_path:
        inputs["mock_spec"] = digest(mock_path)
    if environment_path:
        inputs["environment"] = digest(environment_path)
    policy = load_policy(policy_path)
    validate_workflow(read(workflow_path), policy)
    inputs.update(workflow=digest(workflow_path), policy=digest(policy_path))
    if any(m not in CPU for m in methods):
        model = validate_config(read(model_path))
        inputs.update(model=digest(model_path))
        if not mock_path:
            if not environment_path:
                raise ValueError("Live LLM batches require a passed T02 environment record")
            env = read(environment_path)
            selected = env.get("ollama", {}).get("selected_model", {})
            if env.get("status") != "ready" or env.get("ollama", {}).get("status") != "inference_verified" or selected.get("name") != model["model"] or not selected.get("digest"):
                raise ValueError("Environment record is not a passed check for the configured model")
            inputs["environment"] = digest(environment_path)
    if "threshold" in methods:
        cfg = read(threshold_path)
        if cfg.get("method") != "threshold_watchdog":
            raise ValueError("Wrong threshold method config")
        validate_threshold(cfg["threshold"])
        check_baselines(threshold_config=cfg)
        inputs["threshold"] = digest(threshold_path)
    if "random_forest" in methods:
        check_baselines(rf_config=read(rf_dir / "rf_config.json"))
        inputs.update(rf_config=digest(rf_dir / "rf_config.json"), rf_model=digest(rf_dir / "model.joblib"))
    return {"version": 1, "split": split, "case_ids": cases, "methods": methods, "repeats": repeats, "concurrency": concurrency,
            "origin": "mock" if mock_path else "live" if any(m not in CPU for m in methods) else "cpu",
            "inputs_sha256": inputs, "contract_sha256": digest(ROOT / "configs/evidence_contract.json"),
            "dependency_lock_sha256": digest(ROOT / "requirements.txt"),
            "runtime": {"python": platform.python_version(), **{name: version(name) for name in ("numpy", "scikit-learn", "pydantic", "langgraph")}},
            "source_sha256": {p.name: digest(p) for p in sorted((ROOT / "iov_diagnosis").glob("*.py"))},
            "prompt_sha256": {p.name: digest(p) for p in sorted((ROOT / "prompts").glob("*.txt"))}}


class Executor:
    def __init__(self, methods, model_path, workflow_path, policy_path, threshold_path, rf_dir, mock_path, cases):
        self.methods = methods
        self.policy = load_policy(policy_path)
        self.workflow = read(workflow_path)
        self.model = validate_config(read(model_path)) if any(m not in CPU for m in methods) else None
        self.threshold = read(threshold_path)["threshold"] if "threshold" in methods else None
        self.forest = load_model(rf_dir)[0] if "random_forest" in methods else None
        self.mock = read(mock_path) if mock_path else None
        self.share = "collaborative" in methods and "verifier_off" in methods
        self.folder = self.split = None  # set by run_batch; verifier_off reads committed collaborative traces
        if self.mock:
            if self.mock.get("version") != 1 or not isinstance(self.mock.get("origin"), str) or not isinstance(self.mock.get("cases"), dict):
                raise ValueError("Mock spec requires version, origin and cases")
            for case_id in cases:
                entry = self.mock["cases"].get(case_id)
                if not isinstance(entry, dict):
                    raise ValueError("Missing mock case")
                if any(m in methods for m in ("collaborative", "verifier_off")):
                    scripted_transport(entry["collaborative"], self.model)
                if "single_agent" in methods and not isinstance(entry.get("single"), dict):
                    raise ValueError("Missing single-agent mock report")

    def predict(self, case, method, sink):
        if method == "threshold":
            result = predict_threshold(case, self.threshold); sink(result); return result
        if method == "random_forest":
            result = predict_forest(case, self.forest); sink(result); return result
        origin = "mock" if self.mock else "live"
        transport = http_chat
        if self.mock:
            entry = self.mock["cases"][case.case_id]
            if method == "single_agent":
                def transport(config, request):
                    return {"model": config["model"], "done": True, "done_reason": "stop",
                            "message": {"role": "assistant", "content": json.dumps(entry["single"], allow_nan=False)}}
            else:
                transport = scripted_transport(entry["collaborative"], self.model)
        if method == "single_agent":
            return run_single(case, self.model, self.policy, self.workflow, transport, origin, sink)
        if method == "collaborative" or not self.share:
            result = run_workflow(case, self.model, self.policy, self.workflow, transport, origin, sink,
                                  verifier_enabled=method != "verifier_off")
            return {**result, "first_round_source": "independent"} if method == "verifier_off" else result
        if triage(case, self.policy)["closed"]:
            # A triaged window makes no agent calls in either method, so there is no first round to share.
            result = run_workflow(case, self.model, self.policy, self.workflow, transport, origin, sink, verifier_enabled=False)
            return {**result, "first_round_source": "triaged_no_calls"}
        entry = CURRENT_ENTRY.get()
        shared = shared_first_round(self.folder, self.split, case.case_id, entry["repetition"])
        if shared is None:
            result = {"execution_status": "shared_first_round_unavailable", "diagnosis": None, "runtime_s": 0.,
                      "agent_calls": 0, "tool_calls": 0, "prompt_tokens": 0, "completion_tokens": 0,
                      "first_round_source": "shared",
                      "note": "Collaborative first round not complete for this case and repetition; no fresh fallback"}
            sink(result)
            return result
        # Reused calls return at once. Their original durations are debited from the case deadline so the budget
        # matches an independently executed first round; runtime_s stays the actual elapsed time.
        state = {"served": [], "debit": 0., "mismatch": False}
        clock = lambda: time.monotonic() + state["debit"]
        result = run_workflow(case, self.model, self.policy, self.workflow, replaying(shared, transport, state), origin,
                              sink, clock=clock, verifier_enabled=False)
        effective = result.get("runtime_s")
        result = {**result, "first_round_source": "shared", "reused_debit_s": state["debit"],
                  "effective_runtime_s": effective,
                  "runtime_s": effective - state["debit"] if type(effective) in (int, float) else effective,
                  "shared_first_round": [{"role": role, "source_attempt_index": shared[role]["attempt_index"],
                                          "prompt_tokens": shared[role]["prompt_tokens"],
                                          "completion_tokens": shared[role]["completion_tokens"],
                                          "original_runtime_s": shared[role]["runtime_s"]} for role in state["served"]]}
        if state["mismatch"]:
            result.update(execution_status="shared_first_round_mismatch", diagnosis=None)
        return result


def costs_of(result):
    costs = {field: result.get(field) for field in COSTS}
    if "attempts" in result:
        calls = [a["trace"] for a in result["attempts"] if a.get("trace", {}).get("agent_calls")]
        for name in ("prompt_tokens", "completion_tokens"):
            values = [a.get(name) for a in calls]
            costs[name] = sum(values) if all(v is not None for v in values) else None
    return costs


def commit_terminal(folder, key, record):
    path = folder / "records" / (key + ".json")
    if path.exists() and read(path) != record:
        raise ValueError("Terminal record cannot be replaced")
    write_json(path, record)


def validate_record(folder, record, expected, manifest):
    for key in ("case_id", "method", "repetition", "case_key"):
        if record.get(key) != expected[key]:
            raise ValueError("Terminal case/method/repetition mismatch")
    if record.get("run_id") != manifest["run_id"] or record.get("protocol_sha256") != manifest["protocol_sha256"] or record.get("split") != manifest["protocol"]["split"]:
        raise ValueError("Terminal run/protocol mismatch")
    trace = folder / "cases" / expected["case_key"] / "attempt_000001" / "trace.json"
    if not trace.exists() or digest(trace) != record.get("trace_sha256"):
        raise ValueError("Terminal trace integrity failure")


def recover(folder, expected, manifest):
    terminal = folder / "records" / (expected["case_key"] + ".json")
    attempt = folder / "cases" / expected["case_key"] / "attempt_000001"
    if terminal.exists():
        record = read(terminal); validate_record(folder, record, expected, manifest)
        known = manifest.get("terminal_sha256", {}).get(expected["case_key"])
        if known and digest(terminal) != known:
            raise ValueError("Terminal record hash mismatch")
        if not (attempt / "outcome.json").exists() or read(attempt / "outcome.json") != record:
            raise ValueError("Terminal/outcome disagreement")
        return record
    if not attempt.exists():
        return None
    if (attempt / "outcome.json").exists():
        record = read(attempt / "outcome.json"); validate_record(folder, record, expected, manifest)
    else:
        # A crash does not grant another inference budget or erase prior costs.
        trace_path = attempt / "trace.json"
        if not trace_path.exists():
            write_json(trace_path, {"execution_status": "interrupted", "note": "No durable response trace"})
        partial = read(trace_path)
        record = {**expected, "run_id": manifest["run_id"], "protocol_sha256": manifest["protocol_sha256"],
                  "split": manifest["protocol"]["split"],
                  "origin": "deterministic" if expected["method"] in CPU else manifest["protocol"]["origin"],
                  "execution_status": "interrupted", "diagnosis": None,
                  **{field: None for field in COSTS}, "known_partial_costs": costs_of(partial),
                  "trace_sha256": digest(trace_path), "attempt": 1,
                  "note": "Interrupted attempt retained as failure; no automatic re-execution"}
        write_json(attempt / "outcome.json", record)
        write_json(attempt / "state.json", {"status": "interrupted"})
    commit_terminal(folder, expected["case_key"], record)
    return record


def execute_one(folder, expected, manifest, case, executor):
    attempt = folder / "cases" / expected["case_key"] / "attempt_000001"
    attempt.mkdir(parents=True, exist_ok=False)
    write_json(attempt / "state.json", {"status": "running", "case_key": expected["case_key"]})
    metadata = {**expected, "split": case.split, "run_id": manifest["run_id"], "protocol_sha256": manifest["protocol_sha256"]}

    def sink(trace):
        write_json(attempt / "trace.json", {**trace, **metadata})
    sink({"execution_status": "running", "note": "Dispatch checkpoint"})
    started = time.perf_counter()
    token = CURRENT_ENTRY.set(expected)
    try:
        result = executor.predict(case, expected["method"], sink)
    except Exception as error:
        partial = read(attempt / "trace.json")
        result = {"execution_status": "runner_error", "diagnosis": None, "error_type": type(error).__name__,
                  **{k: partial.get(k) for k in COSTS}, "runtime_s": time.perf_counter()-started}
    finally:
        CURRENT_ENTRY.reset(token)
    sink(result)
    if result.get("execution_status") == "completed" and result.get("diagnosis") not in ("benign", "malicious", "insufficient_evidence"):
        result = {**result, "execution_status": "invalid_output", "diagnosis": None}; sink(result)
    status = result["execution_status"]
    record = {**metadata, "origin": "deterministic" if expected["method"] in CPU else manifest["protocol"]["origin"],
              "execution_status": status, "diagnosis": result.get("diagnosis") if status == "completed" else None,
              **costs_of(result), "attempt": 1, "trace_sha256": digest(attempt / "trace.json"),
              "requires_remote_check": bool(result.get("budget", {}).get("local_wait_expired"))}
    for name in ("first_round_source", "reused_debit_s", "effective_runtime_s"):
        if name in result:
            record[name] = result[name]
    shared = result.get("shared_first_round")
    if shared is not None:
        record["shared_first_round_calls"] = len(shared)
        for name in ("prompt_tokens", "completion_tokens"):
            values = [s[name] for s in shared]
            record["shared_" + name] = sum(values) if all(type(v) is int for v in values) else None
    event = result.get("simulated_ledger_event")
    if event is None:
        event = MockLedger(executor.policy["ledger_reputation_penalty"]).apply(
            expected["case_key"], "case-local-relay", record["diagnosis"], executor.workflow["simulated_reward"], status)
    record["simulated_ledger_event"] = event
    write_json(attempt / "outcome.json", record)
    write_json(attempt / "state.json", {"status": "finished"})
    commit_terminal(folder, expected["case_key"], record)
    return record


def run_pool(folder, expected, records, manifest, selected, executor, concurrency, max_new):
    """Run up to `concurrency` keys at once from one writer. Records are keyed files; the caller orders outputs.

    verifier_off waits in the queue until the same case/repetition's collaborative key has finished, so its
    first-round reuse never blocks a worker. A timeout with unknown remote state stops new dispatches and
    drains the keys already running."""
    queue = [e for e in expected if e["case_key"] not in records]
    collaborative = {(e["case_id"], e["repetition"]) for e in queue if e["method"] == "collaborative"}

    def ready(entry):
        return entry["method"] != "verifier_off" or (entry["case_id"], entry["repetition"]) not in collaborative
    count, stop, running = 0, None, {}
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        while running or (queue and stop is None):
            while queue and stop is None and len(running) < concurrency:
                if max_new is not None and count >= max_new:
                    stop = "execution_limit"; break
                index = next((i for i, e in enumerate(queue) if ready(e)), None)
                if index is None:
                    break
                entry = queue.pop(index)
                running[pool.submit(execute_one, folder, entry, manifest, selected[entry["case_id"]], executor)] = entry
                count += 1
            if not running:
                break
            done, _ = wait(running, return_when=FIRST_COMPLETED)
            for future in done:
                entry = running.pop(future)
                record = future.result()
                records[entry["case_key"]] = record
                if entry["method"] == "collaborative":
                    collaborative.discard((entry["case_id"], entry["repetition"]))
                if record.get("requires_remote_check"):
                    stop = "remote_state_unknown_after_timeout"
    return stop


def run_batch(archive, split, case_ids, methods, repeats, output_dir, *, resume=False, max_new=None,
              model_path=ROOT / "configs/diagnosis.json", workflow_path=ROOT / "configs/orchestration.json",
              policy_path=DEFAULT_POLICY, threshold_path=DEFAULT_THRESHOLD,
              rf_dir=DEFAULT_RF_DIR, mock_path=None, environment_path=None, freeze_path=None, command=None):
    operation_started = time.perf_counter()
    if split not in SPLITS or not isinstance(case_ids, list) or not case_ids or any(not isinstance(c, str) or not c for c in case_ids) or len(set(case_ids)) != len(case_ids):
        raise ValueError("Explicit unique nonempty case list and known split required")
    methods = list(methods)
    if not methods or len(set(methods)) != len(methods) or set(methods) - set(METHODS):
        raise ValueError("Methods must be unique registered names")
    if "verifier_off" in methods and "collaborative" in methods and methods.index("verifier_off") < methods.index("collaborative"):
        raise ValueError("collaborative must precede verifier_off so its first round can be shared")
    if type(repeats) is not int or not 1 <= repeats <= 100 or (max_new is not None and (type(max_new) is not int or max_new < 1)):
        raise ValueError("Invalid repetition/execution limit")
    freeze = read(freeze_path) if freeze_path else None
    if split not in DEVELOPMENT_SPLITS and (not freeze or freeze.get("version") != 1 or freeze.get("status") != "frozen"):
        raise ValueError("Test execution requires a matching frozen protocol before data loading")
    check_study_archive(archive)
    protocol = protocol_for(archive, split, case_ids, methods, repeats, model_path, workflow_path, policy_path,
                            threshold_path, rf_dir, mock_path, environment_path)
    signature = hashed(protocol)
    if split not in DEVELOPMENT_SPLITS and freeze.get("protocol_sha256") != signature:
        raise ValueError("Freeze does not match this exact protocol/case list")
    folder = Path(output_dir).resolve()
    protected = [archive, model_path, workflow_path, policy_path, threshold_path, rf_dir / "model.joblib"]
    protected += [p for p in (mock_path, environment_path, freeze_path) if p]
    if any(Path(p).resolve() == folder or folder in Path(p).resolve().parents for p in protected):
        raise ValueError("Output directory overlaps an input")
    selected = {}
    for case in iter_cases(archive, split):
        if case.case_id in case_ids:
            if case.case_id in selected:
                raise ValueError("Duplicate selected source case")
            selected[case.case_id] = case
    if set(selected) != set(case_ids):
        raise ValueError("Some requested cases are absent from the split")
    folder.mkdir(parents=True, exist_ok=True)
    with writer_lock(folder):
        manifest_path = folder / "run_manifest.json"
        if manifest_path.exists():
            manifest = read(manifest_path)
            if not resume or manifest["protocol_sha256"] != signature or manifest["protocol"] != protocol:
                raise ValueError("Existing run requires --resume with identical protocol/config/model/cases/origin")
        else:
            if resume or any(p.name != ".batch.lock" for p in folder.iterdir()):
                raise ValueError("New batch requires an empty directory; cannot resume an absent manifest")
            manifest = {"run_id": "T10-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"),
                        "task": "T10", "protocol": protocol, "protocol_sha256": signature,
                        "status": "running", "python": platform.python_version(), "terminal_sha256": {}, "operations": [],
                        "freeze_sha256": digest(freeze_path) if freeze_path else None}
            write_json(manifest_path, manifest)
            write_json(folder / "case_list.json", case_ids)
        expected = expected_keys(split, case_ids, methods, repeats)
        allowed = {e["case_key"] for e in expected}
        if any(p.stem not in allowed for p in (folder / "records").glob("*.json")):
            raise ValueError("Unexpected terminal key in output directory")
        if (folder / "cases").exists() and any(p.name not in allowed for p in (folder / "cases").iterdir()):
            raise ValueError("Unexpected attempt key in output directory")
        records = {}
        for entry in expected:
            restored = recover(folder, entry, manifest)
            if restored is not None:
                records[entry["case_key"]] = restored
        executor = Executor(methods, model_path, workflow_path, policy_path, threshold_path, rf_dir, mock_path, case_ids)
        executor.folder, executor.split = folder, split
        manifest["operations"].append({"at_utc": datetime.now(timezone.utc).isoformat(), "resume": resume,
                                       "max_new": max_new, "already_terminal": len(records),
                                       "command": command, "invocation": "CLI" if command else "run_batch API"})
        write_json(manifest_path, manifest)
        count, stop = 0, None
        try:
            if protocol["concurrency"] == 1:
                for entry in expected:
                    if entry["case_key"] in records:
                        continue
                    if max_new is not None and count >= max_new:
                        stop = "execution_limit"; break
                    record = execute_one(folder, entry, manifest, selected[entry["case_id"]], executor)
                    records[entry["case_key"]] = record; count += 1
                    if record.get("requires_remote_check"):
                        stop = "remote_state_unknown_after_timeout"; break
            else:
                stop = run_pool(folder, expected, records, manifest, selected, executor, protocol["concurrency"], max_new)
        finally:
            ordered = [records[e["case_key"]] for e in expected if e["case_key"] in records]
            write_jsonl(folder / "predictions.jsonl", ordered)
            manifest.update(status="complete" if len(records) == len(expected) else "incomplete", stop_reason=stop,
                            expected_predictions=len(expected), terminal_predictions=len(records),
                            successful_predictions=sum(r["execution_status"] == "completed" for r in ordered),
                            failed_predictions=sum(r["execution_status"] != "completed" for r in ordered),
                            terminal_sha256={e["case_key"]: digest(folder / "records" / (e["case_key"] + ".json")) for e in expected if e["case_key"] in records})
            manifest["operations"][-1]["elapsed_s"] = time.perf_counter() - operation_started
            write_json(manifest_path, manifest)
        return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--split", choices=SPLITS, default=DEFAULT_TRAIN_SPLIT)
    parser.add_argument("--cases", type=Path, required=True, help="JSON array of selected case IDs")
    parser.add_argument("--methods", nargs="+", choices=METHODS, default=list(METHODS))
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--max-new", type=int)
    for flag, default in (("model", ROOT / "configs/diagnosis.json"), ("workflow", ROOT / "configs/orchestration.json"),
                          ("policy", DEFAULT_POLICY), ("threshold", DEFAULT_THRESHOLD)):
        parser.add_argument("--" + flag + "-config", type=Path, default=default)
    parser.add_argument("--rf-dir", type=Path, default=DEFAULT_RF_DIR)
    parser.add_argument("--mock-spec", type=Path)
    parser.add_argument("--environment", type=Path)
    parser.add_argument("--freeze", type=Path)
    args = parser.parse_args()
    try:
        result = run_batch(args.archive, args.split, read(args.cases), args.methods, args.repeats, args.output_dir,
                           resume=args.resume, max_new=args.max_new, model_path=args.model_config,
                           workflow_path=args.workflow_config, policy_path=args.policy_config, threshold_path=args.threshold_config,
                           rf_dir=args.rf_dir, mock_path=args.mock_spec, environment_path=args.environment, freeze_path=args.freeze,
                           command=[sys.executable, "-m", "iov_diagnosis.batch", *sys.argv[1:]])
        print(f"{result['status']}: {result['terminal_predictions']}/{result['expected_predictions']} terminal predictions; {result['failed_predictions']} failures")
        return 0 if result["status"] == "complete" else 2
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        print(f"Batch failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
