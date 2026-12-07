"""Offline demo: bundle integrity, live-vs-frozen reproduction, locked story rules, guards and server."""
import _test_env  # noqa: F401  (must precede iov_diagnosis imports)

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import zipfile

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from demo.bundle import Bundle, BundleError
from demo.engine import CLASSES3, LEDGER_SYSTEMS, DemoEngine, logistic_p3, short_name
from demo.server import serve
from iov_diagnosis.evidence import ROLES
from scripts.demo_export_bundle import export_logistic_pipeline
from scripts.demo_make_dev_bundle import build

LABELS = ("honest_normal", "honest_link_degradation", "honest_congestion_full_queue",
          "malicious_blackhole", "malicious_selective_forwarding", "uncertain_needs_more_evidence")


def series(base, n=4, step=1.0):
    return [{"t_s": 10 + 2 * i, "value": round(base + step * i, 3)} for i in range(n)]


def payload(i, rng):
    recv = int(rng.integers(40, 120))
    fwd = int(recv * rng.uniform(0.2, 1.0))
    return {
        "session_id": f"S{i}", "monitored_node": f"N{i % 7}",
        "window": {"start_s": 10, "end_s": 20, "duration_s": 10},
        "raw_sources": {
            "watchdog_direct_observation": {
                "packets_overheard_received": recv, "packets_overheard_forwarded": fwd,
                "avg_forwarding_delay_ms": round(float(rng.uniform(5, 150)), 2),
                "observed_route_change_count": int(rng.integers(0, 6)),
                "watchdog_measured_rssi_from_node_dbm_samples": series(float(rng.uniform(-85, -50))),
            },
            "node_or_neighbor_query": {
                "monitored_node_report": {"queue_occupancy_percent_samples": series(float(rng.uniform(10, 95))),
                                          "queue_drop_percent": round(float(rng.uniform(0, 60)), 2)},
                "reported_link_quality_window": {
                    "upstream_to_monitored_rssi_dbm_samples": series(float(rng.uniform(-85, -50))),
                    "monitored_to_downstream_rssi_dbm_samples": series(float(rng.uniform(-85, -50))),
                },
            },
            "protocol_message": {"advertised_mobility_window": {
                "speed_samples_mps": series(float(rng.uniform(2, 20))),
                "heading_samples_deg": series(float(rng.uniform(0, 300)), step=5.0),
            }},
            "other_watchdog_query": {
                "upstream_sent_counter": recv + 3, "downstream_received_counter": fwd,
                "watchdog_reports": [
                    {"watchdog_id": f"W{k}", "packets_overheard_received": recv,
                     "packets_overheard_forwarded": fwd, "avg_rssi_from_monitored_node_dbm": -60.0,
                     "report_age_s": int(rng.integers(2, 20))}
                    for k in range(int(rng.integers(0, 3)))
                ],
            },
        },
    }


def make_archive(path, n=90, split="relay_validation"):
    rng = np.random.default_rng(3)
    rows = []
    for i in range(n):
        rows.append(json.dumps({
            "sample_id": f"CASE_{i:04d}",
            "ground_truth": {"true_behavior": LABELS[i % len(LABELS)]},
            "metadata": {"generation_case": "synthetic"},
            "messages": [{"role": "user", "content": json.dumps(payload(i, rng))},
                         {"role": "assistant", "content": "hidden"}],
        }))
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(f"Monitoring-Dataset/{split}_sft.jsonl", "\n".join(rows) + "\n")


class DemoFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.archive = root / "synthetic.zip"
        make_archive(cls.archive)
        cls.bundle_dir = build("relay_validation", cls.archive, root / "bundle", seed=11)
        cls.bundle = Bundle(cls.bundle_dir)
        cls.engine = DemoEngine(cls.bundle, cls.archive)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()


class BundleTests(DemoFixture):
    def test_bundle_is_synthetic_and_label_free(self):
        self.assertTrue(self.bundle.synthetic)
        for path in self.bundle_dir.rglob("*"):
            if path.is_file():
                text = path.read_text(encoding="utf-8", errors="ignore")
                for label in LABELS:
                    self.assertNotIn(label, text, f"label leaked into {path.name}")

    def test_modified_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            copy = Path(t) / "b"
            build("relay_validation", self.archive, copy, seed=11)
            p = copy / "thresholds.json"
            p.write_text(p.read_text(encoding="utf-8").replace("0.45", "0.30"), encoding="utf-8")
            with self.assertRaises(BundleError):
                Bundle(copy)

    def test_unlisted_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            copy = Path(t) / "b"
            build("relay_validation", self.archive, copy, seed=11)
            (copy / "extra.json").write_text("{}", encoding="utf-8")
            with self.assertRaises(BundleError):
                Bundle(copy)


