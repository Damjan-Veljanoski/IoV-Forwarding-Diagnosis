"""Unit tests for the T41 pipeline: role-scoped views, manifest integrity, hash verification, and test-split guards."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np

from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases
from iov_diagnosis.evidence import ROLES
from scripts.t41_eval_split import (
    bootstrap_fa_diff_at_matched_recall,
    exact_mcnemar,
    paired_bootstrap_f1_and_acc,
    relay_bootstrap_single,
    select_far_threshold_exact,
    verify_all_frozen_hashes,
    wilson_ci95,
)
from scripts.t41_fit_arbiters import hash_directory, sha256_file, sha256_lines
from scripts.t41_views import (
    CLASS_CODES,
    ROLE_RATIONALE,
    build_single_agent_messages,
    build_specialist_messages,
    multi_view_citations_target,
    own_view_citations_target,
    verify_multi_view_citations,
    verify_provenance_citations,
)

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "artifacts/dev/t41_final_142_35/split_manifest.json"
PLAN_PATH = ROOT / "configs/experiment_plan_relay.json"


class T41PipelineTests(unittest.TestCase):
    def test_split_manifest_integrity_and_disjointness(self):
        m = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertEqual(m["source_partition"], TRAIN_SPLIT)
        self.assertEqual(m["train_relay_count"], 142)
        self.assertEqual(m["cal_relay_count"], 35)
        self.assertEqual(m["train_window_count"], len(m["train_case_ids_archive"]))
        self.assertEqual(m["cal_window_count"], len(m["cal_case_ids_archive"]))
        self.assertEqual(sha256_lines(m["train_relays"]), m["train_relays_sha256"])
        self.assertEqual(sha256_lines(m["cal_relays"]), m["cal_relays_sha256"])
        self.assertEqual(sha256_lines(m["train_case_ids_archive"]), m["train_case_ids_archive_sha256"])
        self.assertEqual(sha256_lines(m["cal_case_ids_archive"]), m["cal_case_ids_archive_sha256"])
        self.assertTrue(set(m["train_relays"]).isdisjoint(set(m["cal_relays"])))
        self.assertTrue(set(m["train_case_ids_archive"]).isdisjoint(set(m["cal_case_ids_archive"])))

    def test_views_role_scoped_rationales_and_exact_1e6_citations(self):
        cases = [c for _, c in zip(range(24), iter_cases(DEFAULT_ARCHIVE, TRAIN_SPLIT)) if c.status != "invalid_input"]
        self.assertGreater(len(cases), 0)
        for role in ROLES:
            self.assertEqual(set(ROLE_RATIONALE[role].keys()), set(CLASS_CODES))
            for case in cases:
                view, msgs = build_specialist_messages(case, role)
                cites = own_view_citations_target(view, role)
                self.assertTrue(verify_provenance_citations(view, cites, tol=1e-6)["all_valid"])
                self.assertIn("CITABLE_EXACT:", msgs[1]["content"])
        for case in cases[:8]:
            views, msgs = build_single_agent_messages(case)
            cites = multi_view_citations_target(views)
            self.assertTrue(verify_multi_view_citations(views, cites, tol=1e-6)["all_valid"])
            self.assertIn("CITABLE_EXACT:", msgs[1]["content"])

    def test_plan_pass2_fields(self):
        plan = json.loads(PLAN_PATH.read_text(encoding="utf-8"))
        p2 = plan["validation_passes"][1]
        self.assertEqual(p2["pass"], 2)
        self.assertEqual(p2["task"], "T41")
        self.assertEqual(p2["split_manifest"]["manifest_id"], "t41_relay_train_142_35_v1")
        self.assertGreaterEqual(len(p2["reported_metrics"]), 8)
        self.assertIn("headline_operating_point", p2["selection_rule_on_relay_validation"])

    def test_fit_arbiters_hash_tamper_and_test_split_guard(self):
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        cal_ids = manifest["cal_case_ids_archive"]
        rng = np.random.default_rng(123)
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            for task in (*ROLES, "single_agent"):
                tdir = run_dir / task
                adir = tdir / "adapter"
                adir.mkdir(parents=True)
                (adir / "adapter_config.json").write_text('{"r":16}\n', encoding="utf-8")
                (adir / "adapter_model.safetensors").write_bytes(f"mock_{task}".encode())
                af_sha, a_sha = hash_directory(adir)
                cp = tdir / "cal_probs.jsonl"
                with cp.open("w", encoding="utf-8") as fh:
                    for cid in cal_ids:
                        p = rng.dirichlet(np.ones(6))
                        fh.write(json.dumps({
                            "case_id": cid,
                            "probs": {CLASS_CODES[i]: round(float(p[i]), 6) for i in range(6)},
                            "logits": {CLASS_CODES[i]: 0.0 for i in range(6)},
                        }) + "\n")
                (tdir / "summary.json").write_text(json.dumps({
                    "manifest_id": manifest["manifest_id"],
                    "task": task,
                    "model_id": "Qwen/Qwen3.5-9B",
                    "seed": 41,
                    "adapter_sha256": a_sha,
                    "adapter_files_sha256": af_sha,
                    "cal_probs_sha256": sha256_file(cp),
                    "cal_metrics_standalone": {"macro_f1_3": 0.5},
                    "cal_generation_fidelity_1e6": {"all_citations_verified_1e6": "60/60"},
                    "train_med_prompt_tokens": 700,
                    "cal_med_prompt_tokens": 700,
                    "pure_train_seconds": 100.0,
                    "cal_forward_eval_seconds": 5.0,
                    "cal_gen_check_seconds": 5.0,
                    "total_seconds": 110.0,
                }), encoding="utf-8")

            r = subprocess.run(
                [sys.executable, str(ROOT / "scripts/t41_fit_arbiters.py"), "--run-dir", str(run_dir)],
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0, r.stderr + "\n" + r.stdout)
            fm_path = run_dir / "frozen_candidate_manifest.json"
            fm = json.loads(fm_path.read_text(encoding="utf-8"))
            self.assertEqual(len(fm["adapters"]), 5)
            self.assertEqual(len(fm["fitted_models"]), 10)
            verify_all_frozen_hashes(run_dir, fm)

            # Tamper detection must fail loudly
            (run_dir / "link" / "adapter" / "adapter_model.safetensors").write_bytes(b"tampered")
            with self.assertRaises(AssertionError):
                verify_all_frozen_hashes(run_dir, fm)

            # Test-split threshold tuning must be refused
            r2 = subprocess.run([
                sys.executable, str(ROOT / "scripts/t41_eval_split.py"),
                "--phase", "score", "--split", "relay_test",
                "--run-dir", str(run_dir), "--frozen-manifest", str(fm_path),
                "--output-dir", str(run_dir / "out"), "--threshold-mode", "select_on_split",
            ], capture_output=True, text=True)
            self.assertNotEqual(r2.returncode, 0)
            self.assertIn("PROTOCOL VIOLATION", r2.stderr)

    def test_stats_helpers(self):
        rng = np.random.default_rng(7)
        y = np.array([0, 0, 0, 1, 1, 2, 2, 2] * 10)
        g = np.array([f"r{i % 8}" for i in range(len(y))])
        p3 = rng.dirichlet([1, 1, 1], size=len(y))
        sel = select_far_threshold_exact(p3, y, cap=0.05)
        self.assertIn("cap_unmet", sel)
        w = wilson_ci95(2, 50)
        self.assertTrue(0 <= w[0] <= w[1] <= 1)
        mc = exact_mcnemar(y, y, np.roll(y, 1))
        self.assertTrue(0 <= mc["p_raw"] <= 1)
        rb = relay_bootstrap_single(y, y, g, n_boot=40)
        self.assertEqual(len(rb["macro_f1_ci95"]), 2)
        pb = paired_bootstrap_f1_and_acc(y, y, np.roll(y, 1), g, n_boot=40)
        self.assertEqual(len(pb["f1_ci95"]), 2)
        fb = bootstrap_fa_diff_at_matched_recall(p3, p3, y, g, n_boot=40)
        self.assertIn("rec>=88%", fb)


if __name__ == "__main__":
    unittest.main()
