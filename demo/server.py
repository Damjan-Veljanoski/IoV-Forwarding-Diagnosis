"""Local-only HTTP server for the demo (standard library, no extra dependencies).

Supports:
  - Single DemoEngine (backwards compatible) or multi-split engine registry
  - Fleet ledger replay (/api/fleet) and operating-point curves (/api/curve)
  - Multi-split discovery and instant switching (/api/splits, /api/switch_split)
  - Optional 1-GPU Slurm Live H100 proxy with automatic offline fallback and
    exact live-vs-frozen probability reproduction check (/api/live_status, /api/live_infer)
"""

from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
from urllib.error import URLError
from urllib.parse import parse_qs, urlparse
from urllib.request import Request, urlopen

import numpy as np

from iov_diagnosis.evidence import EVIDENCE_TOOLS, ROLES
from scripts.t41_e2_masking import mask_case
from scripts.t41_eval_split import apply_far_threshold_int, p6_to_p3, stack_prob_logprob
from scripts.t41_views import (
    CLASS_CODES,
    build_single_agent_messages,
    build_specialist_messages,
    verify_multi_view_citations,
    verify_provenance_citations,
)

STATIC = Path(__file__).resolve().parent / "static"


class DemoAppState:
    """Holds one or more loaded DemoEngines (multi-split) plus optional live H100 URL."""

    def __init__(self, engines, active_split=None, live_url=None):
        if not isinstance(engines, dict):
            engines = {engines.split: engines}
        self.engines = engines
        self.active_split = active_split or next(iter(engines))
        if self.active_split not in self.engines:
            raise ValueError(f"Unknown active split {self.active_split!r}")
        self.live_url = live_url.rstrip("/") if live_url else None
        self._stories_cache = {}
        self._fleet_cache = {}
        self._curve_cache = {}

    @property
    def engine(self):
        return self.engines[self.active_split]

    def switch_split(self, split):
        if split not in self.engines:
            raise KeyError(f"Split {split!r} not loaded (available: {list(self.engines)})")
        self.active_split = split
        return self.status()

    def splits_summary(self):
        return [
            {
                "split": sp,
                "active": sp == self.active_split,
                "n_windows": len(eng.order),
                "n_relays": len(set(eng.relays.values())),
                "masks": eng.bundle.masks,
                "e4_windows": len(eng.e4_order),
                "synthetic": eng.bundle.synthetic,
            }
            for sp, eng in self.engines.items()
        ]

    def status(self):
        st = self.engine.status()
        st["available_splits"] = self.splits_summary()
        st["live_url_configured"] = bool(self.live_url)
        return st

    def stories(self, split=None):
        sp = split or self.active_split
        if sp not in self._stories_cache:
            self._stories_cache[sp] = self.engines[sp].stories()
        return self._stories_cache[sp]

    def fleet(self, mask=0, split=None):
        sp = split or self.active_split
        eng = self.engines[sp]
        key = (sp, mask)
        if key not in self._fleet_cache:
            if mask not in eng.bundle.masks:
                raise ValueError(f"Mask level {mask}% not available in {sp}")
            self._fleet_cache[key] = eng.fleet(mask)
        return self._fleet_cache[key]

    def curve(self, mask=0, split=None):
        sp = split or self.active_split
        eng = self.engines[sp]
        key = (sp, mask)
        if key not in self._curve_cache:
            if mask not in eng.bundle.masks:
                raise ValueError(f"Mask level {mask}% not available in {sp}")
            self._curve_cache[key] = eng.curve(mask)
        return self._curve_cache[key]

    def live_status(self, timeout=1.0):
        if not self.live_url:
            return {"configured": False, "connected": False, "health": None, "error": "Live H100 URL not configured"}
        try:
            with urlopen(f"{self.live_url}/health", timeout=timeout) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            ok = body.get("status") == "ok"
            manifest_match = (
                self.engine.bundle.synthetic
                or body.get("frozen_candidate_manifest_sha256") == self.engine.bundle.manifest.get("frozen_candidate_manifest_sha256")
            )
            return {
                "configured": True,
                "connected": ok,
                "manifest_matches_bundle": manifest_match,
                "health": body,
                "error": None if ok else "Unexpected health response",
            }
        except (URLError, TimeoutError, OSError, ValueError) as err:
            return {"configured": True, "connected": False, "health": None, "error": str(err)}

    def live_infer(self, case_id, mask=0, generate=False, split=None, tasks=None):
        if not self.live_url:
            raise ValueError("Live H100 server URL is not configured (pass --live-url http://127.0.0.1:8001)")
        eng = self.engines[split] if split else self.engine
        if case_id not in eng.cases:
            raise KeyError(case_id)
        if mask not in eng.bundle.masks:
            raise ValueError(f"Mask level {mask}% not available in this bundle")

        all_tasks = (*ROLES, "single_agent")
        req_tasks = tuple(tasks) if tasks else all_tasks
        for t in req_tasks:
            if t not in all_tasks:
                raise ValueError(f"Unknown task {t!r}")

        case, _ = mask_case(eng.cases[case_id], mask)
        task_msgs = {}
        views = {}
        for r in ROLES:
            v, msgs = build_specialist_messages(case, r)
            views[r] = v
            if r in req_tasks:
                task_msgs[r] = msgs
        if "single_agent" in req_tasks:
            _, sa_msgs = build_single_agent_messages(case)
            task_msgs["single_agent"] = sa_msgs

        req = Request(
            f"{self.live_url}/infer",
            method="POST",
            data=json.dumps({"case_id": case_id, "tasks": task_msgs, "generate": bool(generate), "max_new_tokens": 300}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(req, timeout=90) as resp:
                live = json.loads(resp.read().decode("utf-8"))
        except (URLError, TimeoutError, OSError) as err:
            raise ValueError(f"Live H100 server unreachable: {err}") from err

        # Parse & live-verify 1e-6 citations locally + recompute logistic arbiters + check frozen reproduction
        from demo.engine import CLASSES3, _parse_generation, logistic_p3, short_name

        live_tasks = live["tasks"]
        frozen_probs_mask = eng.bundle.probs[mask]
        spec_diffs = []
        per_task = {}
        for task in req_tasks:
            t_out = live_tasks[task]
            lp = t_out["probs"]
            fp = frozen_probs_mask[task][case_id]
            max_d = max(abs(float(lp[k]) - float(fp[k])) for k in CLASS_CODES)
            if task in ROLES:
                spec_diffs.append(max_d)

            p3_t = p6_to_p3(np.array([[float(lp[k]) for k in CLASS_CODES]], dtype=np.float64))[0]
            cite_check = None
            if t_out.get("raw_text") is not None:
                first, cites, rationale, valid_json = _parse_generation(t_out["raw_text"])
                if task == "single_agent":
                    per = [verify_multi_view_citations(views, [c], tol=1e-6)["all_valid"] if isinstance(c, dict) else False for c in cites]
                else:
                    per = [verify_provenance_citations(views[task], [c], tol=1e-6)["all_valid"] if isinstance(c, dict) else False for c in cites]
                all_ok = bool(valid_json and cites and all(per))
                cite_check = {
                    "sampled": True,
                    "live_generated": True,
                    "first_line": first,
                    "valid_json": valid_json,
                    "truncated": bool(t_out.get("truncated")),
                    "completion_tokens": t_out.get("completion_tokens"),
                    "raw_text": t_out["raw_text"],
                    "citations": [
                        {"field": c.get("field") if isinstance(c, dict) else None,
                         "name": short_name(c.get("field", "")) if isinstance(c, dict) else None,
                         "value": c.get("value") if isinstance(c, dict) else None,
                         "verified": ok}
                        for c, ok in zip(cites, per)
                    ],
                    "all_verified": all_ok,
                    "template_text": rationale,
                }
            per_task[task] = {
                "probs": lp,
                "p3": [float(x) for x in p3_t],
                "prompt_tokens": t_out.get("prompt_tokens"),
                "max_abs_dp_vs_frozen": round(float(max_d), 6),
                "citations": cite_check,
            }

        # Recompute MA_R1 and B3 arbiters live (using frozen probs for any task not in req_tasks)
        live_table = {
            t: {case_id: {"probs": live_tasks[t]["probs"] if t in live_tasks else frozen_probs_mask[t][case_id]}}
            for t in all_tasks
        }
        p3_ma_live = logistic_p3(eng.bundle.arbiters["T41_MA_R1_arbiter"], stack_prob_logprob(live_table, [case_id], ROLES))[0]
        p3_b3_live = logistic_p3(eng.bundle.arbiters["T41_B3_recalibrator"], stack_prob_logprob(live_table, [case_id], ("single_agent",)))[0]
        t_ma = float(eng.thr["T41_MA_R1"]["t_mal"])
        t_b3 = float(eng.thr["T41_B3_recalibrated"]["t_mal"])
        ma_pred_live = int(apply_far_threshold_int(np.atleast_2d(p3_ma_live), t_ma)[0])
        b3_pred_live = int(apply_far_threshold_int(np.atleast_2d(p3_b3_live), t_b3)[0])

        frozen_out = eng.bundle.outputs[mask][case_id]
        p3_ma_frozen = np.array(frozen_out["p3"]["T41_MA_R1"], dtype=np.float64)
        ma_pred_frozen = int(frozen_out["pred"]["T41_MA_R1"])
        arb_dp = float(np.max(np.abs(p3_ma_live - p3_ma_frozen)))
        max_spec_dp = float(max(spec_diffs)) if spec_diffs else 0.0
        decision_match = (ma_pred_live == ma_pred_frozen)
        matches_frozen = bool(decision_match and arb_dp < 0.02)

        return {
            "case_id": case_id,
            "mask": mask,
            "elapsed_s": live.get("elapsed_s"),
            "gpu": live.get("gpu"),
            "tasks": per_task,
            "arbiter": {
                "p3_live": [float(x) for x in p3_ma_live],
                "p3_frozen": [float(x) for x in p3_ma_frozen],
                "t_mal": t_ma,
                "live_pred": ma_pred_live,
                "live_verdict": CLASSES3[ma_pred_live],
                "frozen_pred": ma_pred_frozen,
                "frozen_verdict": CLASSES3[ma_pred_frozen],
                "b3_live_pred": b3_pred_live,
                "b3_live_verdict": CLASSES3[b3_pred_live],
            },
            "reproduction_check": {
                "matches_frozen": matches_frozen,
                "decision_matches_frozen": decision_match,
                "max_abs_dp_arbiter": round(arb_dp, 6),
                "max_abs_dp_specialists": round(max_spec_dp, 6),
                "tolerance": 0.02,
            },
        }


def make_handler(engine_or_state):
    state = engine_or_state if isinstance(engine_or_state, DemoAppState) else DemoAppState(engine_or_state)

    class Handler(BaseHTTPRequestHandler):
        server_version = "IoVDemo/2"

        def log_message(self, fmt, *args):  # keep the console quiet during a talk
            return

        def _send(self, status, body, ctype="application/json; charset=utf-8"):
            data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _static(self, rel):
            path = (STATIC / rel).resolve()
            if STATIC not in path.parents or not path.is_file():
                return self._send(404, {"error": "not found"})
            ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript",):
                ctype += "; charset=utf-8"
            return self._send(200, path.read_bytes(), ctype)

        def do_GET(self):  # noqa: N802
            url = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                if url.path in ("/", "/index.html"):
                    return self._static("index.html")
                if url.path.startswith("/static/"):
                    return self._static(url.path[len("/static/"):])
                if url.path == "/api/status":
                    return self._send(200, state.status())
                if url.path == "/api/splits":
                    return self._send(200, {"active": state.active_split, "splits": state.splits_summary()})
                if url.path == "/api/cases":
                    eng = state.engines[q["split"]] if q.get("split") else state.engine
                    return self._send(200, eng.list_cases(q.get("filter", "all"), q.get("scenario") or None))
                if url.path == "/api/random":
                    eng = state.engines[q["split"]] if q.get("split") else state.engine
                    return self._send(200, {"case_id": eng.random_case(q.get("filter", "all"), q.get("scenario") or None)})
                if url.path == "/api/case":
                    eng = state.engines[q["split"]] if q.get("split") else state.engine
                    drop = q.get("drop") or None
                    return self._send(200, eng.case_detail(q["id"], int(q.get("mask", 0)), drop, q.get("arbiter", "learned")))
                if url.path == "/api/stories":
                    return self._send(200, state.stories(q.get("split") or None))
                if url.path == "/api/fleet":
                    return self._send(200, state.fleet(int(q.get("mask", 0)), q.get("split") or None))
                if url.path == "/api/curve":
                    return self._send(200, state.curve(int(q.get("mask", 0)), q.get("split") or None))
                if url.path == "/api/live_status":
                    return self._send(200, state.live_status())
                return self._send(404, {"error": "not found"})
            except KeyError as err:
                return self._send(404, {"error": f"unknown resource {err}"})
            except ValueError as err:
                return self._send(400, {"error": str(err)})

        def do_POST(self):  # noqa: N802
            url = urlparse(self.path)
            try:
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(min(length, 1 << 16)) or b"{}")
                if url.path == "/api/verify":
                    result = state.engine.verify_custom(body["case_id"], body["task"], body.get("citations", []))
                    return self._send(200, result)
                if url.path == "/api/switch_split":
                    return self._send(200, state.switch_split(body["split"]))
                if url.path == "/api/live_infer":
                    result = state.live_infer(
                        body["case_id"],
                        int(body.get("mask", 0)),
                        bool(body.get("generate", False)),
                        body.get("split") or None,
                        body.get("tasks") or None,
                    )
                    return self._send(200, result)
                return self._send(404, {"error": "not found"})
            except KeyError as err:
                return self._send(404, {"error": f"unknown resource {err}"})
            except (ValueError, TypeError) as err:
                return self._send(400, {"error": str(err)})

    return Handler


def serve(engine_or_state, host="127.0.0.1", port=8000):
    httpd = ThreadingHTTPServer((host, port), make_handler(engine_or_state))
    return httpd
