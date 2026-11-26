"""Build and verify the clean, standalone, zero-T-naming course submission archive (.zip).

Assembles release/IoV_Forwarding_Diagnosis_Submission.zip from an explicit allowlist of clean
source code, configs, prompts, active scripts, unit tests, synthetic quickstart examples,
cryptographic freeze manifests, sealed machine-readable results, regenerated zero-T-naming
publication tables/figures/worked traces, and (optionally) the final research report PDF.

All internal task-board labels (T13/T17/T18/T19/T41), dev folders (artifacts/dev/), git commit
references, and institutional cluster usernames are stripped from the standalone submission tree,
while preserving exact cryptographic provenance of the original frozen runs in
results/freeze/freeze_manifest.json.

Usage:
  python scripts/build_submission_zip.py
  python scripts/build_submission_zip.py --include-report
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
TOP_DIR = "IoV_Forwarding_Diagnosis_Submission"

# Exact rename map: repo script -> clean standalone submission script
SCRIPT_RENAME_MAP = {
    "t41_make_manifest.py": "make_split_manifest.py",
    "t41_views.py": "role_views.py",
    "t41_train_cal.py": "train_specialists.py",
    "t41_fit_arbiters.py": "fit_arbiters.py",
    "t41_eval_split.py": "evaluate_split.py",
    "t41_make_freeze.py": "make_freeze_manifest.py",
    "t41_e2_masking.py": "eval_masking.py",
    "t41_e5_e8_verdict.py": "score_ablations_verdicts.py",
    "strong_rf_control.py": "strong_rf_baseline.py",
    "rich_rf_control.py": "summary_rf_baseline.py",
    "train_analysis.py": "train_analysis.py",
    "materialize_relay_split.py": "materialize_relay_split.py",
    "prepare_protocol.py": "prepare_protocol.py",
    "check_environment.py": "check_environment.py",
    "setup.ps1": "setup.ps1",
    "run_sample_diagnosis.py": "run_sample_diagnosis.py",
    "run_demo.py": "run_demo.py",
    "demo_export_bundle.py": "export_demo_bundle.py",
    "demo_make_dev_bundle.py": "make_dev_demo_bundle.py",
    "demo_live_h100_server.py": "live_gpu_server.py",
}

SLURM_RENAME_MAP = {
    "slurm_t41_train_ma.sh": "slurm_train_specialists.sh",
    "slurm_t41_train_b3.sh": "slurm_train_single_agent.sh",
    "slurm_t41_val_pass2.sh": "slurm_eval_validation.sh",
    "slurm_t41_frozen_test_suite.sh": "slurm_eval_test_suite.sh",
    "slurm_demo_live_h100.sh": "slurm_live_demo_server.sh",
}

# Ordered longest-first string rewrites applied to Python scripts, demo code, tests, and shell templates
CODE_REWRITES = [
    # Python module imports
    ("scripts.t41_make_manifest", "scripts.make_split_manifest"),
    ("scripts.t41_views", "scripts.role_views"),
    ("scripts.t41_train_cal", "scripts.train_specialists"),
    ("scripts.t41_fit_arbiters", "scripts.fit_arbiters"),
    ("scripts.t41_eval_split", "scripts.evaluate_split"),
    ("scripts.t41_make_freeze", "scripts.make_freeze_manifest"),
    ("scripts.t41_e2_masking", "scripts.eval_masking"),
    ("scripts.t41_e5_e8_verdict", "scripts.score_ablations_verdicts"),
    ("scripts.strong_rf_control", "scripts.strong_rf_baseline"),
    ("scripts.rich_rf_control", "scripts.summary_rf_baseline"),
    ("scripts.demo_export_bundle", "scripts.export_demo_bundle"),
    ("scripts.demo_make_dev_bundle", "scripts.make_dev_demo_bundle"),
    ("scripts.demo_live_h100_server", "scripts.live_gpu_server"),
    # File paths for scripts
    ("scripts/t41_make_manifest.py", "scripts/make_split_manifest.py"),
    ("scripts/t41_views.py", "scripts/role_views.py"),
    ("scripts/t41_train_cal.py", "scripts/train_specialists.py"),
    ("scripts/t41_fit_arbiters.py", "scripts/fit_arbiters.py"),
    ("scripts/t41_eval_split.py", "scripts/evaluate_split.py"),
    ("scripts/t41_make_freeze.py", "scripts/make_freeze_manifest.py"),
    ("scripts/t41_e2_masking.py", "scripts/eval_masking.py"),
    ("scripts/t41_e5_e8_verdict.py", "scripts/score_ablations_verdicts.py"),
    ("scripts/strong_rf_control.py", "scripts/strong_rf_baseline.py"),
    ("scripts/rich_rf_control.py", "scripts/summary_rf_baseline.py"),
    ("scripts/t17_generate_results.py", "scripts/generate_results.py"),
    ("scripts/demo_export_bundle.py", "scripts/export_demo_bundle.py"),
    ("scripts/demo_make_dev_bundle.py", "scripts/make_dev_demo_bundle.py"),
    ("scripts/demo_live_h100_server.py", "scripts/live_gpu_server.py"),
    ("scripts/slurm_t41_train_ma.sh", "scripts/slurm_train_specialists.sh"),
    ("scripts/slurm_t41_train_b3.sh", "scripts/slurm_train_single_agent.sh"),
    ("scripts/slurm_t41_val_pass2.sh", "scripts/slurm_eval_validation.sh"),
    ("scripts/slurm_t41_frozen_test_suite.sh", "scripts/slurm_eval_test_suite.sh"),
    ("scripts/slurm_demo_live_h100.sh", "scripts/slurm_live_demo_server.sh"),
    # Clean results/ paths
    ("artifacts/dev/t41_final_142_35", "results/calibration"),
    ("artifacts/freeze/t13_freeze_manifest.json", "results/freeze/freeze_manifest.json"),
    ("artifacts/freeze", "results/freeze"),
    ("artifacts/test_frozen", "results/sealed_test"),
    ("artifacts/results_t17", "results"),
    ("artifacts/split_study/relay_split_v1/materialization_audit.json", "results/split_audit/materialization_audit.json"),
    ("artifacts/split_study/relay_split_v1", "results/split_audit"),
    ("artifacts/reproducibility", "results/reproducibility"),
    ("artifacts/local/t41_final_142_35", "artifacts/local/runs"),
    ("/val_pass2/", "/validation/"),
    ("val_pass2/", "validation/"),
    ("t41_final_verdicts_e5_e8.json", "final_verdicts_e5_e8.json"),
    ("t13_freeze_manifest.json", "freeze_manifest.json"),
]

FORBIDDEN_NAME_PATTERNS = (
    "monitoring-dataset",
    "relay-split-v1.zip",
    "final_project_specifications",
    "__pycache__",
    ".pyc",
    ".git/",
    ".venv/",
    "artifacts/local/",
    "artifacts/dev/",
    "slurm_job_1036.out",
)

SECRET_RE = re.compile(
    r"(10\.\d+\.\d+\.\d+|sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{16,}|hf_[A-Za-z0-9]{16,}|"
    r"AIza[0-9A-Za-z_\-]{20,}|AKIA[0-9A-Z]{16}|BEGIN (?:RSA|OPENSSH|EC) PRIVATE KEY)",
    re.I,
)
CLUSTER_USER_RE = re.compile(r"(acn_group1|/data/student_storage)", re.I)
T_TICKET_RE = re.compile(r"\b(?:T13|T14|T15|T16|T17|T18|T19|T20|T21|T39|T40|T41)\b")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_code_text(text: str) -> str:
    out = text
    for old, new in CODE_REWRITES:
        out = out.replace(old, new)
    return out


def sanitize_slurm_script(text: str) -> bytes:
    """Parameterize institutional cluster paths, strip local quota calls, and rewrite to clean paths."""
    lines = []
    for line in rewrite_code_text(text).replace("\r\n", "\n").splitlines():
        if line.strip().startswith("quota -s"):
            continue
        line = line.replace("BASE=/data/student_storage/acn_group1", 'BASE="${IOV_CLUSTER_BASE:-$PWD}"')
        line = line.replace('PY="$BASE/venvs/iov/bin/python"', 'PY="${IOV_PYTHON:-python3}"')
        line = line.replace('REPO="$BASE/iov"', 'REPO="${IOV_REPO:-$PWD}"')
        line = line.replace("acn_group1@<CLUSTER_LOGIN>", "<USER>@<CLUSTER_LOGIN>")
        line = line.replace("iov-t41-", "iov-")
        lines.append(line)
    return ("\n".join(lines) + "\n").encode("utf-8")


def sanitize_demo_readme(text: str) -> str:
    out = rewrite_code_text(text)
    out = out.replace("# Offline demo (T19)", "# Interactive Web Demo")
    out = out.replace("frozen T41 system", "frozen collaborative multi-agent system")
    out = out.replace("T13 freeze record", "pre-test freeze record")
    return out


def build_clean_freeze_manifest(stage_root: Path) -> None:
    """Create results/freeze/freeze_manifest.json with clean archive paths + original frozen SHA-256 audit."""
    orig = json.loads((ROOT / "artifacts/freeze/t13_freeze_manifest.json").read_text(encoding="utf-8"))
    old_to_new_path = {}
    for old_rel in orig["frozen_code_and_config_sha256"]:
        old_to_new_path[old_rel] = rewrite_code_text(old_rel)

    packaged_code_sha = {}
    for old_rel, new_rel in old_to_new_path.items():
        p = stage_root / new_rel
        if not p.is_file():
            raise FileNotFoundError(f"Expected packaged frozen file missing: {new_rel}")
        packaged_code_sha[new_rel] = sha256_file(p)

    seeds_clean = {}
    for seed_key, info in orig["seeds_frozen"].items():
        seeds_clean[seed_key] = {
            "freeze_record": rewrite_code_text(info["freeze_record"]),
            "frozen_candidate_manifest_sha256": info["frozen_candidate_manifest_sha256"],
            "selected_thresholds_relay_validation_sha256": info["selected_thresholds_relay_validation_sha256"],
            "validation_report_sha256": info["val_pass2_report_sha256"],
        }
        # Verify exact byte-for-byte identity of every seed's frozen model manifest, thresholds, and val report
        sdir = stage_root / "results/calibration" / seed_key
        assert sha256_file(sdir / "frozen_candidate_manifest.json") == info["frozen_candidate_manifest_sha256"]
        assert sha256_file(sdir / "validation/selected_thresholds_relay_validation.json") == info["selected_thresholds_relay_validation_sha256"]
        assert sha256_file(sdir / "validation/report_relay_validation.json") == info["val_pass2_report_sha256"]

    clean_manifest = {
        "schema": "pre_test_freeze_manifest_v1",
        "status": "frozen",
        "created_utc": orig["created_utc"],
        "primary_seed": orig["primary_seed"],
        "seeds": orig["seeds"],
        "allowed_splits": orig["allowed_splits"],
        "archive_outer_sha256_local": orig["archive_outer_sha256_local"],
        "partition_member_hashes_verified_against_audit": orig["partition_member_hashes_verified_against_audit"],
        "packaged_code_and_config_sha256": packaged_code_sha,
        "original_pre_packaging_freeze_sha256": orig["frozen_code_and_config_sha256"],
        "seeds_frozen": seeds_clean,
        "e5_equal_mean_prob_val_t_mal": orig["e5_equal_mean_prob_val_t_mal"],
        "execution_plan": {
            "relay_test": "all 3 frozen seeds (41, 42, 43) — E1, E3, E4, E5, E8",
            "easy_test": "primary seed 41 — E1, E3, E4, E8",
            "hard_stress_test": "primary seed 41 — E1, E3, E4, E8",
            "case_heldout_test": "primary seed 41 — E1, E3, E4, E8",
            "E2_paired_masking": "primary seed 41 on relay_test at 0%, 25%, 50% paired masking across 12 causal units",
            "verdicts": "Exact evaluation of primary (MA vs B2-Strong) and secondary (MA vs B3) 3-tier rules via scripts/score_ablations_verdicts.py",
        },
    }
    (stage_root / "results/freeze/freeze_manifest.json").write_text(
        json.dumps(clean_manifest, indent=1) + "\n", encoding="utf-8"
    )


def stage_clean_submission(stage_root: Path, include_report: bool = False) -> None:
    """Assemble the complete clean zero-T-naming submission directory in stage_root."""
    def write_bytes(rel: str, data: bytes) -> None:
        dest = stage_root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)

    def copy_file(src: Path, rel: str, *, transform=None) -> None:
        if not src.is_file():
            raise FileNotFoundError(f"Missing required source file: {src}")
        if transform is not None:
            txt = src.read_text(encoding="utf-8")
            write_bytes(rel, transform(txt).encode("utf-8"))
        else:
            write_bytes(rel, src.read_bytes())

    def copy_tree(src_root: Path, rel_root: str, *, exclude_names: set[str] | None = None, transform_exts: set[str] | None = None, file_renames: dict[str, str] | None = None) -> None:
        exclude_names = exclude_names or set()
        transform_exts = transform_exts or set()
        file_renames = file_renames or {}
        for p in sorted(src_root.rglob("*")):
            if not p.is_file():
                continue
            if "__pycache__" in p.parts or p.suffix == ".pyc" or p.name in exclude_names:
                continue
            rel_sub = p.relative_to(src_root).as_posix()
            for old_s, new_s in file_renames.items():
                rel_sub = rel_sub.replace(old_s, new_s)
            rel = f"{rel_root}/{rel_sub}"
            if p.suffix.lower() in transform_exts:
                copy_file(p, rel, transform=rewrite_code_text)
            else:
                copy_file(p, rel)

    # 1. Clean root documentation & lockfile
    copy_file(ROOT / "submission/README.md", "README.md")
    copy_file(ROOT / "submission/REPRODUCIBILITY.md", "REPRODUCIBILITY.md")
    copy_file(ROOT / "submission/DATA_CONTRACT.md", "DATA_CONTRACT.md")
    copy_file(ROOT / "submission/SPLIT_PROTOCOL.md", "SPLIT_PROTOCOL.md")
    copy_file(ROOT / "requirements.txt", "requirements.txt")

    # 2. Report directory
    report_pdf = ROOT / "paper/COSC630_Final_Report.pdf"
    if include_report and report_pdf.is_file():
        copy_file(report_pdf, "report/COSC630_Final_Report.pdf")
    else:
        write_bytes(
            "report/README.txt",
            b"Place the finalized COSC630_Final_Report.pdf in this directory (or rebuild with --include-report).\n",
        )

    # 3. Core package, demo, configs, prompts, examples, tests
    copy_tree(ROOT / "iov_diagnosis", "iov_diagnosis")
    copy_tree(ROOT / "demo", "demo", transform_exts={".py", ".js", ".html"})
    copy_file(ROOT / "demo/README.md", "demo/README.md", transform=sanitize_demo_readme)
    copy_tree(ROOT / "configs", "configs")
    copy_tree(ROOT / "prompts", "prompts")
    copy_file(ROOT / "submission/prompts_README.md", "prompts/README.md")
    copy_file(ROOT / "examples/synthetic_sample_cases.json", "examples/synthetic_sample_cases.json")
    copy_tree(
        ROOT / "tests",
        "tests",
        transform_exts={".py"},
        file_renames={"test_t41_pipeline.py": "test_pipeline.py"},
    )

    # 4. Clean renamed active scripts + clean generate_results.py + sanitized Slurm scripts
    for old_name, new_name in SCRIPT_RENAME_MAP.items():
        src = ROOT / "scripts" / old_name
        if new_name == "strong_rf_baseline.py":
            def _with_pickle_compat(txt: str) -> str:
                return (
                    rewrite_code_text(txt)
                    + "\nimport sys as _sys\n_sys.modules.setdefault('scripts.strong_rf_control', _sys.modules[__name__])\n"
                )
            copy_file(src, f"scripts/{new_name}", transform=_with_pickle_compat)
        else:
            copy_file(src, f"scripts/{new_name}", transform=rewrite_code_text)
    copy_file(ROOT / "submission/generate_results.py", "scripts/generate_results.py")
    for old_name, new_name in SLURM_RENAME_MAP.items():
        src = ROOT / "scripts" / old_name
        write_bytes(f"scripts/{new_name}", sanitize_slurm_script(src.read_text(encoding="utf-8")))

    # 5. Clean results/ tree (freeze, calibration, split_audit, sealed_test, ablations, reproducibility)
    copy_tree(
        ROOT / "artifacts/freeze",
        "results/freeze",
        exclude_names={"t13_freeze_manifest.json"},
    )
    copy_tree(
        ROOT / "artifacts/dev/t41_final_142_35",
        "results/calibration",
        file_renames={"val_pass2/": "validation/"},
    )
    copy_file(
        ROOT / "artifacts/split_study/relay_split_v1/materialization_audit.json",
        "results/split_audit/materialization_audit.json",
    )
    copy_tree(
        ROOT / "artifacts/test_frozen",
        "results/sealed_test",
        exclude_names={"slurm_job_1036.out"},
        file_renames={"t41_final_verdicts_e5_e8.json": "final_verdicts_e5_e8.json"},
    )
    copy_file(ROOT / "submission/e6_round2_debate_summary.json", "results/ablations/e6_round2_debate_summary.json")
    copy_file(ROOT / "submission/environment_and_hardware.json", "results/reproducibility/environment_and_hardware.json")

    # Build clean freeze_manifest.json (verifies all 9 seed freeze SHA-256 hashes!)
    build_clean_freeze_manifest(stage_root)

    # 6. Generate clean zero-T-naming tables (13 MD + 13 CSV), figures (5 PNG + 5 PDF), and worked traces!
    gen_cmd = [
        sys.executable,
        str(stage_root / "scripts/generate_results.py"),
        "--output-dir",
        str(stage_root / "results"),
        "--archive",
        str(ROOT / "artifacts/local/relay-data-v1/relay-split-v1.zip"),
        "--local-s41-dir",
        str(ROOT / "artifacts/local/t41_final_142_35/seed_41"),
    ]
    res = subprocess.run(gen_cmd, cwd=stage_root, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Clean results generation failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")


def audit_and_package(output_zip: Path, manifest_path: Path, include_report: bool = False) -> dict:
    with tempfile.TemporaryDirectory(prefix="iov_submission_stage_") as tmp_str:
        stage_root = Path(tmp_str) / TOP_DIR
        stage_root.mkdir(parents=True, exist_ok=True)
        stage_clean_submission(stage_root, include_report=include_report)

        files = sorted(p for p in stage_root.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc")
        secret_hits = []
        cluster_user_hits = []
        t_ticket_doc_hits = []
        t_ticket_filename_hits = []

        for p in files:
            rel = p.relative_to(stage_root).as_posix()
            low = rel.lower()
            for bad in FORBIDDEN_NAME_PATTERNS:
                if bad in low:
                    raise ValueError(f"Forbidden path leaked into submission archive: {rel}")
            if re.search(r"(?:^|/)(?:t13|t17|t18|t19|t41)[_.]", low):
                t_ticket_filename_hits.append(rel)

            if p.suffix.lower() in (".png", ".pdf", ".joblib", ".zip"):
                continue
            text = p.read_text(encoding="utf-8", errors="ignore")
            m_sec = SECRET_RE.findall(text)
            if m_sec:
                secret_hits.append({"file": rel, "matches": sorted(set(m_sec))})
            m_usr = CLUSTER_USER_RE.findall(text)
            if m_usr:
                is_frozen_report = rel.startswith(("results/calibration/", "results/sealed_test/")) and rel.endswith(".json")
                if not is_frozen_report:
                    cluster_user_hits.append({"file": rel, "matches": sorted(set(m_usr))})

            # Enforce zero T-ticket jargon in all user-facing docs, tables, worked_traces.md, and prompts/README.md
            is_user_doc = (
                rel in ("README.md", "REPRODUCIBILITY.md", "DATA_CONTRACT.md", "SPLIT_PROTOCOL.md", "prompts/README.md", "demo/README.md", "results/worked_traces.md")
                or rel.startswith("results/tables/")
            )
            if is_user_doc:
                mt = T_TICKET_RE.findall(text)
                if mt:
                    t_ticket_doc_hits.append({"file": rel, "matches": sorted(set(mt))})

        if t_ticket_filename_hits:
            raise ValueError(f"T-ticket filenames leaked into archive: {t_ticket_filename_hits}")
        if secret_hits:
            raise ValueError(f"Potential secret/IP found in archive: {secret_hits}")
        if cluster_user_hits:
            raise ValueError(f"Cluster username/path leaked into non-report files: {cluster_user_hits}")
        if t_ticket_doc_hits:
            raise ValueError(f"Internal T-ticket labels leaked into user-facing docs/tables: {t_ticket_doc_hits}")

        # Verify freeze_manifest packaged hashes match every archived file
        fm = json.loads((stage_root / "results/freeze/freeze_manifest.json").read_text(encoding="utf-8"))
        for rel, expected in fm["packaged_code_and_config_sha256"].items():
            actual = sha256_file(stage_root / rel)
            if actual != expected:
                raise ValueError(f"Packaged freeze hash mismatch for {rel}")

        # Write deterministic zip
        output_zip.parent.mkdir(parents=True, exist_ok=True)
        fixed_dt = (2026, 11, 27, 0, 0, 0)
        total_uncompressed = 0
        rel_list = []
        with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for p in files:
                rel = p.relative_to(stage_root).as_posix()
                rel_list.append(rel)
                data = p.read_bytes()
                total_uncompressed += len(data)
                zi = zipfile.ZipInfo(filename=f"{TOP_DIR}/{rel}", date_time=fixed_dt)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = 0o100755 << 16 if rel.endswith(".sh") else 0o100644 << 16
                zf.writestr(zi, data)

        zip_size = output_zip.stat().st_size
        zip_sha = sha256_file(output_zip)
        n_tables = len([r for r in rel_list if r.startswith("results/tables/") and r.endswith(".md")])
        n_figs = len([r for r in rel_list if r.startswith("results/figures/") and r.endswith(".png")])

        summary = {
            "schema": "submission_archive_manifest_v2",
            "built_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "archive_path": output_zip.relative_to(ROOT).as_posix() if output_zip.is_relative_to(ROOT) else str(output_zip),
            "archive_sha256": zip_sha,
            "archive_size_bytes": zip_size,
            "archive_size_mb": round(zip_size / (1024 * 1024), 3),
            "uncompressed_size_mb": round(total_uncompressed / (1024 * 1024), 3),
            "file_count": len(rel_list),
            "tables_count": n_tables,
            "figures_count": n_figs,
            "includes_report_pdf": "report/COSC630_Final_Report.pdf" in rel_list,
            "audits": {
                "restricted_dataset_excluded": True,
                "secrets_and_ips_found": 0,
                "cluster_user_refs_in_code_docs_scripts": 0,
                "t_ticket_filenames_found": 0,
                "t_ticket_labels_in_docs_and_tables": 0,
                "freeze_manifest_and_seed_hashes_verified": True,
            },
            "files": rel_list,
        }
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        return summary


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--output", type=Path, default=ROOT / "release/IoV_Forwarding_Diagnosis_Submission.zip")
    ap.add_argument("--manifest", type=Path, default=ROOT / "release/submission_manifest.json")
    ap.add_argument("--include-report", action="store_true", help="Bundle paper/COSC630_Final_Report.pdf into report/")
    args = ap.parse_args()

    summary = audit_and_package(args.output, args.manifest, include_report=args.include_report)
    print(f"Built clean standalone submission archive: {args.output}")
    print(f"  Files                 : {summary['file_count']} ({summary['tables_count']} tables, {summary['figures_count']} figures)")
    print(f"  Compressed size       : {summary['archive_size_mb']:.3f} MB ({summary['uncompressed_size_mb']:.3f} MB uncompressed)")
    print(f"  SHA-256               : {summary['archive_sha256']}")
    print(f"  Zero T-ticket docs    : PASS (0 filenames, 0 doc/table hits)")
    print(f"  Security & freeze OK  : PASS (0 secrets/IPs, all seed hashes verified)")
    print(f"  Report PDF included   : {summary['includes_report_pdf']}")
    print(f"  Manifest saved        : {args.manifest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