class ArbiterTests(DemoFixture):
    def test_numpy_logistic_matches_sklearn(self):
        rng = np.random.default_rng(0)
        X, y = rng.normal(size=(200, 12)), rng.integers(0, 3, 200)
        pipe = make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=2000)).fit(X, y)
        params = export_logistic_pipeline(pipe)
        Xt = rng.normal(size=(50, 12))
        np.testing.assert_allclose(logistic_p3(params, Xt), pipe.predict_proba(Xt), atol=1e-10)

    def test_live_arbiters_reproduce_frozen_outputs(self):
        rep = self.engine.reproduction
        self.assertTrue(rep["ok"])
        self.assertEqual(rep["decision_mismatches"], 0)
        self.assertLess(rep["max_abs_dp"], 1e-6)


class CaseTests(DemoFixture):
    def test_case_detail_keeps_answer_separate(self):
        cid = self.engine.order[0]
        d = self.engine.case_detail(cid)
        self.assertEqual(set(d["answer"]), {"diagnosis", "detailed_label"})
        self.assertEqual(d["answer"]["diagnosis"], self.engine.truth[cid]["diagnosis"])
        for r in d["roles"]:
            self.assertNotIn(d["answer"]["detailed_label"], r["card_text"])
        self.assertEqual([r["role"] for r in d["roles"]], list(ROLES))
        self.assertEqual(d["arbiter"]["learned_pred"], d["arbiter"]["frozen_pred"])

    def test_role_isolation_lists_hidden_fields(self):
        d = self.engine.case_detail(self.engine.order[0])
        link = next(r for r in d["roles"] if r["role"] == "link")
        own = {f["name"] for f in link["fields"]}
        self.assertTrue(link["hidden_fields"])
        self.assertTrue(own.isdisjoint(link["hidden_fields"]))
        self.assertTrue(any("queue" in h for h in link["hidden_fields"]))

    def test_masking_and_ablation(self):
        cid = self.engine.order[1]
        d25 = self.engine.case_detail(cid, mask=25)
        d50 = self.engine.case_detail(cid, mask=50, drop="witness")
        self.assertEqual(len(d25["masked_units"]), 3)
        self.assertEqual(len(d50["masked_units"]), 6)
        self.assertEqual(d50["arbiter"]["system"], "E3_drop_witness")
        self.assertTrue(next(r for r in d50["roles"] if r["role"] == "witness")["dropped"])
        self.assertIsNone(d25["roles"][0]["citations"])
        with self.assertRaises(ValueError):
            self.engine.case_detail(cid, mask=10)

    def test_model_input_and_output(self):
        e = self.engine
        cid = e.e4_order[0]
        d = e.case_detail(cid)
        link = d["roles"][0]
        self.assertEqual(link["io"]["user"], link["card_text"])
        self.assertIn("single-letter class code", link["io"]["system"])
        self.assertEqual(link["io"]["generation"]["raw_text"], self.bundle.generations["link"][cid]["raw_text"])
        self.assertEqual(link["io"]["class_probs"], self.bundle.probs[0]["link"][cid])
        self.assertIn("union of all four", d["single_agent"]["io"]["system"])
        outside = next(c for c in e.order if c not in e.e4)
        self.assertIsNone(e.case_detail(outside)["roles"][0]["io"]["generation"])
        masked = e.case_detail(cid, mask=25)["roles"][0]["io"]
        self.assertIsNone(masked["generation"])
        self.assertEqual(masked["class_probs"], self.bundle.probs[25]["link"][cid])

    def test_e5_arbiters_switch_final_verdict(self):
        cid = self.engine.order[2]
        d = self.engine.case_detail(cid, arbiter="majority_vote")
        self.assertEqual(d["arbiter"]["final_pred"], d["arbiter"]["e5"]["majority_vote"])

    def test_verifier_rejects_tampered_value(self):
        cid = self.engine.e4_order[0]
        cites = self.engine.citation_check(cid, "link")["citations"]
        good = [{"field": c["field"], "value": c["value"]} for c in cites]
        self.assertTrue(self.engine.verify_custom(cid, "link", good)["all_verified"])
        bad = [dict(good[0], value=good[0]["value"] + 0.01)] + good[1:]
        res = self.engine.verify_custom(cid, "link", bad)
        self.assertFalse(res["all_verified"])
        self.assertFalse(res["citations"][0]["verified"])

    def test_planted_truncation_and_tamper_are_caught(self):
        witness = [self.engine.citation_check(c, "witness") for c in self.engine.e4_order]
        self.assertEqual(sum(not w["all_verified"] for w in witness), 2)

    def test_short_names(self):
        self.assertEqual(short_name("raw_sources.protocol_message.advertised_mobility_window.speed_samples_mps#mean"),
                         "Advertised: speed (mean)")


