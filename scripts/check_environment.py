"""Record development readiness and, optionally, a real local-model smoke test."""

import argparse
from datetime import datetime, timezone
import importlib
from importlib.metadata import version
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
PACKAGES = {
    "pydantic": "pydantic",
    "langgraph": "langgraph.graph",
    "pandas": "pandas",
    "scikit-learn": "sklearn",
    "scipy": "scipy",
    "statsmodels": "statsmodels.api",
    "matplotlib": "matplotlib",
}


def command_output(command):
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=15, check=True
        )
        return {"status": "ok", "output": result.stdout.strip()}
    except (OSError, subprocess.SubprocessError) as error:
        return {"status": "unavailable", "error": str(error)}


def request_json(base_url, route, timeout, payload=None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(
        base_url.rstrip("/") + route,
        data=data,
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=timeout) as response:
        return json.load(response)


def check_model(config, inference, report):
    """Mutate the report so a failed smoke test retains model identity evidence."""
    base_url = config["base_url"]
    report["server"] = request_json(base_url, "/api/version", 5)
    models = request_json(base_url, "/api/tags", 5)["models"]
    report["selected_model"] = next(
        (model for model in models if model["name"] == config["model"]), None
    )
    if report["selected_model"] is None:
        raise ValueError(f"Model {config['model']} is absent. Pull it on the GPU PC.")
    details = request_json(base_url, "/api/show", 10, {"model": config["model"]})
    report["capabilities"] = details.get("capabilities", [])
    report["details"] = details.get("details", {})
    if not inference:
        report["status"] = "model_available"
        return

    payload = {
        "model": config["model"],
        "messages": [{"role": "user", "content": 'Return JSON exactly {"status":"ok"}.'}],
        "format": {
            "type": "object",
            "properties": {"status": {"type": "string", "enum": ["ok"]}},
            "required": ["status"],
            "additionalProperties": False,
        },
        "stream": False,
        "think": config["think"],
        "options": config["options"],
    }
    started = time.perf_counter()
    response = request_json(base_url, "/api/chat", config["timeout_s"], payload)
    report["elapsed_s"] = round(time.perf_counter() - started, 3)
    # Save concise output and usage only. Hidden model reasoning is excluded.
    report["smoke"] = {
        "content": response["message"]["content"],
        "done": response.get("done"),
        "done_reason": response.get("done_reason"),
        "prompt_tokens": response.get("prompt_eval_count"),
        "generated_tokens": response.get("eval_count"),
    }
    if not response.get("done") or json.loads(report["smoke"]["content"]) != {"status": "ok"}:
        raise ValueError("Model smoke response was incomplete or failed the expected JSON check.")
    report["running_models"] = request_json(base_url, "/api/ps", 5)
    report["status"] = "inference_verified"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "configs/local.json")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--inference", action="store_true", help="Require real model inference.")
    args = parser.parse_args()
    report = {
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        "python": platform.python_version(),
        "executable": sys.executable,
        "os": platform.platform(),
        "cpu_architecture": platform.machine(),
        "git_revision": command_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"]),
        "gpu": command_output([
            "nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"
        ]),
        "ollama_cli_available": shutil.which("ollama") is not None,
        "packages": {},
        "ollama": {"status": "unavailable"},
    }
    for package, module in PACKAGES.items():
        try:
            importlib.import_module(module)
            report["packages"][package] = {"version": version(package), "status": "ok"}
        except Exception as error:
            report["packages"][package] = {"status": "unavailable", "error": str(error)}

    report["development_ready"] = sys.version_info >= (3, 11) and all(
        package["status"] == "ok" for package in report["packages"].values()
    )
    try:
        config = json.loads(args.config.read_text(encoding="utf-8-sig"))
        report["config"] = config
        check_model(config, args.inference, report["ollama"])
    except Exception as error:
        report["ollama"].update(status="unavailable", error=str(error))

    ready = report["development_ready"] and (
        not args.inference or report["ollama"]["status"] == "inference_verified"
    )
    report["status"] = "ready" if ready else "blocked"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"{report['status']}: environment evidence saved to {args.output}")
    print(f"Dependencies ready: {report['development_ready']}. Ollama: {report['ollama']['status']}.")
    return 0 if ready else 1


if __name__ == "__main__":
    sys.exit(main())
