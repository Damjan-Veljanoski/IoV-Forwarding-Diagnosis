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
from scripts.strong_rf_control import SeedAveragedRF, extract_full_parity_220_features
from scripts.t41_e2_masking import UNIT_NAMES, mask_case, select_masked_units
from scripts.t41_e5_e8_verdict import assign_scenarios_s1_s6, e5_predictions_from_role_probs, evaluate_3tier_rule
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

    @unittest.skipUnless(DEFAULT_ARCHIVE.exists(), "Requires local course archive relay-split-v1.zip")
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
        self.assertEqual(p2["multi_seed_protocol"]["seeds"], [41, 42, 43])
        self.assertEqual(p2["strong_rf_recipe_declared_before_cal_eval"]["feature_count"], 220)
        self.assertEqual(len(p2["strong_rf_recipe_declared_before_cal_eval"]["tuning_grid_12_candidates"]), 12)
        tiers = p2["primary_decision_rule"]["combined_verdict_tiers"]
        self.assertEqual(set(tiers.keys()), {"Established", "Consistent_but_not_established", "Not_supported"})
        self.assertIn("if_strong_forest_wins_on_validation", p2["primary_decision_rule"])
        b3_rule = p2["secondary_declared_rule_MA_vs_B3"]
        self.assertEqual(set(b3_rule["verdict"].keys()), {"Established", "Consistent_but_not_established", "Not_supported"})
        self.assertIn("no_switching", b3_rule)

    def test_strong_rf_220_features_and_seed_averaged_wrapper(self):
        if DEFAULT_ARCHIVE.exists():
            cases = [c for _, c in zip(range(12), iter_cases(DEFAULT_ARCHIVE, TRAIN_SPLIT)) if c.status != "invalid_input"]
            X = np.vstack([extract_full_parity_220_features(c) for c in cases])
            self.assertEqual(X.shape, (len(cases), 220))

        # Synthetic fit/predict/pickle smoke test (does NOT evaluate real Cal_R)
        import joblib
        rng = np.random.default_rng(9)
        Xs = rng.normal(size=(90, 220))
        Xs[0, 10:15] = np.nan
        ys = np.array(["benign", "insufficient_evidence", "malicious"] * 30, dtype=object)
        base_p = json.loads((ROOT / "configs/rf_regularization.json").read_text(encoding="utf-8"))["base_parameters"]
        base_p["n_estimators"] = 10
        ens = SeedAveragedRF(base_p, seeds=(600, 601), n_jobs=1).fit(Xs, ys)
        p3 = ens.predict_proba(Xs[:5])
        self.assertEqual(p3.shape, (5, 3))
        self.assertTrue(np.allclose(p3.sum(axis=1), 1.0, atol=1e-6))
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "rf.joblib"
            joblib.dump(ens, p)
            ens2 = joblib.load(p)
            self.assertTrue(np.allclose(p3, ens2.predict_proba(Xs[:5])))

    def test_hash_tamper_and_test_split_freeze_guards(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            adapters = {}
            for task in (*ROLES, "single_agent"):
                adir = run_dir / task / "adapter"
                adir.mkdir(parents=True)
                (adir / "adapter_config.json").write_text('{"r":16}\n', encoding="utf-8")
                (adir / "adapter_model.safetensors").write_bytes(f"mock_{task}".encode())
                af_sha, a_sha = hash_directory(adir)
                adapters[task] = {"relative_dir": f"{task}/adapter", "adapter_sha256": a_sha, "adapter_files_sha256": af_sha}
            fdir = run_dir / "fitted_models"
            fdir.mkdir(parents=True)
            mp = fdir / "dummy.joblib"
            mp.write_bytes(b"dummy")
            fm = {
                "adapters": adapters,
                "fitted_models": {"dummy": {"relative_path": "fitted_models/dummy.joblib", "sha256": sha256_file(mp)}},
            }
            fm_path = run_dir / "frozen_candidate_manifest.json"
            fm_path.write_text(json.dumps(fm), encoding="utf-8")
            verify_all_frozen_hashes(run_dir, fm)

            # Both --phase infer and --phase score MUST refuse test splits without a valid --freeze-record
            for phase_args in (
                ["--phase", "infer", "--task", "link"],
                ["--phase", "score", "--threshold-mode", "fixed_from_json"],
            ):
                r = subprocess.run([
                    sys.executable, str(ROOT / "scripts/t41_eval_split.py"),
                    *phase_args, "--split", "relay_test",
                    "--run-dir", str(run_dir), "--frozen-manifest", str(fm_path),
                    "--output-dir", str(run_dir / "out"),
                ], capture_output=True, text=True)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("PROTOCOL VIOLATION", r.stderr)

            # Freeze record WITHOUT frozen_candidate_manifest_sha256 must ALSO be rejected!
            fr_no_hash = run_dir / "freeze_no_hash.json"
            fr_no_hash.write_text(json.dumps({
                "status": "frozen",
                "allowed_splits": ["relay_test"],
            }), encoding="utf-8")
            r_no_hash = subprocess.run([
                sys.executable, str(ROOT / "scripts/t41_eval_split.py"),
                "--phase", "score", "--split", "relay_test",
                "--run-dir", str(run_dir), "--frozen-manifest", str(fm_path),
                "--freeze-record", str(fr_no_hash),
                "--output-dir", str(run_dir / "out"), "--threshold-mode", "fixed_from_json",
            ], capture_output=True, text=True)
            self.assertNotEqual(r_no_hash.returncode, 0)
            self.assertIn("PROTOCOL VIOLATION", r_no_hash.stderr)

            # Even with a valid freeze record + matching hash, --threshold-mode select_on_split on a test split must fail
            fr_path = run_dir / "freeze.json"
            fr_path.write_text(json.dumps({
                "status": "frozen",
                "allowed_splits": ["relay_test"],
                "frozen_candidate_manifest_sha256": sha256_file(fm_path),
            }), encoding="utf-8")
            r2 = subprocess.run([
                sys.executable, str(ROOT / "scripts/t41_eval_split.py"),
                "--phase", "score", "--split", "relay_test",
                "--run-dir", str(run_dir), "--frozen-manifest", str(fm_path),
                "--freeze-record", str(fr_path),
                "--output-dir", str(run_dir / "out"), "--threshold-mode", "select_on_split",
            ], capture_output=True, text=True)
            self.assertNotEqual(r2.returncode, 0)
            self.assertIn("PROTOCOL VIOLATION", r2.stderr)

            # Tamper detection must fail loudly
            (run_dir / "link" / "adapter" / "adapter_model.safetensors").write_bytes(b"tampered")
            with self.assertRaises(AssertionError):
                verify_all_frozen_hashes(run_dir, fm)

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

    @unittest.skipUnless(DEFAULT_ARCHIVE.exists(), "Requires local course archive relay-split-v1.zip")
    def test_e2_paired_masking_and_feature_compatibility(self):
        from iov_diagnosis.random_forest import extract_features
        from iov_diagnosis.threshold import predict_threshold
        from scripts.rich_rf_control import extract_rich_18path_features

        self.assertEqual(len(UNIT_NAMES), 12)
        cases = [c for _, c in zip(range(12), iter_cases(DEFAULT_ARCHIVE, TRAIN_SPLIT)) if c.status != "invalid_input"]
        for pct, exp_k in ((0, 0), (25, 3), (50, 6)):
            for c in cases:
                u1 = select_masked_units(c.case_id, pct)
                u2 = select_masked_units(c.case_id, pct)
                self.assertEqual(u1, u2)
                self.assertEqual(len(u1), exp_k)
                mc, _ = mask_case(c, pct)
                # Every baseline extractor, threshold rule, and LLM view renderer must succeed on masked cases
                f43 = extract_features(mc)
                f104 = extract_rich_18path_features(mc)
                f220 = extract_full_parity_220_features(mc)
                self.assertEqual(len(f43), 43)
                self.assertEqual(len(f104), 104)
                self.assertEqual(len(f220), 220)
                self.assertIn(predict_threshold(mc, 0.73)["diagnosis"], ("benign", "malicious", "insufficient_evidence"))
                for role in ROLES:
                    _, msgs = build_specialist_messages(mc, role)
                    self.assertIn("ROLE:", msgs[1]["content"])
                _, sm = build_single_agent_messages(mc)
                self.assertIn("CITABLE_EXACT:", sm[1]["content"])

    def test_e5_e8_and_3tier_verdict_logic(self):
        cfg = json.loads((ROOT / "configs/scenarios_s1_s6.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["source_partition_for_thresholds"], TRAIN_SPLIT)
        if DEFAULT_ARCHIVE.exists():
            cases = [c for _, c in zip(range(20), iter_cases(DEFAULT_ARCHIVE, TRAIN_SPLIT)) if c.status != "invalid_input"]
            seen_tags = set()
            for c in cases:
                tags = assign_scenarios_s1_s6(c, "malicious_selective_forwarding", cfg)
                self.assertGreater(len(tags), 0)
                seen_tags.update(tags)
            self.assertTrue(len(seen_tags) >= 2)

        # Synthetic E5 arbiter check
        cids = [f"c{i}" for i in range(12)]
        probs = {
            r: {cid: {"probs": {k: (0.85 if k == ("B" if i % 2 == 0 else "N") else 0.03) for k in CLASS_CODES}} for i, cid in enumerate(cids)}
            for r in ROLES
        }
        e5 = e5_predictions_from_role_probs(probs, cids, t_mal_mean_prob=0.5)
        self.assertEqual(set(e5.keys()), {"E5_equal_mean_prob_far_cal", "E5_equal_mean_prob_argmax", "E5_majority_vote", "E5_asymmetric_veto"})
        self.assertTrue(np.array_equal(e5["E5_majority_vote"], np.array([2 if i % 2 == 0 else 0 for i in range(12)])))

        # Synthetic 3-tier verdict check (clear win -> Established; tie -> Not_supported)
        def make_rows(err_b):
            rows = []
            for i in range(60):
                y = i % 3
                pa = y
                pb = (y + 1) % 3 if i < err_b else y
                rows.append({"case_id": f"x{i}", "relay": f"R{i % 10}", "y_int": y, "preds": {"A": pa, "B": pb}})
            return rows

        all_win = {sd: {sp: make_rows(15) for sp in ("relay_validation", "relay_test", "easy_test", "hard_stress_test", "case_heldout_test")} for sd in (41, 42, 43)}
        v_est = evaluate_3tier_rule("test_win", "A", "B", all_win)
        self.assertEqual(v_est["final_verdict"], "Established")

        s41_tie = {sd: {sp: make_rows(0 if (sd == 41 and sp == "relay_validation") else 15) for sp in ("relay_validation", "relay_test", "easy_test", "hard_stress_test", "case_heldout_test")} for sd in (41, 42, 43)}
        v_ns = evaluate_3tier_rule("test_tie", "A", "B", s41_tie)
        self.assertEqual(v_ns["final_verdict"], "Not_supported")


if __name__ == "__main__":
    unittest.main()