class StoryTests(DemoFixture):
    def test_stories_follow_locked_rules(self):
        s = self.engine.stories()["stories"]
        e, P = self.engine, self.engine._pred
        r1 = s["rule_1_benign_exoneration"]
        if r1["case_id"]:
            c = r1["case_id"]
            self.assertIn(e.truth[c]["detailed_label"], ("honest_link_degradation", "honest_congestion_full_queue"))
            self.assertEqual(P(c, "T41_MA_R1"), 0)
            self.assertTrue(e.all_four_verified(c))
        r4 = s["rule_4_ma_error_comparator_win"]
        if r4["case_id"]:
            self.assertNotEqual(P(r4["case_id"], "T41_MA_R1"), e.y[r4["case_id"]])
        r5 = s["rule_5_failure_and_verifier_guard"]
        self.assertEqual(r5["tier"], "tier_1_real_e4_failure")
        for st in s.values():
            if st["case_id"] and st["pool"] == "e4_60_sample":
                self.assertIn(st["case_id"], e.e4)

    def test_first_match_in_archive_order(self):
        e = self.engine
        r2 = e.stories()["stories"]["rule_2_malicious_selective_forwarding"]
        if r2["case_id"] and r2["tier"] == "tier_3_fallback_any_verified_selective":
            earlier = e.e4_order[: e.e4_order.index(r2["case_id"])]
            for c in earlier:
                self.assertFalse(e.truth[c]["detailed_label"] == "malicious_selective_forwarding"
                                 and e._pred(c, "T41_MA_R1") == 2 and e.all_four_verified(c))

    def test_filters_are_consistent(self):
        e = self.engine
        beat = {r["case_id"] for r in e.list_cases("ma_beat")}
        lost = {r["case_id"] for r in e.list_cases("ma_lost")}
        self.assertTrue(beat.isdisjoint(lost))
        self.assertEqual(len(e.list_cases("e4")), len(e.e4_order))


class FleetTests(DemoFixture):
    def test_fleet_totals_match_frozen_decisions(self):
        e = self.engine
        f = e.fleet()
        for s in LEDGER_SYSTEMS:
            fa = sum(1 for c in e.order if e.y[c] == 0 and e._pred(c, s) == 2)
            caught = sum(1 for c in e.order if e.y[c] == 2 and e._pred(c, s) == 2)
            self.assertEqual(f["summary"][s]["false_accusations"], fa)
            self.assertEqual(f["summary"][s]["attacks_caught"], caught)
            self.assertEqual(f["steps"][-1]["cum"][s][0], fa)
            self.assertLessEqual(f["summary"][s]["wrongful_reputation_loss"], 0.1 * fa + 1e-9)

    def test_curve_operating_points(self):
        c = self.engine.curve()
        self.assertEqual(set(c), {"T41_MA_R1", "T41_B3_recalibrated", "B2_RF_strong_142", "B2_RF_142"})
        for v in c.values():
            self.assertTrue(0 <= v["operating_point"]["far"] <= 1)


class GuardTests(DemoFixture):
    def test_synthetic_bundle_refused_on_test_split(self):
        b = deepcopy(self.bundle)
        b.split = "relay_test"
        with self.assertRaises(ValueError):
            DemoEngine(b, self.archive)

    def test_real_test_bundle_needs_freeze_record(self):
        b = deepcopy(self.bundle)
        b.synthetic, b.split = False, "relay_test"
        with tempfile.TemporaryDirectory() as t:
            frozen = Path(t) / "frozen.json"
            frozen.write_text("{}", encoding="utf-8")
            from scripts.t41_eval_split import sha256_file
            b.manifest = dict(b.manifest, frozen_candidate_manifest_sha256=sha256_file(frozen))
            with self.assertRaises(ValueError):
                DemoEngine(b, self.archive, frozen, None)

    def test_real_bundle_needs_matching_frozen_manifest(self):
        b = deepcopy(self.bundle)
        b.synthetic = False
        with tempfile.TemporaryDirectory() as t:
            frozen = Path(t) / "frozen.json"
            frozen.write_text("{}", encoding="utf-8")
            b.manifest = dict(b.manifest, frozen_candidate_manifest_sha256="0" * 64)
            with self.assertRaises(ValueError):
                DemoEngine(b, self.archive, frozen)


