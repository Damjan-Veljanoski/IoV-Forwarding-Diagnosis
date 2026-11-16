"""Review saved T02 evidence without contacting the GPU or running inference."""

from copy import deepcopy
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import subprocess
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8-sig"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checks(development, inference, config, lock):
    ollama = inference["ollama"]
    selected = ollama["selected_model"]
    running = [m for m in ollama["running_models"]["models"] if m["name"] == config["model"]]
    smoke = ollama["smoke"]
    try:
        content_ok = json.loads(smoke["content"]) == {"status": "ok"}
    except (ValueError, TypeError):
        content_ok = False
    return {
        "both_environments_ready": all(r["status"] == "ready" and r["development_ready"] is True for r in (development, inference)),
        "python_supported_and_same": development["python"] == inference["python"] and tuple(map(int, inference["python"].split("."))) >= (3, 11),
        "recorded_imports_match_lock": all(
            len(r["packages"]) == 7 and all(p["status"] == "ok" and p["version"] == lock.get(name)
                                            for name, p in r["packages"].items()) for r in (development, inference)),
        "same_machine_and_revision": all(development[k] == inference[k] for k in ("executable", "os", "cpu_architecture", "gpu", "git_revision")),
        "gpu_identity_recorded": inference["gpu"]["status"] == "ok" and "RTX 3090, 24576 MiB" in inference["gpu"]["output"],
        "chronology": datetime.fromisoformat(development["recorded_at_utc"]) <= datetime.fromisoformat(inference["recorded_at_utc"]),
        "setup_configs_exact": development["config"] == inference["config"] == config,
        "api_inference_verified": ollama["status"] == "inference_verified" and bool(ollama["server"]["version"]),
        "selected_model_identity": selected["name"] == config["model"] and bool(re.fullmatch(r"[0-9a-f]{64}", selected["digest"]))
            and selected["size"] > 0 and selected["details"]["quantization_level"] == "Q4_K_M"
            and selected["details"]["format"] == "gguf" and selected["details"]["parameter_size"] == "9.0B",
        "complete_expected_response": content_ok and smoke["done"] is True and smoke["done_reason"] == "stop",
        "usage_and_time_within_setup_limits": isinstance(smoke["prompt_tokens"], int) and 0 < smoke["prompt_tokens"] <= config["options"]["num_ctx"]
            and isinstance(smoke["generated_tokens"], int) and 0 < smoke["generated_tokens"] <= config["options"]["num_predict"]
            and 0 < ollama["elapsed_s"] <= config["timeout_s"],
        "running_model_matches": len(running) == 1 and running[0]["digest"] == selected["digest"]
            and running[0]["context_length"] == config["options"]["num_ctx"] and 0 < running[0]["size_vram"] <= 24576 * 1024**2,
        "completion_capability": "completion" in ollama["capabilities"],
    }


def main():
    sources = ["artifacts/setup/gpu-pc-development.json", "artifacts/setup/gpu-pc-inference.json",
               "artifacts/setup/laptop-development.json", "configs/local.json", "requirements.txt", "scripts/check_environment.py"]
    development, inference, config = (read(p) for p in (sources[0], sources[1], sources[3]))
    lock = dict(line.split("==", 1) for line in (ROOT / "requirements.txt").read_text().splitlines() if "==" in line)
    result = checks(development, inference, config, lock)
    laptop = read(sources[2])
    result["laptop_already_ready"] = laptop["status"] == "ready" and laptop["development_ready"] is True
    revision = inference["git_revision"]["output"]
    result["recorded_revision_is_ancestor"] = subprocess.run(
        ["git", "merge-base", "--is-ancestor", revision, "HEAD"], cwd=ROOT, check=False).returncode == 0
    for name in ("scripts/check_environment.py", "configs/local.json", "requirements.txt"):
        result["unchanged_since_recorded_revision:" + name] = subprocess.check_output(
            ["git", "show", revision + ":" + name], cwd=ROOT) == (ROOT / name).read_bytes()
    negative = {}
    for name, mutate in (
        ("incomplete_response", lambda r: r["ollama"]["smoke"].update(done=False)),
        ("wrong_response", lambda r: r["ollama"]["smoke"].update(content='{"status":"failed"}')),
        ("wrong_running_digest", lambda r: r["ollama"]["running_models"]["models"][0].update(digest="0" * 64)),
        ("dependency_mismatch", lambda r: r["packages"]["pydantic"].update(version="0.0.0")),
    ):
        altered = deepcopy(inference)
        mutate(altered)
        failed = [key for key, passed in checks(development, altered, config, lock).items() if not passed]
        negative[name] = {"rejected": bool(failed), "failed_checks": failed}
    approved = all(result.values()) and all(item["rejected"] for item in negative.values())
    report = {
        "task": "T02", "status": "approved" if approved else "rejected",
        "reviewed_on_dubai": "2026-11-16", "reviewer": "Codex assisting Damjan, at the user's explicit request",
        "gpu_operator": "Osama, assisted by Claude (supplied PROJECT_LOG records)",
        "scope": "Saved-evidence acceptance review; no new GPU access or inference",
        "review_command": r".\.venv\Scripts\python.exe scripts/review_gpu_setup.py",
        "recorded_revision": revision,
        "inference_recorded_dubai": datetime.fromisoformat(inference["recorded_at_utc"]).astimezone(ZoneInfo("Asia/Dubai")).isoformat(),
        "input_sha256": {p: digest(ROOT / p) for p in sources}, "review_script_sha256": digest(Path(__file__)),
        "checks": result, "synthetic_failure_checks": negative,
        "findings": [
            "ollama_cli_available=false reports PATH discovery; responding HTTP APIs and completed inference satisfy the checker. Subsequent inference uses HTTP.",
            "The seven recorded import versions match the lock. Full pip-check/freeze agreement and 62 GPU-PC tests are operator-reported in PROJECT_LOG, not independently rerun by this review.",
            "Setup's 51.179s includes cold loading; it does not establish diagnostic throughput, correctness, or remote cancellation.",
            "This approves configs/local.json setup limits (output 512), not the later diagnosis/workflow settings (output 1024) or 114-test GPU-PC acceptance.",
            "T05/T07/T09/T10 real diagnosis acceptance, T12 timing and T13 freeze remain outstanding.",
        ],
    }
    output = ROOT / "artifacts/setup/T02_review.json"
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"T02 {report['status']}: {sum(result.values())}/{len(result)} checks; {sum(x['rejected'] for x in negative.values())}/4 synthetic failures rejected")
    return 0 if approved else 1


if __name__ == "__main__":
    raise SystemExit(main())
