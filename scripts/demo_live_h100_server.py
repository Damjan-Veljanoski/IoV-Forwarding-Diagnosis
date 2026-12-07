"""Optional 1-GPU Slurm Live H100 Inference Server for the T19 Interactive Demo.

Runs strictly inside a Slurm GPU allocation (see scripts/slurm_demo_live_h100.sh).
Loads Qwen/Qwen3.5-9B (bf16) once into GPU VRAM (~18 GiB) and attaches all five frozen
Seed-41 LoRA adapters (link, congestion, mobility, witness, single_agent) in memory via
PEFT multi-adapter switching, verifying every adapter's SHA-256 digest against
frozen_candidate_manifest.json before serving.

Endpoints:
  GET  /health -> server status, GPU name, model ID, verified adapter hashes
  POST /infer  -> runs exact token-0 6-way probabilities + optional greedy citation
                  generation (max_new_tokens=300) for all requested tasks.
"""

from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from iov_diagnosis.evidence import ROLES  # noqa: E402
from scripts.t41_eval_split import hash_directory, sha256_file  # noqa: E402
from scripts.t41_views import CLASS_CODES  # noqa: E402

TASKS = (*ROLES, "single_agent")


class LiveH100ModelPool:
    """Single base Qwen3.5-9B model + 5 frozen LoRA adapters resident on GPU 0."""

    def __init__(self, run_dir: Path, frozen_manifest_path: Path):
        import torch
        from peft import PeftModel
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self.run_dir = Path(run_dir)
        self.frozen_path = Path(frozen_manifest_path)
        self.frozen_sha = sha256_file(self.frozen_path)
        self.frozen = json.loads(self.frozen_path.read_text(encoding="utf-8"))
        self.model_id = self.frozen["model_id"]
        self.seed = int(self.frozen["seed"])
        self._lock = threading.Lock()

        # Cryptographically verify all 5 LoRA adapters before loading
        for task in TASKS:
            rec = self.frozen["adapters"][task]
            adir = self.run_dir / rec["relative_dir"]
            _, actual_sha = hash_directory(adir)
            if actual_sha != rec["adapter_sha256"]:
                raise AssertionError(f"Adapter SHA mismatch for {task}: {actual_sha} != {rec['adapter_sha256']}")

        print(f"[LiveH100] All 5 adapters verified (seed={self.seed}, manifest={self.frozen_sha[:12]}). Loading {self.model_id} ...", flush=True)
        self.tokenizer = AutoTokenizer.from_pretrained(self.model_id)
        if self.tokenizer.pad_token_id is None:
            self.tokenizer.pad_token = self.tokenizer.eos_token

        # Exact 6 single-token class IDs matching scripts/t41_eval_split.py
        c_ids = []
        for code in CLASS_CODES:
            ids = self.tokenizer.encode(code, add_special_tokens=False)
            if len(ids) != 1:
                raise ValueError(f"Expected single token for class code {code!r}, got {ids}")
            c_ids.append(ids[0])
        self.class_ids_t = torch.tensor(c_ids, dtype=torch.long, device="cuda")

        base = AutoModelForCausalLM.from_pretrained(
            self.model_id,
            torch_dtype=torch.bfloat16,
            device_map={"": 0},
        )
        first_task = TASKS[0]
        first_dir = self.run_dir / self.frozen["adapters"][first_task]["relative_dir"]
        self.model = PeftModel.from_pretrained(base, str(first_dir), adapter_name=first_task, is_trainable=False)
        for task in TASKS[1:]:
            adir = self.run_dir / self.frozen["adapters"][task]["relative_dir"]
            self.model.load_adapter(str(adir), adapter_name=task, is_trainable=False)
        self.model.eval()
        self.gpu_name = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu"
        print(f"[LiveH100] Ready on {self.gpu_name} with 5 adapters resident in VRAM.", flush=True)

    def health(self) -> dict:
        return {
            "status": "ok",
            "model_id": self.model_id,
            "seed": self.seed,
            "gpu": self.gpu_name,
            "adapters_verified": True,
            "tasks": list(TASKS),
            "frozen_candidate_manifest_sha256": self.frozen_sha,
        }

    def infer_one(self, messages: list[dict], task: str, generate: bool = True, max_new_tokens: int = 300) -> dict:
        import torch
        import torch.nn.functional as F

        if task not in TASKS:
            raise ValueError(f"Unknown task {task!r}")
        prompt_text = self.tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True, enable_thinking=False
        )
        p_ids = self.tokenizer.encode(prompt_text, add_special_tokens=False)
        inp = torch.tensor([p_ids], dtype=torch.long, device="cuda")
        am = torch.ones_like(inp)

        with torch.no_grad():
            self.model.set_adapter(task)
            out = self.model(input_ids=inp, attention_mask=am, use_cache=False, logits_to_keep=1)
            cls_logits = out.logits[:, -1, :].index_select(-1, self.class_ids_t).float()
            probs = F.softmax(cls_logits, dim=-1)[0].cpu().numpy()
            probs = probs / max(float(probs.sum()), 1e-12)
            probs_dict = {CLASS_CODES[i]: round(float(probs[i]), 6) for i in range(6)}

            raw_text = None
            completion_tokens = 0
            truncated = False
            if generate:
                gen = self.model.generate(
                    input_ids=inp,
                    attention_mask=am,
                    max_new_tokens=max_new_tokens,
                    do_sample=False,
                    pad_token_id=self.tokenizer.eos_token_id,
                )
                gen_toks = gen[0, inp.shape[1]:]
                completion_tokens = int(gen_toks.shape[0])
                truncated = completion_tokens >= max_new_tokens and int(gen_toks[-1].item()) != self.tokenizer.eos_token_id
                raw_text = self.tokenizer.decode(gen_toks, skip_special_tokens=True).strip()

        return {
            "probs": probs_dict,
            "prompt_tokens": len(p_ids),
            "raw_text": raw_text,
            "completion_tokens": completion_tokens,
            "truncated": bool(truncated),
        }

    def infer_batch(self, case_id: str, task_messages: dict[str, list[dict]], generate: bool = True, max_new_tokens: int = 300) -> dict:
        t0 = time.perf_counter()
        results = {}
        with self._lock:
            for task, msgs in task_messages.items():
                results[task] = self.infer_one(msgs, task, generate=generate, max_new_tokens=max_new_tokens)
        return {
            "case_id": case_id,
            "elapsed_s": round(time.perf_counter() - t0, 3),
            "gpu": self.gpu_name,
            "seed": self.seed,
            "frozen_candidate_manifest_sha256": self.frozen_sha,
            "tasks": results,
        }