class ServerTests(DemoFixture):
    def setUp(self):
        self.httpd = serve(self.engine, port=0)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def get(self, path):
        with urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=10) as r:
            return r.status, r.read()

    def test_endpoints(self):
        status, body = self.get("/api/status")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["synthetic"])
        cid = self.engine.order[0]
        _, body = self.get(f"/api/case?id={cid}&mask=0")
        self.assertEqual(json.loads(body)["case_id"], cid)
        status, body = self.get("/")
        self.assertIn(b"Relay Diagnosis Replay", body)
        cites = self.engine.citation_check(self.engine.e4_order[0], "link")["citations"]
        req = Request(f"http://127.0.0.1:{self.port}/api/verify", method="POST",
                      data=json.dumps({"case_id": self.engine.e4_order[0], "task": "link",
                                       "citations": [{"field": c["field"], "value": c["value"]} for c in cites]}).encode(),
                      headers={"Content-Type": "application/json"})
        with urlopen(req, timeout=10) as r:
            self.assertTrue(json.loads(r.read())["all_verified"])

    def test_errors_and_traversal(self):
        for path in ("/api/case?id=NOPE", "/static/../engine.py", "/api/case?id=CASE_0000&mask=7"):
            with self.assertRaises(HTTPError) as ctx:
                self.get(path)
            self.assertIn(ctx.exception.code, (400, 404))

    def test_fleet_curve_splits_and_offline_live_status(self):
        st, body = self.get("/api/fleet?mask=0")
        self.assertEqual(st, 200)
        fl = json.loads(body)
        self.assertEqual(len(fl["steps"]), len(self.engine.order))
        self.assertIn("T41_MA_R1", fl["summary"])

        st, body = self.get("/api/curve?mask=0")
        self.assertEqual(st, 200)
        cv = json.loads(body)
        self.assertIn("T41_MA_R1", cv)
        self.assertTrue(len(cv["T41_MA_R1"]["points"]) > 10)

        st, body = self.get("/api/splits")
        self.assertEqual(st, 200)
        sp = json.loads(body)
        self.assertEqual(sp["active"], "relay_validation")
        self.assertEqual(len(sp["splits"]), 1)

        st, body = self.get("/api/live_status")
        self.assertEqual(st, 200)
        ls = json.loads(body)
        self.assertFalse(ls["connected"])


class LiveProxyAndMultiSplitTests(DemoFixture):
    def test_live_h100_proxy_reproduction_check_and_multi_split(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from demo.server import DemoAppState

        # Spin up a tiny mock H100 server returning exact frozen probs + real verified citations
        eng = self.engine
        cid = eng.e4_order[0]
        mock_mode = {"perturb": False}

        class MockH100(BaseHTTPRequestHandler):
            def log_message(self, *a):
                return

            def do_GET(self):
                if self.path == "/health":
                    data = json.dumps({"status": "ok", "model_id": "Qwen/Qwen3.5-9B", "seed": 41, "gpu": "Mock H100"}).encode()
                    self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

            def do_POST(self):
                n = int(self.headers.get("Content-Length", 0))
                req = json.loads(self.rfile.read(n))
                c = req["case_id"]
                tasks_out = {}
                for t in (*ROLES, "single_agent"):
                    pr = dict(eng.bundle.probs[0][t][c])
                    if mock_mode["perturb"]:
                        pr = {k: (0.95 if k == "B" else 0.01) for k in pr}
                    raw_text = eng.bundle.generations[t][c]["raw_text"]
                    tasks_out[t] = {"probs": pr, "prompt_tokens": 500, "raw_text": raw_text, "completion_tokens": 50, "truncated": False}
                data = json.dumps({"case_id": c, "elapsed_s": 0.12, "gpu": "Mock H100", "tasks": tasks_out}).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

        mock_srv = ThreadingHTTPServer(("127.0.0.1", 0), MockH100)
        mock_port = mock_srv.server_address[1]
        threading.Thread(target=mock_srv.serve_forever, daemon=True).start()

        state = DemoAppState({"relay_validation": eng, "split_b": eng}, active_split="relay_validation",
                             live_url=f"http://127.0.0.1:{mock_port}")
        httpd = serve(state, port=0)
        port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            with urlopen(f"http://127.0.0.1:{port}/api/live_status", timeout=5) as r:
                ls = json.loads(r.read())
            self.assertTrue(ls["connected"])

            req = Request(f"http://127.0.0.1:{port}/api/live_infer", method="POST",
                          data=json.dumps({"case_id": cid, "mask": 0, "generate": True}).encode(),
                          headers={"Content-Type": "application/json"})
            with urlopen(req, timeout=10) as r:
                res = json.loads(r.read())
            self.assertTrue(res["reproduction_check"]["matches_frozen"])
            self.assertLess(res["reproduction_check"]["max_abs_dp_arbiter"], 1e-6)
            self.assertTrue(res["tasks"]["link"]["citations"]["all_verified"])

            # Switch split via API
            sreq = Request(f"http://127.0.0.1:{port}/api/switch_split", method="POST",
                           data=json.dumps({"split": "split_b"}).encode(),
                           headers={"Content-Type": "application/json"})
            with urlopen(sreq, timeout=5) as r:
                sw = json.loads(r.read())
            self.assertEqual(len(sw["available_splits"]), 2)
        finally:
            httpd.shutdown(); httpd.server_close()
            mock_srv.shutdown(); mock_srv.server_close()


if __name__ == "__main__":
    unittest.main()
