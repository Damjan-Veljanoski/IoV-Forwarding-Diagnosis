"""Matched development batches through OpenRouter, driving the unchanged iov_diagnosis.batch runner.

The runner's transport, protocol and dispatch bindings are substituted for the
duration of one call, so no file under iov_diagnosis changes and existing
protocol signatures stay valid. Scoring is separate (iov_openrouter.merge).
"""

import argparse
from pathlib import Path
import sys
import zipfile

from iov_diagnosis import batch as base
from iov_diagnosis.data import ROOT
from iov_diagnosis.diagnose import digest
from iov_diagnosis.ollama import ModelError, strict_json

from .check import require_ready
from .transport import OpenRouterTransport, load_key, validate_routing

DEVELOPMENT = ("medium_train", "medium_validation")
STOP = ("auth_error", "insufficient_credits", "rate_limited")
HASHED = ("transport.py", "batch.py", "check.py")
LOG = "openrouter_calls.jsonl"


class BatchStopped(Exception):
    """The key, credits or rate limit failed; later cases stay unexecuted instead of failing."""


def run_api_batch(archive, split, case_ids, methods, repeats, output_dir, *, environment_path, allow_data_egress=False,
                  model_path=ROOT / "configs/openrouter_diagnosis.json", routing_path=ROOT / "configs/openrouter_routing.json",
                  resume=False, max_new=None, command=None, **paths):
    if split not in DEVELOPMENT:
        raise ValueError("OpenRouter batches are limited to medium_train and medium_validation")
    methods = list(methods)
    live = any(method not in base.CPU for method in methods)
    config = strict_json(Path(model_path).read_text(encoding="utf-8-sig"))
    routing = validate_routing(strict_json(Path(routing_path).read_text(encoding="utf-8-sig")), config)
    require_ready(strict_json(Path(environment_path).read_text(encoding="utf-8-sig")), model_path, routing_path, config, routing)
    if live and not allow_data_egress:
        raise ValueError("This sends every listed case's observations to OpenRouter and the pinned provider; "
                         "pass --allow-data-egress once that is permitted for the course data")
    transport = OpenRouterTransport(config, routing, Path(output_dir) / LOG, load_key(routing["api_key_env"]) if live else None)
    stopped = []

    def chat(call_config, payload):
        try:
            return transport(call_config, payload)
        except ModelError as error:
            if error.status in STOP:
                stopped.append(error.status)
            raise

    original_protocol, original_execute = base.protocol_for, base.execute_one

    def protocol(archive, split, cases, methods, repeats, model_path, workflow_path, policy_path, threshold_path, rf_dir, mock_path, environment_path):
        if mock_path:
            raise ValueError("OpenRouter batches have no mock mode")
        # The unchanged function hashes the registry, archive, workflow, policy, sources, prompts and CPU baselines.
        value = original_protocol(archive, split, cases, [m for m in methods if m in base.CPU], repeats, model_path,
                                  workflow_path, policy_path, threshold_path, rf_dir, None, None)
        value.update(methods=methods, origin="live" if live else "cpu")
        value["inputs_sha256"].update(model=digest(model_path), routing=digest(routing_path), environment=digest(environment_path))
        value["provider"] = {"name": "openrouter", "endpoint": routing["routing"]["order"][0],
                             "source_sha256": {name: digest(Path(__file__).with_name(name)) for name in HASHED}}
        return value

    def execute(folder, entry, manifest, case, executor):
        if stopped:
            raise BatchStopped(stopped[0])
        return original_execute(folder, entry, manifest, case, executor)

    saved = base.http_chat, base.protocol_for, base.execute_one
    base.http_chat, base.protocol_for, base.execute_one = chat, protocol, execute
    try:
        return base.run_batch(archive, split, case_ids, methods, repeats, output_dir, resume=resume, max_new=max_new,
                              model_path=model_path, environment_path=environment_path, command=command, **paths)
    finally:
        base.http_chat, base.protocol_for, base.execute_one = saved


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ROOT / "Monitoring-Dataset 2.zip")
    parser.add_argument("--split", choices=DEVELOPMENT, default="medium_train")
    parser.add_argument("--cases", type=Path, required=True, help="JSON array of selected case IDs")
    parser.add_argument("--methods", nargs="+", choices=base.METHODS, default=list(base.METHODS))
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--max-new", type=int)
    parser.add_argument("--model-config", type=Path, default=ROOT / "configs/openrouter_diagnosis.json")
    parser.add_argument("--routing-config", type=Path, default=ROOT / "configs/openrouter_routing.json")
    parser.add_argument("--workflow-config", type=Path, default=ROOT / "configs/orchestration.json")
    parser.add_argument("--policy-config", type=Path, default=ROOT / "configs/decision_policy.json")
    parser.add_argument("--threshold-config", type=Path, default=ROOT / "artifacts/baseline/validation/threshold_config.json")
    parser.add_argument("--rf-dir", type=Path, default=ROOT / "artifacts/random_forest/regularization")
    parser.add_argument("--environment", type=Path, required=True, help="Passed iov_openrouter.check record.")
    parser.add_argument("--allow-data-egress", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = run_api_batch(args.archive, args.split, base.read(args.cases), args.methods, args.repeats, args.output_dir,
                               environment_path=args.environment, allow_data_egress=args.allow_data_egress,
                               model_path=args.model_config, routing_path=args.routing_config, resume=args.resume,
                               max_new=args.max_new, workflow_path=args.workflow_config, policy_path=args.policy_config,
                               threshold_path=args.threshold_config, rf_dir=args.rf_dir,
                               command=[sys.executable, "-m", "iov_openrouter.batch", *argv])
        print(f"{result['status']}: {result['terminal_predictions']}/{result['expected_predictions']} terminal predictions; {result['failed_predictions']} failures")
        return 0 if result["status"] == "complete" else 2
    except BatchStopped as stop:
        print(f"Batch stopped before the next case: {stop}. Fix the cause, then rerun with --resume.", file=sys.stderr)
        return 3
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, ModelError) as error:
        print(f"OpenRouter batch failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
