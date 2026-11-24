"""Bounded non-streaming OpenRouter transport; no dataset or scorer access.

Accepts the Ollama-shaped request the iov_diagnosis builders produce and returns
an Ollama-shaped response, so budgets, report validation and traces are unchanged.
"""

from datetime import datetime, timezone
import hashlib
from http.client import HTTPException
import json
import math
import os
from pathlib import Path
import re
import socket
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from iov_diagnosis.data import ROOT
from iov_diagnosis.ollama import ModelError, strict_json, validate_config

HOST = "openrouter.ai"
API = "https://" + HOST + "/api/v1"
CHAT_URL = API + "/chat/completions"
ROUTING_KEYS = {"version", "provider", "api_key_env", "model", "accepted_returned_models",
                "expected_provider_name", "routing", "reasoning", "structured_output"}
OPTIONAL_ROUTING_KEYS = {"reasoning_token_allowance"}
EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
PROVIDER_KEYS = {"order", "allow_fallbacks", "require_parameters", "data_collection", "quantizations"}
PAYLOAD_KEYS = {"model", "messages", "stream", "think", "options", "format"}
OPTION_KEYS = {"temperature", "seed", "num_ctx", "num_predict"}
HTTP_STATUS = {401: "auth_error", 403: "auth_error", 402: "insufficient_credits", 429: "rate_limited",
               404: "model_unavailable", 408: "timeout"}