def make_handler(pool: LiveH100ModelPool):
    class Handler(BaseHTTPRequestHandler):
        server_version = "IoVLiveH100/1"

        def _send(self, status: int, body: dict):
            data = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):  # noqa: N802
            if self.path == "/health":
                return self._send(200, pool.health())
            return self._send(404, {"error": "not found"})

        def do_POST(self):  # noqa: N802
            if self.path != "/infer":
                return self._send(404, {"error": "not found"})
            try:
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(min(length, 2 << 20)) or b"{}")
                res = pool.infer_batch(
                    case_id=str(body.get("case_id", "")),
                    task_messages=body["tasks"],
                    generate=bool(body.get("generate", True)),
                    max_new_tokens=min(int(body.get("max_new_tokens", 300)), 400),
                )
                return self._send(200, res)
            except Exception as err:
                return self._send(400, {"error": str(err)})

    return Handler


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-dir", type=Path, required=True)
    ap.add_argument("--frozen-manifest", type=Path, required=True)
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8001)
    args = ap.parse_args()

    pool = LiveH100ModelPool(args.run_dir, args.frozen_manifest)
    httpd = ThreadingHTTPServer((args.host, args.port), make_handler(pool))
    print(f"[LiveH100] Serving on http://{args.host}:{args.port}", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
