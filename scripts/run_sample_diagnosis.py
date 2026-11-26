"""Run a self-contained CPU sample diagnosis trace (no GPU or restricted dataset required).

By default, loads clearly badged synthetic IoV windows from examples/synthetic_sample_cases.json,
projects them through the real 18-path observable-only allowlist (configs/evidence_contract.json),
executes all four role-isolated evidence tools (link, congestion, mobility, witness), renders the
isolated specialist cards and CITABLE_EXACT tables, verifies exact 1e-6 provenance citations (plus
a deliberate +0.01 tamper-rejection check), runs the B1 watchdog threshold rule and MockLedger
accountability event, and saves a complete machine-readable trace JSON containing all recommended
traceability fields (case_id, predicted_diagnosis, confidence_or_uncertainty, evidence_references,
brief_justification, agent_disagreement, execution_status, runtime_s).

Modes:
  1. Offline synthetic sample diagnosis (default; zero course data needed):
       python scripts/run_sample_diagnosis.py --output artifacts/local/sample_diagnosis_output.json

  2. Real course-archive case inspection (when relay-split-v1.zip is placed locally):
       python scripts/run_sample_diagnosis.py --archive artifacts/local/relay-data-v1/relay-split-v1.zip \
           --split relay_test --case-id MEDIUM_03328 --output artifacts/local/sample_medium_03328.json

  3. Build a 100% synthetic interactive demo bundle (lets reviewers launch demo/ with zero course data):
       python scripts/run_sample_diagnosis.py --make-demo-bundle artifacts/local/demo_bundle/synthetic_quickstart
       python scripts/run_demo.py --bundle artifacts/local/demo_bundle/synthetic_quickstart/bundle \
           --archive artifacts/local/demo_bundle/synthetic_quickstart/synthetic_archive.zip
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from iov_diagnosis.data import load_case, parse_case  # noqa: E402
from iov_diagnosis.evidence import EVIDENCE_TOOLS, ROLES  # noqa: E402
from iov_diagnosis.ledger import MockLedger  # noqa: E402
from iov_diagnosis.threshold import predict_threshold  # noqa: E402
from scripts.t41_views import (  # noqa: E402
    build_specialist_messages,
    own_view_citations_target,
    verify_provenance_citations,
)

CONTRACT_PATH = ROOT / "configs/evidence_contract.json"
DEFAULT_SYNTHETIC = ROOT / "examples/synthetic_sample_cases.json"
DEFAULT_B1_CUTOFF = 0.73  # Validation-selected B1 threshold (FAR <= 0.05)


def _deterministic_role_signal(role: str, view: dict) -> str:
    """Summarize observable-only coverage/evidence availability for CPU-only trace inspection."""
    cov = float(view["coverage"]["fraction"])
    if view["status"] != "available" or cov < 0.5:
        return "insufficient_evidence"
    obs = {item["reference"]: item for item in view.get("observations", [])}
    sf = view.get("loss_summary", {}).get("observed_shortfall_fraction", {}).get("value")
    if sf is None:
        return "insufficient_evidence"
    if role == "link":
        up = obs.get("raw_sources.node_or_neighbor_query.reported_link_quality_window.upstream_to_monitored_rssi_dbm_samples", {})
        dn = obs.get("raw_sources.node_or_neighbor_query.reported_link_quality_window.monitored_to_downstream_rssi_dbm_samples", {})
        means = [x.get("summary", {}).get("mean") for x in (up, dn) if isinstance(x.get("summary"), dict)]
        means = [m for m in means if m is not None]
        if means and min(means) <= -79.2:
            return "benign_link_signal"
        return "no_link_degradation_observed"
    if role == "congestion":
        q = obs.get("raw_sources.node_or_neighbor_query.monitored_node_report.queue_occupancy_percent_samples", {})
        d = obs.get("raw_sources.watchdog_direct_observation.avg_forwarding_delay_ms", {})
        qm = (q.get("summary") or {}).get("mean")
        dv = d.get("value")
        if (qm is not None and qm >= 75.0) or (dv is not None and dv >= 80.0):
            return "benign_congestion_signal"
        return "no_congestion_observed"
    if role == "mobility":
        rc = obs.get("raw_sources.watchdog_direct_observation.observed_route_change_count", {}).get("value")
        if rc is not None and rc >= 4:
            return "elevated_mobility_churn"
        return "stable_mobility"
    # witness
    if sf > DEFAULT_B1_CUTOFF:
        return "high_shortfall_above_b1_cutoff"
    if sf >= 0.35:
        return "moderate_shortfall_requires_benign_check"
    return "low_shortfall_normal"


def diagnose_case_trace(case, *, synthetic: bool, relay_id: str | None = None, b1_cutoff: float = DEFAULT_B1_CUTOFF) -> dict:
    """Execute the observable evidence pipeline, 1e-6 provenance verifier, B1 rule, and MockLedger."""
    t0 = time.perf_counter()
    tool_actions = []
    role_traces = {}
    role_signals = {}
    evidence_references = []
    min_cov = 1.0

    for role in ROLES:
        view, messages = build_specialist_messages(case, role)
        cites = own_view_citations_target(view, role)
        clean_check = verify_provenance_citations(view, cites, tol=1e-6) if cites else {
            "passed": 0, "total": 0, "all_valid": True, "note": "no_numeric_citations_available"
        }
        tamper_rejected = None
        if cites:
            tampered = [dict(cites[0], value=round(float(cites[0]["value"]) + 0.01, 6)), *cites[1:]]
            tamper_res = verify_provenance_citations(view, tampered, tol=1e-6)
            tamper_rejected = not tamper_res["all_valid"]

        cov_frac = float(view["coverage"]["fraction"])
        min_cov = min(min_cov, cov_frac)
        sig = _deterministic_role_signal(role, view)
        role_signals[role] = sig
        for c in cites:
            evidence_references.append({"role": role, "field": c["field"], "value": c["value"]})

        tool_actions.append({
            "agent_role": role,
            "tool": f"inspect_{role}",
            "status": view["status"],
            "coverage": cov_frac,
            "present_fields": view["coverage"]["present"],
            "expected_fields": view["coverage"]["expected"],
            "verified_citations_1e6": f"{clean_check['passed']}/{clean_check['total']}",
        })
        role_traces[role] = {
            "view_status": view["status"],
            "coverage": view["coverage"],
            "deterministic_signal": sig,
            "prompt_chars": len(messages[0]["content"]) + len(messages[1]["content"]),
            "citable_exact_count": len(cites),
            "sample_citations": cites,
            "provenance_check_1e6": clean_check,
            "tamper_plus_0p01_rejected": tamper_rejected,
            "user_card_preview": messages[1]["content"],
        }

    b1 = predict_threshold(case, b1_cutoff)
    if case.status == "invalid_input":
        pred_diag = None
        exec_status = "invalid_input"
        justification = f"Input validation rejected case: {case.error}"
    elif min_cov < 0.5:
        pred_diag = "insufficient_evidence"
        exec_status = "completed"
        justification = (
            "At least one specialist view had <50% observable coverage "
            f"(min coverage {min_cov:.0%}); abstaining to avoid unsupported accusation."
        )
    else:
        pred_diag = b1["diagnosis"]
        exec_status = b1["execution_status"]
        sf = b1.get("score")
        sf_txt = f"{sf:.1%}" if isinstance(sf, (int, float)) else "n/a"
        justification = (
            f"CPU quickstart trace (B1 watchdog cutoff {b1_cutoff:.2f}, observed shortfall {sf_txt}); "
            f"role signals: link={role_signals['link']}, congestion={role_signals['congestion']}, "
            f"mobility={role_signals['mobility']}, witness={role_signals['witness']}. "
            "Full neural multi-agent verdicts are saved under results/sealed_test/ and results/worked_traces.md."
        )

    benign_flags = [r for r in ("link", "congestion") if role_signals[r].startswith("benign_")]
    insuff_roles = [r for r, s in role_signals.items() if s == "insufficient_evidence"]
    disagreement = {
        "has_disagreement": bool(
            (role_signals["witness"] in ("high_shortfall_above_b1_cutoff", "moderate_shortfall_requires_benign_check") and benign_flags)
            or (insuff_roles and len(insuff_roles) < len(ROLES))
        ),
        "role_signals": role_signals,
        "benign_explanations_observed": benign_flags,
        "low_coverage_roles": insuff_roles,
    }

    ledger = MockLedger(reputation_penalty=0.1)
    ledger_event = ledger.apply(
        event_id=case.case_id,
        relay_id=relay_id or case.case_id or "UNKNOWN_RELAY",
        diagnosis=pred_diag,
        reward=1.0,
        execution_status=exec_status,
    )
    runtime_s = round(time.perf_counter() - t0, 6)
    return {
        "case_id": case.case_id,
        "split": case.split,
        "synthetic": synthetic,
        "input_status": case.status,
        "predicted_diagnosis": pred_diag,
        "confidence_or_uncertainty": {
            "method": "cpu_quickstart_coverage_and_b1_shortfall",
            "min_role_coverage": round(min_cov, 4),
            "observed_shortfall": b1.get("score"),
            "is_calibrated_probability": False,
            "note": "Observed shortfall and coverage are uncalibrated operational indicators; full multi-agent logistic arbiter posteriors (fitted on Cal_R) are recorded in results/sealed_test/.",
        },
        "evidence_references": evidence_references,
        "brief_justification": justification,
        "agent_disagreement": disagreement,
        "execution_status": exec_status,
        "runtime_s": runtime_s,
        "agent_and_tool_actions": tool_actions,
        "role_traces": role_traces,
        "b1_threshold_baseline": {
            "cutoff": b1_cutoff,
            "diagnosis": b1["diagnosis"],
            "execution_status": b1["execution_status"],
            "observed_shortfall": b1.get("score"),
        },
        "mock_ledger_event": ledger_event,
    }


def make_synthetic_demo_bundle(out_dir: Path, synthetic_path: Path = DEFAULT_SYNTHETIC) -> Path:
    """Create a 100% synthetic demo archive + replay bundle with zero restricted course data."""
    from scripts.demo_make_dev_bundle import build as build_dev_bundle

    out_dir = Path(out_dir)
    if out_dir.exists() and any(out_dir.iterdir()):
        raise FileExistsError(f"Output directory {out_dir} is not empty; choose a fresh path.")
    out_dir.mkdir(parents=True, exist_ok=True)

    raw = json.loads(synthetic_path.read_text(encoding="utf-8"))
    base_cases = raw["cases"]
    rows = []
    for rep in range(3):
        for idx, item in enumerate(base_cases):
            row = json.loads(json.dumps(item))
            row["sample_id"] = f"{item['sample_id']}_R{rep + 1}"
            payload = json.loads(row["messages"][0]["content"])
            payload["monitored_node"] = f"SYNTH_R{rep * 6 + idx + 1:02d}"
            row["messages"][0]["content"] = json.dumps(payload)
            rows.append(json.dumps(row))

    archive_path = out_dir / "synthetic_archive.zip"
    bundle_dir = out_dir / "bundle"
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Monitoring-Dataset/relay_validation_sft.jsonl", "\n".join(rows) + "\n")

    build_dev_bundle("relay_validation", archive_path, bundle_dir, n_limit=len(rows), seed=41)
    return out_dir


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--synthetic-file", type=Path, default=DEFAULT_SYNTHETIC)
    ap.add_argument("--archive", type=Path, default=None, help="Optional real course archive path")
    ap.add_argument("--split", default="relay_test", help="Partition when using --archive")
    ap.add_argument("--case-id", default=None, help="Specific case_id to diagnose (default: all synthetic cases)")
    ap.add_argument("--output", type=Path, default=ROOT / "artifacts/local/sample_diagnosis_output.json")
    ap.add_argument("--make-demo-bundle", type=Path, default=None,
                    help="Build a 100%% synthetic demo bundle + archive in this fresh directory")
    args = ap.parse_args()

    if args.make_demo_bundle is not None:
        out = make_synthetic_demo_bundle(args.make_demo_bundle, args.synthetic_file)
        print(f"SYNTHETIC demo bundle ready at: {out}")
        print("Launch interactive web demo with:")
        print(f"  python scripts/run_demo.py --bundle {out / 'bundle'} --archive {out / 'synthetic_archive.zip'}")
        return 0

    contract = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    results = []
    if args.archive is not None:
        if not args.case_id:
            ap.error("--case-id is required when --archive is supplied")
        case = load_case(args.archive, args.split, args.case_id)
        results.append(diagnose_case_trace(case, synthetic=False))
    else:
        payload = json.loads(args.synthetic_file.read_text(encoding="utf-8"))
        for idx, row in enumerate(payload["cases"], start=1):
            if args.case_id and row["sample_id"] != args.case_id:
                continue
            case = parse_case(row, "synthetic_sample", idx, contract)
            results.append(diagnose_case_trace(case, synthetic=True))
        if not results:
            raise ValueError(f"Case ID {args.case_id!r} not found in {args.synthetic_file}")

    report = {
        "schema": "iov_sample_diagnosis_trace_v1",
        "recorded_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mode": "real_archive" if args.archive is not None else "synthetic_quickstart",
        "note": "Real multi-agent neural verdicts require the frozen Qwen/Qwen3.5-9B LoRA adapters on GPU; "
                "all sealed test predictions, E4 citation traces, and worked traces are saved under results/.",
        "n_cases": len(results),
        "cases": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(f"Sample diagnosis complete ({len(results)} case(s)) -> {args.output}")
    for r in results:
        cites_ok = sum(1 for rt in r["role_traces"].values() if rt["provenance_check_1e6"]["all_valid"])
        tamper_ok = all(rt["tamper_plus_0p01_rejected"] in (True, None) for rt in r["role_traces"].values())
        cov = ", ".join(f"{a['agent_role']}={a['coverage']:.0%}" for a in r["agent_and_tool_actions"])
        print(
            f"  {r['case_id']:<20} status={r['input_status']:<7} "
            f"diag={str(r['predicted_diagnosis']):<21} "
            f"disagree={str(r['agent_disagreement']['has_disagreement']):<5} "
            f"1e-6_roles={cites_ok}/4 tamper_guard={tamper_ok} "
            f"cov=[{cov}] ({r['runtime_s']*1000:.1f} ms)"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