class NoRedirect(HTTPRedirectHandler):
    """A redirect would forward the Authorization header to another location."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = build_opener(NoRedirect)


def open_url(request, timeout):
    return OPENER.open(request, timeout=timeout)


def text_list(value):
    return isinstance(value, list) and value and all(isinstance(v, str) and v.strip() for v in value) and len(set(value)) == len(value)


def validate_routing(routing, config):
    """Fail closed: one pinned endpoint, no fallbacks, reasoning off unless a routing file turns it on explicitly."""
    validate_config(config)
    url = urlsplit(config["base_url"])
    if url.scheme != "https" or url.hostname != HOST or url.port is not None:
        raise ValueError("OpenRouter runs require base_url https://openrouter.ai")
    if not isinstance(routing, dict) or set(routing) - OPTIONAL_ROUTING_KEYS != ROUTING_KEYS or type(routing["version"]) is not int or routing["version"] != 1:
        raise ValueError("Unknown or incomplete OpenRouter routing configuration")
    if routing["provider"] != "openrouter" or routing["model"] != config["model"]:
        raise ValueError("Routing provider/model must match the diagnosis configuration")
    if not isinstance(routing["api_key_env"], str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", routing["api_key_env"]):
        raise ValueError("api_key_env must name an environment variable")
    if not text_list(routing["accepted_returned_models"]) or routing["model"] not in routing["accepted_returned_models"]:
        raise ValueError("accepted_returned_models must list the configured model")
    if not isinstance(routing["expected_provider_name"], str) or not routing["expected_provider_name"].strip():
        raise ValueError("expected_provider_name required")
    provider = routing["routing"]
    if not isinstance(provider, dict) or set(provider) != PROVIDER_KEYS:
        raise ValueError("Unknown or incomplete provider routing")
    if not text_list(provider["order"]) or len(provider["order"]) != 1 or provider["allow_fallbacks"] is not False or provider["require_parameters"] is not True:
        raise ValueError("Pin exactly one endpoint, disable fallbacks and require parameters")
    if provider["data_collection"] not in ("deny", "allow") or not text_list(provider["quantizations"]):
        raise ValueError("Invalid data_collection or quantizations")
    reasoning = routing["reasoning"]
    if not isinstance(reasoning, dict) or set(reasoning) != {"effort", "exclude"} or reasoning["effort"] not in EFFORTS or reasoning["exclude"] is not True:
        raise ValueError("Reasoning needs a known effort and must be excluded from responses")
    allowance = routing.get("reasoning_token_allowance")
    if reasoning["effort"] == "none":
        if "reasoning_token_allowance" in routing:
            raise ValueError("A reasoning token allowance needs reasoning switched on")
    elif type(allowance) is not int or not 1 <= allowance <= 32768:
        # The project default is reasoning off; switching it on is an explicit experiment with its own output budget.
        raise ValueError("Reasoning switched on needs reasoning_token_allowance between 1 and 32768")
    output = routing["structured_output"]
    if not isinstance(output, dict) or set(output) != {"mode", "strict"} or output["mode"] not in ("json_schema", "json_object") or type(output["strict"]) is not bool:
        raise ValueError("Invalid structured_output settings")
    return routing


def load_key(name, env_path=ROOT / ".env", environ=None):
    """Environment first, then that one name from .env. The value is never logged."""
    value = (os.environ if environ is None else environ).get(name)
    path = Path(env_path)
    if not value and path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line.startswith("export "):
                line = line[7:].lstrip()
            key, separator, raw = line.partition("=")
            if line.startswith("#") or not separator or key.strip() != name:
                continue
            raw = raw.strip()
            if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
                raw = raw[1:-1]
            else:
                raw = raw.split(" #", 1)[0].strip()
            value = raw
    if not value or any(ch.isspace() or ord(ch) < 33 or ord(ch) > 126 for ch in value):
        raise ModelError("auth_error", f"API key {name} is missing or malformed in the environment and .env")
    return value


def schema_name(schema):
    title = schema.get("title") if isinstance(schema, dict) and isinstance(schema.get("title"), str) else "report"
    name = re.sub(r"[^a-z0-9_]", "_", re.sub(r"(?<!^)(?=[A-Z])", "_", title).lower())[:64]
    return name or "report"


def translate_request(payload, routing):
    """Ollama-shaped payload -> OpenRouter chat-completions body. Unknown keys are refused."""
    if not isinstance(payload, dict) or set(payload) != PAYLOAD_KEYS:
        raise ValueError("Request must contain exactly the known Ollama-shaped keys")
    options = payload["options"]
    if not isinstance(options, dict) or set(options) != OPTION_KEYS:
        raise ValueError("Unknown or incomplete generation options")
    if payload["model"] != routing["model"] or payload["stream"] is not False or payload["think"] is not False:
        raise ValueError("Request model/stream/think differ from the pinned non-streaming, no-thinking contract")
    if not isinstance(payload["format"], dict) or not isinstance(payload["messages"], list) or not payload["messages"]:
        raise ValueError("Request requires a JSON schema and messages")
    if routing["structured_output"]["mode"] == "json_schema":
        response_format = {"type": "json_schema", "json_schema": {
            "name": schema_name(payload["format"]), "strict": routing["structured_output"]["strict"],
            "schema": payload["format"]}}
    else:
        response_format = {"type": "json_object"}
    return {"model": payload["model"], "messages": payload["messages"], "stream": False,
            "temperature": options["temperature"], "seed": options["seed"],
            # Reasoning tokens share the provider's output budget; the visible answer keeps the num_predict bound downstream.
            "max_tokens": options["num_predict"] + routing.get("reasoning_token_allowance", 0),
            "reasoning": routing["reasoning"], "response_format": response_format, "provider": routing["routing"]}


def count(value):
    return value if type(value) is int and value >= 0 else None


def text(value, limit=200):
    return value[:limit] if isinstance(value, str) else None


class OpenRouterTransport:
    """Callable with the http_chat(config, payload) signature. One HTTP attempt, no retries."""

    def __init__(self, config, routing, log_path=None, key=None, env_path=ROOT / ".env"):
        self.routing = validate_routing(routing, config)
        self.log_path = Path(log_path) if log_path else None
        self.key, self.env_path = key, env_path
        self.lock = threading.Lock()
        self.attempts = 0

    def redact(self, message):
        return message.replace(self.key, "[key]") if self.key and isinstance(message, str) else message

    def api_error(self, error, entry, http_status=None):
        """Classify an OpenRouter error envelope; the HTTP status wins when present."""
        code = message = None
        if isinstance(error, dict):
            code, message = error.get("code"), text(error.get("message"), 300)
            metadata = error.get("metadata") if isinstance(error.get("metadata"), dict) else {}
            entry.update(error_code=code if type(code) in (int, str) else None, error_type=text(metadata.get("error_type")),
                         limit_source=text(metadata.get("limit_source")), error_message=self.redact(message))
        status = http_status if http_status is not None else code if type(code) is int else None
        label = HTTP_STATUS.get(status, "service_error")
        return ModelError(label, self.redact(f"OpenRouter error {status if status is not None else 'in response body'}"
                                             + (f": {message}" if message else "")))

    def interpret(self, raw, config, entry):
        if len(raw) > config["max_response_bytes"]:
            raise ModelError("response_limit", "Service response exceeds the byte limit")
        try:
            body = strict_json(raw.decode("utf-8"))
        except (ValueError, UnicodeError):
            raise ModelError("invalid_service_response", "OpenRouter did not return a JSON object") from None
        if not isinstance(body, dict):
            raise ModelError("invalid_service_response", "OpenRouter did not return a JSON object")
        usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
        details = {key: usage.get(key) if isinstance(usage.get(key), dict) else {} for key in ("prompt_tokens_details", "completion_tokens_details")}
        cost = usage.get("cost")
        entry.update(generation_id=text(body.get("id")), returned_model=text(body.get("model")), provider=text(body.get("provider")),
                     prompt_tokens=count(usage.get("prompt_tokens")), completion_tokens=count(usage.get("completion_tokens")),
                     reasoning_tokens=count(details["completion_tokens_details"].get("reasoning_tokens")),
                     cached_tokens=count(details["prompt_tokens_details"].get("cached_tokens")),
                     cost_usd=cost if type(cost) in (int, float) and math.isfinite(cost) and cost >= 0 else None)
        if body.get("error") is not None:
            raise self.api_error(body["error"], entry)
        choices = body.get("choices")
        if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
            raise ModelError("invalid_service_response", "Expected exactly one completion choice")
        choice = choices[0]
        finish = choice.get("finish_reason")
        entry.update(finish_reason=text(finish), native_finish_reason=text(choice.get("native_finish_reason")))
        if choice.get("error") is not None:
            raise self.api_error(choice["error"], entry)
        if finish in ("error", "content_filter"):
            raise ModelError("service_error", f"Generation ended with finish_reason {finish}")
        if entry["returned_model"] is None:
            raise ModelError("invalid_service_response", "Response does not identify the model")
        if entry["provider"] != self.routing["expected_provider_name"]:
            raise ModelError("provider_mismatch", "Response came from a provider other than the pinned endpoint")
        message = choice.get("message")
        if not isinstance(message, dict) or message.get("role") != "assistant" or message.get("tool_calls"):
            raise ModelError("invalid_service_response", "Missing plain assistant message")
        reasoning_on = self.routing["reasoning"]["effort"] != "none"
        if not reasoning_on and (entry["reasoning_tokens"] or message.get("reasoning") or message.get("reasoning_details")):
            raise ModelError("reasoning_not_disabled", "The endpoint produced reasoning although it was disabled")
        # With reasoning on, the pipeline is told the visible answer length only; unknown reasoning leaves it unmeasured.
        visible = entry["completion_tokens"]
        if reasoning_on:
            visible = (entry["completion_tokens"] - entry["reasoning_tokens"]
                       if entry["completion_tokens"] is not None and entry["reasoning_tokens"] is not None
                       and entry["reasoning_tokens"] <= entry["completion_tokens"] else None)
        entry["visible_completion_tokens"] = visible
        content = message.get("content")
        if finish == "length" and content is None:
            content = ""
        if finish not in ("stop", "length") or not isinstance(content, str):
            raise ModelError("invalid_service_response", "Unexpected finish reason or missing assistant content")
        accepted = entry["returned_model"] in self.routing["accepted_returned_models"]
        normalized = {"model": config["model"] if accepted else entry["returned_model"], "done": True,
                      "done_reason": finish, "message": {"role": "assistant", "content": content}}
        for value, target in ((entry["prompt_tokens"], "prompt_eval_count"), (visible, "eval_count")):
            if value is not None:
                normalized[target] = value
        return normalized

    def send(self, config, payload, entry):
        entry["request_sha256"] = hashlib.sha256(json.dumps(payload, allow_nan=False).encode("utf-8")).hexdigest()
        body = json.dumps(translate_request(payload, self.routing), allow_nan=False).encode("utf-8")
        entry["wire_request_sha256"] = hashlib.sha256(body).hexdigest()
        if len(body) > config["max_request_bytes"]:
            raise ModelError("input_limit", "Request exceeds the configured byte limit")
        if self.key is None:
            self.key = load_key(self.routing["api_key_env"], self.env_path)
        request = Request(CHAT_URL, data=body, method="POST", headers={
            "Content-Type": "application/json", "Accept": "application/json", "Authorization": "Bearer " + self.key})
        entry["http_attempted"] = True
        try:
            with open_url(request, config["timeout_s"]) as response:
                entry["http_status"] = getattr(response, "status", 200)
                raw = response.read(config["max_response_bytes"] + 1)
        except HTTPError as error:
            entry["http_status"] = error.code
            try:
                envelope = strict_json(error.read(65536).decode("utf-8")).get("error")
            except Exception:
                envelope = None
            raise self.api_error(envelope, entry, error.code) from None
        except (TimeoutError, socket.timeout):
            raise ModelError("timeout", "OpenRouter request timed out") from None
        except URLError as error:
            timeout = isinstance(error.reason, (TimeoutError, socket.timeout))
            raise ModelError("timeout" if timeout else "service_unavailable", "OpenRouter connection failed") from None
        except (OSError, HTTPException):
            raise ModelError("service_unavailable", "OpenRouter connection failed") from None
        return self.interpret(raw, config, entry)

    def __call__(self, config, payload):
        with self.lock:
            self.attempts += 1
            sequence = self.attempts
        entry = {"seq": sequence, "started_at_utc": datetime.now(timezone.utc).isoformat(), "endpoint": self.routing["routing"]["order"][0],
                 "reasoning_effort": self.routing["reasoning"]["effort"], "http_attempted": False, "http_status": None, "status": "running"}
        started = time.perf_counter()
        try:
            result = self.send(config, payload, entry)
            entry["status"] = "ok"
            return result
        except ModelError as error:
            entry["status"] = error.status
            raise
        except (ValueError, TypeError):
            entry["status"] = "invalid_request"
            raise
        finally:
            entry["elapsed_s"] = time.perf_counter() - started
            self.log(entry)

    def log(self, entry):
        """Hashes, counts and provider error text only: no key, prompt or model output."""
        if not self.log_path:
            return
        with self.lock:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as target:
                target.write(json.dumps(entry, allow_nan=False) + "\n")


def read_log(path):
    path = Path(path)
    return [strict_json(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] if path.is_file() else []


def summarize_log(path):
    entries = read_log(path)
    sent = [e for e in entries if e.get("http_attempted")]

    def total(field):
        values = [e.get(field) for e in sent]
        return {"known_subtotal": sum(v for v in values if v is not None), "unmeasured_calls": sum(v is None for v in values)}
    statuses = {}
    for entry in entries:
        statuses[entry["status"]] = statuses.get(entry["status"], 0) + 1
    return {"entries": len(entries), "http_attempts": len(sent), "statuses": statuses,
            "providers": sorted({e["provider"] for e in sent if e.get("provider")}),
            "returned_models": sorted({e["returned_model"] for e in sent if e.get("returned_model")}),
            **{field: total(field) for field in ("prompt_tokens", "completion_tokens", "reasoning_tokens", "cached_tokens", "cost_usd")},
            "reasoning_efforts": sorted({e["reasoning_effort"] for e in entries if e.get("reasoning_effort")})}
