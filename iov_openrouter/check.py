"""OpenRouter preflight: public listings, key status and structured smoke calls.

No course data is sent. Smoke requests use a fixed prompt and a hand-written
synthetic window. The API key is read but never written to the record.
"""

import argparse
from datetime import datetime, timezone
from importlib.metadata import version
import json
from pathlib import Path
import platform
import subprocess
import sys
from urllib.request import Request

from iov_diagnosis.artifacts import write_json
from iov_diagnosis.data import ROOT, parse_case
from iov_diagnosis.decision import load_policy
from iov_diagnosis.diagnose import digest, run_case
from iov_diagnosis.ollama import ModelError, strict_json
from iov_diagnosis.single import run_single
from iov_diagnosis.workflow import validate_workflow

from . import transport as wire
from .transport import API, OpenRouterTransport, load_key, read_log, summarize_log, validate_routing

PACKAGES = ("numpy", "scikit-learn", "pydantic", "langgraph")
SYNTHETIC = Path(__file__).with_name("synthetic_window.json")
LISTING_LIMIT = 32 * 1024 * 1024


def fetch(url, timeout, key=None):
    headers = {"Accept": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    with wire.open_url(Request(url, headers=headers), timeout) as response:
        raw = response.read(LISTING_LIMIT + 1)
    if len(raw) > LISTING_LIMIT:
        raise ValueError("Listing exceeds the size limit")
    return json.loads(raw.decode("utf-8"))


def synthetic_case():
    """A hand-written window passed through the real evidence projection."""
    window = json.loads(SYNTHETIC.read_text(encoding="utf-8"))
    row = {"sample_id": window["sample_id"],
           "messages": [{"role": "user", "content": json.dumps(window["messages"][0]["content"])}]}
    contract = json.loads((ROOT / "configs/evidence_contract.json").read_text(encoding="utf-8"))
    case = parse_case(row, "synthetic_preflight", 1, contract)
    if case.status != "ready":
        raise ValueError("Synthetic preflight window no longer satisfies the evidence contract")
    return case


def required_parameters(routing):
    names = {"temperature", "seed", "max_tokens", "reasoning", "response_format"}
    return names | ({"structured_outputs"} if routing["structured_output"]["mode"] == "json_schema" else set())


def check_listings(config, routing, record, checks):
    models = fetch(API + "/models", 30).get("data", [])
    model = next((m for m in models if isinstance(m, dict) and m.get("id") == config["model"]), None)
    checks["model_listed"] = model is not None
    if model is None:
        raise ValueError(f"Model {config['model']} is not in OpenRouter's public listing")
    record["model"] = {key: model.get(key) for key in ("id", "canonical_slug", "context_length", "supported_parameters", "reasoning", "pricing")}
    checks["canonical_slug_accepted"] = model.get("canonical_slug") in (None, *routing["accepted_returned_models"])
    reasoning = model.get("reasoning")
    effort = routing["reasoning"]["effort"]
    if effort == "none":
        checks["reasoning_can_be_disabled"] = (reasoning.get("mandatory") is not True and "none" in reasoning.get("supported_efforts", [])
                                               if isinstance(reasoning, dict) else None)
    else:
        # OpenRouter maps an unlisted effort to the nearest supported level without saying which; record it, do not block.
        listed = reasoning.get("supported_efforts") if isinstance(reasoning, dict) else None
        record["requested_reasoning"] = {"effort": effort, "listed_efforts": listed, "effort_is_listed": effort in listed if isinstance(listed, list) else None,
                                         "token_allowance": routing["reasoning_token_allowance"]}
    listing = fetch(f"{API}/models/{config['model']}/endpoints", 30).get("data", {})
    tag = routing["routing"]["order"][0]
    endpoint = next((e for e in listing.get("endpoints", []) if isinstance(e, dict) and e.get("tag") == tag), None)
    checks["endpoint_listed"] = endpoint is not None
    if endpoint is None:
        raise ValueError(f"Endpoint {tag} is not listed for this model")
    record["endpoint"] = {key: endpoint.get(key) for key in ("tag", "provider_name", "quantization", "pricing", "supported_parameters",
                                                              "context_length", "max_completion_tokens", "status")}
    checks["provider_name_matches"] = endpoint.get("provider_name") == routing["expected_provider_name"]
    checks["quantization_matches"] = endpoint.get("quantization") in routing["routing"]["quantizations"]
    missing = sorted(required_parameters(routing) - set(endpoint.get("supported_parameters") or []))
    record["endpoint"]["missing_parameters"] = missing
    checks["endpoint_supports_parameters"] = not missing


def check_key(key, record, checks):
    data = fetch(API + "/key", 15, key).get("data", {})
    record["key"] = {name: data.get(name) for name in ("limit_remaining", "is_free_tier")}
    checks["key_accepted"] = True


def smoke(config, policy, workflow, transport, record, checks):
    """Three billed calls: the T02-style status reply, one real specialist schema, the single-agent schema."""
    payload = {"model": config["model"], "stream": False, "think": False, "options": config["options"],
               "messages": [{"role": "user", "content": 'Return JSON exactly {"status":"ok"}.'}],
               "format": {"title": "Smoke", "type": "object", "properties": {"status": {"type": "string", "enum": ["ok"]}},
                          "required": ["status"], "additionalProperties": False}}
    results = {}
    try:
        response = transport(config, payload)
        results["status_reply"] = {"status": "ok" if strict_json(response["message"]["content"]) == {"status": "ok"} else "wrong_content",
                                   "done_reason": response["done_reason"]}
    except ModelError as error:
        results["status_reply"] = {"status": error.status, "error": str(error)}
    except ValueError:
        results["status_reply"] = {"status": "wrong_content"}
    case = synthetic_case()
    specialist = run_case(case, "congestion", config, policy, transport, "live")
    single = run_single(case, config, policy, workflow, transport, "live")
    for name, result in (("specialist_report", specialist), ("single_agent_report", single)):
        results[name] = {"status": result["execution_status"], "error": result.get("error"),
                         "prompt_tokens": result.get("prompt_tokens"), "completion_tokens": result.get("completion_tokens")}
    record["smoke"] = results
    checks["status_reply"] = results["status_reply"]["status"] == "ok"
    checks["specialist_schema_completed"] = specialist["execution_status"] == "completed"
    checks["single_agent_schema_completed"] = single["execution_status"] == "completed"


def require_ready(record, config_path, routing_path, config, routing):
    """A live run needs a passed preflight for exactly this model, endpoint and configuration."""
    inner = record.get("openrouter") if isinstance(record, dict) and isinstance(record.get("openrouter"), dict) else {}
    model, endpoint = (inner.get(key) if isinstance(inner.get(key), dict) else {} for key in ("model", "endpoint"))
    if (not isinstance(record, dict) or record.get("status") != "ready" or record.get("provider") != "openrouter"
            or inner.get("status") != "inference_verified" or model.get("id") != config["model"]
            or endpoint.get("tag") != routing["routing"]["order"][0]
            or record.get("config_sha256") != digest(config_path) or record.get("routing_sha256") != digest(routing_path)):
        raise ValueError("Preflight record is not a passed check for this model, endpoint and configuration")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "configs/openrouter_diagnosis.json")
    parser.add_argument("--routing", type=Path, default=ROOT / "configs/openrouter_routing.json")
    parser.add_argument("--policy", type=Path, default=ROOT / "configs/decision_policy.json")
    parser.add_argument("--workflow", type=Path, default=ROOT / "configs/orchestration.json")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--inference", action="store_true", help="Make the three billed smoke calls (synthetic input only).")
    args = parser.parse_args(argv)
    log_path = args.output.with_name(args.output.name + ".calls.jsonl")
    if args.output.exists() or log_path.exists():
        print("Preflight failed: use a new output path; earlier records are retained", file=sys.stderr)
        return 1
    packages = {}
    for name in PACKAGES:
        try:
            packages[name] = {"version": version(name), "status": "ok"}
        except Exception as error:
            packages[name] = {"status": "unavailable", "error": str(error)}
    record = {"status": "unavailable"}
    checks = {}
    report = {"version": 1, "provider": "openrouter", "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
              "python": platform.python_version(), "os": platform.platform(),
              "git_revision": subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip() or None,
              "packages": packages,
              "development_ready": sys.version_info >= (3, 11) and all(p["status"] == "ok" for p in packages.values()),
              "source_sha256": {p.name: digest(p) for p in sorted(Path(__file__).parent.glob("*.py"))},
              "synthetic_window_sha256": digest(SYNTHETIC), "course_data_sent": False,
              "openrouter": record, "checks": checks}
    key = None
    try:
        config = strict_json(args.config.read_text(encoding="utf-8-sig"))
        routing = validate_routing(strict_json(args.routing.read_text(encoding="utf-8-sig")), config)
        policy = load_policy(args.policy)
        workflow = strict_json(args.workflow.read_text(encoding="utf-8"))
        validate_workflow(workflow, policy)
        report.update(config=config, routing=routing, config_sha256=digest(args.config), routing_sha256=digest(args.routing))
        check_listings(config, routing, record, checks)
        key = load_key(routing["api_key_env"])
        check_key(key, record, checks)
        record["status"] = "model_available"
        # Listing or key problems block the billed smoke calls.
        if args.inference and all(value is not False for value in checks.values()):
            transport = OpenRouterTransport(config, routing, log_path, key)
            smoke(config, policy, workflow, transport, record, checks)
            record["calls"] = read_log(log_path)
            record["usage"] = summarize_log(log_path)
            used = record["usage"]["reasoning_tokens"]["known_subtotal"]
            token_check = "no_reasoning_tokens" if routing["reasoning"]["effort"] == "none" else "reasoning_tokens_observed"
            checks[token_check] = not used if token_check == "no_reasoning_tokens" else used > 0
            if all(checks[name] for name in ("status_reply", "specialist_schema_completed", "single_agent_schema_completed", token_check)):
                record["status"] = "inference_verified"
    except Exception as error:
        message = str(error)
        record.update(status="unavailable", error=message.replace(key, "[key]") if key else message)
    passed = all(value is not False for value in checks.values())
    ready = report["development_ready"] and passed and record["status"] == ("inference_verified" if args.inference else "model_available")
    report["status"] = "ready" if ready else "blocked"
    write_json(args.output, report)
    print(f"{report['status']}: preflight saved to {args.output}")
    print(f"OpenRouter: {record['status']}. Failed checks: {sorted(k for k, v in checks.items() if v is False) or 'none'}.")
    return 0 if ready else 1


if __name__ == "__main__":
    sys.exit(main())
