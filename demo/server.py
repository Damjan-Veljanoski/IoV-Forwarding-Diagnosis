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

from iov_diagnosis.data import EvidenceCase, ROOT
from iov_diagnosis.evidence import EVIDENCE_TOOLS, ROLES, project_evidence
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

    def _build_custom_case(self, spec):
        """Construct a contract-validated EvidenceCase from user-provided observable inputs."""
        contract = json.loads((ROOT / "configs/evidence_contract.json").read_text(encoding="utf-8"))
        dur = max(1, int(spec.get("duration_s", 30)))
        times = [0, max(1, dur // 3), max(2, (2 * dur) // 3), dur]

        def series(val, step=0.0, lo=None, hi=None):
            if val is None:
                return None
            out = []
            for idx, t in enumerate(times):
                v = float(val) + step * (idx - 1.5)
                if lo is not None:
                    v = max(lo, v)
                if hi is not None:
                    v = min(hi, v)
                out.append({"t_s": int(t), "value": round(v, 3)})
            return out

        def heading_series(total_deg):
            if total_deg is None:
                return None
            step = float(total_deg) / max(1, len(times) - 1)
            return [{"t_s": int(t), "value": round((90.0 + idx * step) % 360.0, 2)} for idx, t in enumerate(times)]

        recv = None if spec.get("received") is None else max(0, int(spec["received"]))
        fwd = None if spec.get("forwarded") is None else max(0, int(spec["forwarded"]))
        if recv is not None and fwd is not None:
            fwd = min(fwd, recv)

        w_obs = {
            "packets_overheard_received": recv,
            "packets_overheard_forwarded": fwd,
            "avg_forwarding_delay_ms": None if spec.get("delay_ms") is None else max(0.0, float(spec["delay_ms"])),
            "observed_route_change_count": None if spec.get("route_changes") is None else max(0, int(spec["route_changes"])),
            "watchdog_measured_rssi_from_node_dbm_samples": series(spec.get("rssi_watchdog")),
        }

        q_occ = spec.get("queue_mean")
        q_drop = spec.get("queue_drop")
        node_q = {
            "monitored_node_report": {
                "queue_occupancy_percent_samples": series(q_occ, lo=0.0, hi=100.0),
                "queue_drop_percent": None if q_drop is None else max(0.0, min(100.0, float(q_drop))),
            },
            "reported_link_quality_window": {
                "upstream_to_monitored_rssi_dbm_samples": series(spec.get("rssi_upstream")),
                "monitored_to_downstream_rssi_dbm_samples": series(spec.get("rssi_downstream")),
            },
        }

        speed_mps = None if spec.get("speed_kmh") is None else max(0.0, float(spec["speed_kmh"]) / 3.6)
        proto_msg = {
            "advertised_mobility_window": {
                "speed_samples_mps": series(speed_mps, lo=0.0),
                "heading_samples_deg": heading_series(spec.get("heading_change")),
            }
        }

        n_nb = max(0, min(5, int(spec.get("neighbors_total", 0) or 0)))
        n_fresh = max(0, min(n_nb, int(spec.get("neighbors_fresh", n_nb) or 0)))
        nb_loss = max(0.0, min(100.0, float(spec.get("neighbor_loss_pct", 0.0) if spec.get("neighbor_loss_pct") is not None else 0.0)))
        nb_rssi = float(spec.get("rssi_watchdog")) if spec.get("rssi_watchdog") is not None else -68.0
        reports = []
        nb_recv = recv if recv is not None and recv > 0 else 80
        nb_fwd = max(0, min(nb_recv, int(round(nb_recv * (1.0 - nb_loss / 100.0)))))
        for i in range(n_nb):
            age = 8 if i < n_fresh else dur + 25
            reports.append({
                "watchdog_id": f"custom_w{i + 1}",
                "packets_overheard_received": nb_recv,
                "packets_overheard_forwarded": nb_fwd,
                "avg_rssi_from_monitored_node_dbm": round(nb_rssi, 2),
                "report_age_s": age,
            })

        other_q = {
            "upstream_sent_counter": recv,
            "downstream_received_counter": fwd,
            "watchdog_reports": reports,
        }

        payload = {
            "window": {"start_s": 0, "end_s": dur, "duration_s": dur},
            "raw_sources": {
                "watchdog_direct_observation": w_obs,
                "node_or_neighbor_query": node_q,
                "protocol_message": proto_msg,
                "other_watchdog_query": other_q,
            },
        }
        observations, monitor_summary = project_evidence(payload, contract)
        status = "ready" if all(
            item["status"] == "available" for items in observations.values() for item in items
        ) else "partial"
        cid = str(spec.get("case_id") or "CUSTOM_001")
        return EvidenceCase(cid, "custom", 0, status, observations, monitor_summary)

    def custom_infer(self, spec, generate=False, tasks=None):
        """Run a brand-new user-defined window live on the H100 and combine via the logistic arbiter."""
        if not self.live_url:
            raise ValueError("Live H100 server URL is not configured")
        from demo.engine import CLASSES3, _field_rows, _parse_generation, logistic_p3, short_name

        eng = self.engine
        case = self._build_custom_case(spec)
        cid = case.case_id
        req_tasks = tuple(tasks) if tasks else tuple(ROLES)
        views = {}
        task_msgs = {}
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
            data=json.dumps({"case_id": cid, "tasks": task_msgs, "generate": bool(generate), "max_new_tokens": 300}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(req, timeout=90) as resp:
                live = json.loads(resp.read().decode("utf-8"))
        except (URLError, TimeoutError, OSError) as err:
            raise ValueError(f"Live H100 server unreachable: {err}") from err

        live_tasks = live["tasks"]
        roles_out = []
        for r in ROLES:
            t_out = live_tasks.get(r)
            lp = t_out["probs"] if t_out else {k: 1.0 / 6.0 for k in CLASS_CODES}
            p3_t = p6_to_p3(np.array([[float(lp[k]) for k in CLASS_CODES]], dtype=np.float64))[0]
            top_code = max(CLASS_CODES, key=lambda k: float(lp[k]))
            msgs_r = task_msgs.get(r) or build_specialist_messages(case, r)[1]
            cite_check = None
            gen_obj = None
            if t_out and t_out.get("raw_text") is not None:
                first, cites, rationale, valid_json = _parse_generation(t_out["raw_text"])
                per = [verify_provenance_citations(views[r], [c], tol=1e-6)["all_valid"] if isinstance(c, dict) else False for c in cites]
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
                    "all_verified": bool(valid_json and cites and all(per)),
                    "template_text": rationale,
                }
                gen_obj = {
                    "raw_text": t_out["raw_text"],
                    "first_line": first,
                    "valid_json": valid_json,
                    "truncated": bool(t_out.get("truncated")),
                    "completion_tokens": t_out.get("completion_tokens"),
                }
            roles_out.append({
                "role": r,
                "status": views[r]["status"],
                "coverage": views[r]["coverage"],
                "fields": _field_rows(views[r]),
                "p6": lp,
                "p3": [float(x) for x in p3_t],
                "top_code": top_code,
                "citations": cite_check,
                "io": {
                    "system": msgs_r[0]["content"],
                    "user": msgs_r[1]["content"],
                    "user_lines": len(msgs_r[1]["content"].splitlines()),
                    "prompt_tokens": t_out.get("prompt_tokens") if t_out else None,
                    "class_probs": lp,
                    "live": True,
                    "generation": gen_obj,
                    "liveGeneration": gen_obj,
                    "liveCitations": cite_check,
                    "liveGenSec": f"{live.get('elapsed_s', 0):.1f}" if gen_obj else None,
                },
            })

        arb_out = None
        if all(r in live_tasks for r in ROLES):
            live_table = {r: {cid: {"probs": live_tasks[r]["probs"]}} for r in ROLES}
            p3_ma = logistic_p3(eng.bundle.arbiters["T41_MA_R1_arbiter"], stack_prob_logprob(live_table, [cid], ROLES))[0]
            t_ma = float(eng.thr["T41_MA_R1"]["t_mal"])
            pred_ma = int(apply_far_threshold_int(np.atleast_2d(p3_ma), t_ma)[0])
            arb_out = {
                "mode": "learned",
                "system": "T41_MA_R1",
                "dropped_role": None,
                "p3": [float(x) for x in p3_ma],
                "t_mal": t_ma,
                "learned_pred": pred_ma,
                "final_pred": pred_ma,
                "frozen_pred": pred_ma,
            }

        return {
            "case_id": cid,
            "relay": "CUSTOM",
            "split": "custom",
            "custom": True,
            "custom_spec": spec,
            "mask": 0,
            "masked_units": [],
            "in_e4_sample": False,
            "scenarios": [],
            "schematic": eng._schematic(views),
            "roles": roles_out,
            "arbiter": arb_out,
            "answer": None,
            "liveMeta": {
                "gpu": live.get("gpu"),
                "elapsed_s": live.get("elapsed_s"),
                "custom": True,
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
                if url.path == "/api/custom_infer":
                    result = state.custom_infer(
                        body.get("spec") or {},
                        bool(body.get("generate", False)),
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
