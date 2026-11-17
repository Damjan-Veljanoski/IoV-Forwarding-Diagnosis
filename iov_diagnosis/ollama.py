"""Bounded non-streaming Ollama transport; no dataset or scorer access."""

import json
import math
import socket
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


class ModelError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def strict_json(text):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result

    def constant(value):
        raise ValueError("Non-finite JSON value")
    return json.loads(text, object_pairs_hook=pairs, parse_constant=constant)


def validate_config(config):
    expected = {"version", "base_url", "model", "think", "options", "timeout_s",
                "max_request_bytes", "max_response_bytes", "max_calls"}
    if not isinstance(config, dict) or set(config) != expected or type(config["version"]) is not int or config["version"] != 1:
        raise ValueError("Unknown or incomplete diagnosis configuration")
    if not isinstance(config["base_url"], str):
        raise ValueError("base_url must be a string")
    url = urlsplit(config["base_url"])
    _ = url.port  # Validate malformed/out-of-range ports before attempting a call.
    if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password or url.query or url.fragment or url.path not in ("", "/"):
        raise ValueError("base_url must be an HTTP(S) origin without credentials or a path")
    if not isinstance(config["model"], str) or not config["model"].strip() or config["think"] is not False:
        raise ValueError("Model name required and thinking must be disabled")
    if type(config["timeout_s"]) not in (int, float) or not math.isfinite(config["timeout_s"]) or not 0 < config["timeout_s"] <= 600:
        raise ValueError("timeout_s must be positive and at most 600")
    for key in ("max_request_bytes", "max_response_bytes"):
        if type(config[key]) is not int or not 1 <= config[key] <= 1048576:
            raise ValueError("Payload byte limits must be positive and at most 1 MiB")
    if type(config["max_calls"]) is not int or config["max_calls"] != 1:
        raise ValueError("T05 permits exactly one model call without retries")
    options = config["options"]
    if not isinstance(options, dict) or set(options) != {"temperature", "seed", "num_ctx", "num_predict"}:
        raise ValueError("Unknown or incomplete generation options")
    if type(options["temperature"]) not in (int, float) or not math.isfinite(options["temperature"]) or not 0 <= options["temperature"] <= 2:
        raise ValueError("Invalid temperature")
    for key in ("seed", "num_ctx", "num_predict"):
        if type(options[key]) is not int or options[key] < (0 if key == "seed" else 1):
            raise ValueError("Invalid integer generation option")
    if options["num_predict"] > options["num_ctx"]:
        raise ValueError("Output limit exceeds context limit")
    return config


def http_chat(config, payload):
    body = json.dumps(payload, allow_nan=False).encode("utf-8")
    if len(body) > config["max_request_bytes"]:
        raise ModelError("input_limit", "Request exceeds the configured byte limit")
    request = Request(config["base_url"].rstrip("/") + "/api/chat", data=body,
                      headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=config["timeout_s"]) as response:
            raw = response.read(config["max_response_bytes"] + 1)
        if len(raw) > config["max_response_bytes"]:
            raise ModelError("response_limit", "Service response exceeds the byte limit")
        result = strict_json(raw.decode("utf-8"))
        if not isinstance(result, dict):
            raise ValueError("Response is not an object")
        return result
    except HTTPError as error:
        raise ModelError("model_unavailable" if error.code == 404 else "service_error",
                         f"Ollama HTTP status {error.code}") from None
    except (TimeoutError, socket.timeout):
        raise ModelError("timeout", "Ollama request timed out") from None
    except URLError as error:
        timeout = isinstance(error.reason, (TimeoutError, socket.timeout))
        raise ModelError("timeout" if timeout else "service_unavailable", "Ollama connection failed") from None
    except (ValueError, UnicodeError):
        raise ModelError("invalid_service_response", "Ollama did not return a JSON object") from None
    except (OSError, HTTPException):
        raise ModelError("service_unavailable", "Ollama connection failed") from None


def response_content(response, config):
    """Retain only the answer and measured usage; never retain thinking/logprobs."""
    if not isinstance(response, dict):
        raise ModelError("invalid_service_response", "Ollama response must be an object")
    message = response.get("message")
    if not isinstance(message, dict) or message.get("role") != "assistant" or not isinstance(message.get("content"), str):
        raise ModelError("invalid_service_response", "Missing assistant content")
    usage = {}
    for source, target in (("prompt_eval_count", "prompt_tokens"), ("eval_count", "completion_tokens")):
        value = response.get(source)
        if value is not None and (type(value) is not int or value < 0):
            raise ModelError("invalid_service_response", "Invalid token accounting")
        usage[target] = value
    metadata = {"returned_model": response.get("model") if isinstance(response.get("model"), str) else None,
                "done": response.get("done") is True,
                "done_reason": response.get("done_reason") if isinstance(response.get("done_reason"), str) else None,
                **usage}
    return message["content"], metadata
