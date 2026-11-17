"""T19 capture/replay integrity, uncertainty/failure separation and safe projection."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
from types import SimpleNamespace
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from iov_diagnosis.artifacts import write_json
from iov_diagnosis.batch import expected_keys, read, run_batch
from iov_diagnosis.data import ROOT
from iov_diagnosis.diagnose import digest
from scripts import demo
from test_evidence import payload, record
from test_workflow import script_for


class DemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture_temp = tempfile.TemporaryDirectory()
        cls.fixtures = Path(cls.fixture_temp.name)
        cls.archive = cls.fixtures / "synthetic.zip"
        with zipfile.ZipFile(cls.archive, "w") as z:
            z.writestr("Monitoring-Dataset/medium_train_sft.jsonl", json.dumps(record(payload()))+"\n")
        cls.scripts = {"supported": script_for(), "uncertain": script_for(), "failure": script_for()}
        for entry in cls.scripts["uncertain"]["first"].values():
            entry["report"].update(score=0., confidence=0., abstain=True, evidence_cited=[])
        cls.scripts["failure"]["first"] = {role: {"error": "service_unavailable"} for role in demo.ROLES}
        for name, script in cls.scripts.items():
            path = cls.fixtures / (name+".json"); write_json(path, script)
            command = [sys.executable, "-m", "iov_diagnosis.collaborate", "--archive", str(cls.archive), "--case-id", "CASE_SECRET",
                       "--mock-script", str(path), "--output-dir", str(cls.fixtures / name)]
            result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            assert result.returncode == (1 if name == "failure" else 0), result.stderr

    @classmethod
    def tearDownClass(cls):
        cls.fixture_temp.cleanup()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
        self.limits = demo.config()

    def tearDown(self):
        self.temp.cleanup()

    def copied(self, name="supported"):
        path = self.root / name; shutil.copytree(self.fixtures / name, path); return path

    def rewrite_trace(self, folder, change):
        trace = read(folder / "trace.json"); change(trace); write_json(folder / "trace.json", trace)
        manifest = read(folder / "run_manifest.json"); manifest["artifacts_sha256"]["trace.json"] = digest(folder / "trace.json")
        write_json(folder / "run_manifest.json", manifest)

    def test_gallery_has_real_stages_and_distinguishes_uncertainty_from_failure(self):
        sources = [self.fixtures / n for n in self.scripts]
        before = {str(p): digest(p) for source in sources for p in source.glob("*.json")}
        cases = [demo.standalone(p, self.limits) for p in sources]
        self.assertEqual(cases[0]["diagnosis"], "benign")
        self.assertEqual((cases[1]["status"], cases[1]["diagnosis"]), ("completed", "insufficient_evidence"))
        self.assertEqual((cases[2]["status"], cases[2]["diagnosis"]), ("failed", None))
        self.assertEqual(cases[2]["ledger"]["reputation_loss"], "0")
        kinds = {f["kind"] for f in cases[0]["frames"]}
        self.assertTrue({"input", "attempt", "arbitration", "revision", "final"} <= kinds)
        out = demo.export(cases, self.root / "viewer", self.limits, sources)
        self.assertTrue((out / "index.html").exists())
        self.assertEqual(read(out / "demo_manifest.json")["actions"]["model_calls"], 0)
        self.assertEqual(before, {str(p): digest(p) for source in sources for p in source.glob("*.json")})
        with self.assertRaises(ValueError): demo.export(cases, out, self.limits, sources)

    def test_artifact_tampering_and_case_mismatch_refused(self):
        source = self.copied()
        with (source / "trace.json").open("a") as f: f.write(" ")
        with self.assertRaisesRegex(ValueError, "hash mismatch"): demo.standalone(source, self.limits)
        source2 = self.copied("uncertain")
        prediction = read(source2 / "prediction.json"); prediction["case_id"] = "DIFFERENT"; write_json(source2 / "prediction.json", prediction)
        manifest = read(source2 / "run_manifest.json"); manifest["artifacts_sha256"]["prediction.json"] = digest(source2 / "prediction.json"); write_json(source2 / "run_manifest.json", manifest)
        with self.assertRaisesRegex(ValueError, "Case identity"): demo.standalone(source2, self.limits)

    def test_failed_prediction_cannot_be_promoted_and_missing_steps_refused(self):
        source = self.copied("failure")
        trace = read(source / "trace.json"); trace["diagnosis"] = "benign"; trace["decision"]["diagnosis"] = "benign"
        with self.assertRaisesRegex(ValueError, "failure promoted"):
            demo.project(trace, "collaborative", {}, self.limits)
        source2 = self.copied()
        self.rewrite_trace(source2, lambda t: t["events"].remove(next(e for e in t["events"] if e["action"] == "attempt_complete")))
        with self.assertRaisesRegex(ValueError, "omits an attempt"): demo.standalone(source2, self.limits)

    def test_projection_excludes_prompts_responses_thinking_and_unknown_citation_fields(self):
        source = self.copied()
        def inject(trace):
            trace["thinking"] = "DO_NOT_EXPORT_THINKING"
            trace["ground_truth"] = "DO_NOT_EXPORT_TRUTH"
            attempt = trace["attempts"][0]["trace"]
            attempt["response"] = {"thinking": "DO_NOT_EXPORT_RESPONSE"}
            attempt["report"]["evidence_cited"][0]["thinking"] = "DO_NOT_EXPORT_CITATION"
        self.rewrite_trace(source, inject)
        projected = demo.standalone(source, self.limits)
        encoded = json.dumps(projected)
        self.assertNotIn("DO_NOT_EXPORT", encoded)
        self.assertNotIn('"messages"', encoded)
        self.assertEqual(projected["cost"]["unmeasured_calls"], projected["cost"]["agent_calls"])

    def test_html_escapes_observation_text_and_hashes_inline_assets(self):
        source = self.copied()
        attack = '</template><script>window.UNSAFE=true</script>'
        self.rewrite_trace(source, lambda t: t["attempts"][0]["trace"]["report"].update(rationale=attack))
        out = demo.export([demo.standalone(source, self.limits)], self.root / "html", self.limits, [source])
        page = (out / "index.html").read_text(encoding="utf-8")
        self.assertNotIn(attack, page)
        self.assertIn("&lt;/template&gt;", page)
        self.assertIn("connect-src &#x27;none&#x27;", page)
        self.assertNotIn("innerHTML", (ROOT / "assets/demo/viewer.js").read_text(encoding="utf-8"))
        for name in ("style.css", "viewer.js"):
            import base64
            text = (ROOT / "assets/demo" / name).read_text(encoding="utf-8")
            self.assertTrue(base64.b64encode(hashlib.sha256(text.encode()).digest()).decode() in page, "Inline asset CSP hash must use explicit UTF-8")

    def test_batch_terminal_replay_preserves_verifier_off_semantics(self):
        fixture = self.root / "batch-mock.json"
        write_json(fixture, {"version": 1, "origin": "synthetic", "cases": {"CASE_SECRET": {"collaborative": script_for()}}})
        run = self.root / "batch"
        manifest = run_batch(self.archive, "medium_train", ["CASE_SECRET"], ["verifier_off"], 1, run, mock_path=fixture)
        key = next(iter(manifest["terminal_sha256"]))
        projected = demo.batch_case(run, key, self.limits)
        self.assertFalse(projected["verifier_enabled"])
        self.assertFalse(any(f["kind"] == "correction" for f in projected["frames"]))
        self.assertTrue(all(not p["passed_citations"] for f in projected["frames"] if f["kind"] == "attempt" for p in f["peers"]))
        with self.assertRaises(ValueError): demo.batch_case(run, "../bad", self.limits)

    def test_capture_mock_cli_and_offline_failure_replay_exit_semantics(self):
        out = self.root / "capture"
        run = subprocess.run([sys.executable, "scripts/demo.py", "run", "--mode", "mock", "--archive", str(self.archive), "--case-id", "CASE_SECRET",
                              "--mock-script", str(self.fixtures / "supported.json"), "--output-dir", str(out)], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertTrue((out / "replay/index.html").exists())
        replay = subprocess.run([sys.executable, "scripts/demo.py", "replay", "--run-dir", str(self.fixtures / "failure"),
                                 "--output-dir", str(self.root / "failure-playback")], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(replay.returncode, 0, replay.stderr)  # Successfully replayed a failed execution; no substantive verdict.
        live = subprocess.run([sys.executable, "scripts/demo.py", "run", "--mode", "live", "--case-id", "CASE_SECRET",
                               "--output-dir", str(self.root / "refused-live")], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(live.returncode, 1)
        self.assertFalse((self.root / "refused-live").exists())

    def test_capture_timeout_never_promotes_partial_trace(self):
        args = SimpleNamespace(output_dir=self.root / "timeout", mode="mock", mock_reports=None, mock_script=self.fixtures / "supported.json", environment=None,
                               config=ROOT / "configs/diagnosis.json", workflow=ROOT / "configs/orchestration.json", policy=ROOT / "configs/decision_policy.json",
                               archive=self.archive, case_id="CASE_SECRET", demo_config=ROOT / "configs/demo.json")
        with patch.object(demo.subprocess, "run", side_effect=subprocess.TimeoutExpired("synthetic", .01)):
            self.assertEqual(demo.capture(args, self.limits), 1)
        result = read(args.output_dir / "capture_manifest.json")
        self.assertEqual(result["status"], "local_process_timeout")
        self.assertIsNone(result["diagnosis"])
        self.assertFalse((args.output_dir / "replay").exists())

    def test_limits_and_source_output_overlap_refused(self):
        with self.assertRaises(ValueError): demo.standalone(self.fixtures / "supported", {**self.limits, "max_source_bytes": 1})
        with self.assertRaises(ValueError): demo.export([], self.root / "no-cases", self.limits, [])
        source = self.fixtures / "supported"
        with self.assertRaises(ValueError): demo.export([demo.standalone(source, self.limits)], source / "new-report", self.limits, [source])


if __name__ == "__main__":
    unittest.main()
