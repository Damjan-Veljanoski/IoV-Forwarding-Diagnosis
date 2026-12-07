"""Replay engine for the offline demo.

What is replayed: the LLM forward passes (specialist / single-agent probabilities and the E4
generated text) and the random-forest and B1 decisions, all read from a hash-verified bundle.

What runs live on the CPU, every request: evidence projection and role isolation, the exact
specialist input cards, the 1e-6 citation verifier, the logistic arbiters (recomputed in numpy
from the exported parameters and checked against the frozen output), the E3 / E5 ablations,
E2 masking of the evidence, scenario tags and the simulated ledger.

Labels are read on the scoring side from the archive and returned separately, so the
interface can reveal them only after the verdict is shown.
"""

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import random

import numpy as np

from iov_diagnosis.data import TRAIN_SPLIT, VALIDATION_SPLIT, ROOT, iter_cases
from iov_diagnosis.evidence import EVIDENCE_TOOLS, ROLES
from iov_diagnosis.ledger import MockLedger
from scripts.t41_e2_masking import UNIT_NAMES, mask_case
from scripts.t41_e5_e8_verdict import assign_scenarios_s1_s6, e5_predictions_from_role_probs
from scripts.t41_eval_split import (
    apply_far_threshold_int,
    load_scoring_metadata_for_split,
    p6_to_p3,
    sha256_file,
    stack_prob_logprob,
    verify_test_freeze_guard,
)
from scripts.t41_views import (
    CLASS_CODES,
    build_single_agent_messages,
    build_specialist_messages,
    render_role_card,
    verify_multi_view_citations,
    verify_provenance_citations,
)

CLASSES3 = ("benign", "insufficient_evidence", "malicious")
CLS_TO_INT = {c: i for i, c in enumerate(CLASSES3)}
CODE_NAMES = {
    "N": "Normal forwarding",
    "L": "Link degradation",
    "C": "Congestion",
    "B": "Blackhole",
    "S": "Selective forwarding",
    "U": "Uncertain",
}
SYSTEM_NAMES = {
    "T41_MA_R1": "Multi-agent (4 specialists + arbiter)",
    "T41_B3_recalibrated": "Single agent (B3)",
    "T41_B3_raw": "Single agent, uncalibrated",
    "B2_RF_strong_142": "Strong random forest",
    "B2_RF_summary_matched_142": "Summary-feature forest",
    "B2_RF_142": "Random forest (B2)",
    "B1_threshold": "Threshold rule (B1)",
}
LEDGER_SYSTEMS = ("T41_MA_R1", "T41_B3_recalibrated", "B2_RF_strong_142", "B2_RF_142", "B1_threshold")
COMPARATORS = ("B2_RF_strong_142", "T41_B3_recalibrated")
REWARD_PER_WINDOW = 1.0
LEDGER_PENALTY = 0.1
HONEST_DEGRADATION = ("honest_link_degradation", "honest_congestion_full_queue")

DEFAULT_RULES = ROOT / "configs/demo_case_rules.json"
DEFAULT_SCENARIOS = ROOT / "configs/scenarios_s1_s6.json"
DEFAULT_FREEZE_MANIFEST = ROOT / "artifacts/freeze/t13_freeze_manifest.json"


# ----------------------------------------------------------------------------- arbiter maths
def logistic_p3(params, X):
    """StandardScaler + multinomial LogisticRegression, from exported parameters."""
    X = np.atleast_2d(np.asarray(X, dtype=np.float64))
    z = (X - np.asarray(params["scaler_mean"])) / np.asarray(params["scaler_scale"])
    logits = z @ np.asarray(params["coef"]).T + np.asarray(params["intercept"])
    logits -= logits.max(axis=1, keepdims=True)
    e = np.exp(logits)
    return e / e.sum(axis=1, keepdims=True)


def _probs_table(prob_maps, case_ids, tasks):
    """Shape the bundle's probabilities the way stack_prob_logprob expects them."""
    return {t: {c: {"probs": prob_maps[t][c]} for c in case_ids} for t in tasks}


def _verdict(p3, t_mal):
    return int(apply_far_threshold_int(np.atleast_2d(p3), float(t_mal))[0])


# ----------------------------------------------------------------------------- display helpers
SHORT_NAMES = {
    "window.duration_s": "Window duration",
    "raw_sources.watchdog_direct_observation.packets_overheard_received": "Watchdog: packets received by relay",
    "raw_sources.watchdog_direct_observation.packets_overheard_forwarded": "Watchdog: packets forwarded by relay",
    "raw_sources.watchdog_direct_observation.avg_forwarding_delay_ms": "Watchdog: forwarding delay",
    "raw_sources.watchdog_direct_observation.observed_route_change_count": "Watchdog: route changes",
    "raw_sources.watchdog_direct_observation.watchdog_measured_rssi_from_node_dbm_samples": "Watchdog: RSSI from relay",
    "raw_sources.node_or_neighbor_query.monitored_node_report.queue_occupancy_percent_samples": "Relay self-report: queue occupancy",
    "raw_sources.node_or_neighbor_query.monitored_node_report.queue_drop_percent": "Relay self-report: queue drops",
    "raw_sources.node_or_neighbor_query.reported_link_quality_window.upstream_to_monitored_rssi_dbm_samples": "Reported: upstream RSSI",
    "raw_sources.node_or_neighbor_query.reported_link_quality_window.monitored_to_downstream_rssi_dbm_samples": "Reported: downstream RSSI",
    "raw_sources.protocol_message.advertised_mobility_window.speed_samples_mps": "Advertised: speed",
    "raw_sources.protocol_message.advertised_mobility_window.heading_samples_deg": "Advertised: heading",
    "raw_sources.other_watchdog_query.upstream_sent_counter": "Queried counter: upstream sent",
    "raw_sources.other_watchdog_query.downstream_received_counter": "Queried counter: downstream received",
}


SUMMARY_NAMES = {
    "mean": "mean",
    "observed_total_heading_change_deg": "total change",
    "circular_mean_deg": "circular mean",
}


def short_name(reference):
    if "#" in reference:
        base, key = reference.split("#", 1)
        return f"{short_name(base)} ({SUMMARY_NAMES.get(key, key.replace('_', ' '))})"
    if reference.endswith("observed_shortfall_fraction") and "watchdog_reports[" not in reference:
        return "Watchdog: observed shortfall"
    if reference in SHORT_NAMES:
        return SHORT_NAMES[reference]
    if "watchdog_reports[" in reference:
        slot = reference.split("watchdog_reports[", 1)[1].split("]", 1)[0]
        field = reference.rsplit(".", 1)[1].replace("_", " ")
        return f"Neighbor report {slot or '(all)'}: {field}"
    return reference.rsplit(".", 1)[-1].replace("_", " ")


def _field_rows(view):
    rows = []
    for item in view["observations"]:
        ref = item["reference"]
        value = item.get("value")
        if isinstance(value, list):
            summary = item.get("summary", {})
            shown = summary.get("mean")
            detail = f"{summary.get('valid_count', len(value))} samples"
        else:
            shown, detail = value, None
        rows.append({
            "reference": ref,
            "name": short_name(ref),
            "provenance": item.get("provenance"),
            "unit": item.get("unit"),
            "status": item["status"],
            "value": shown if isinstance(shown, (int, float)) and not isinstance(shown, bool) else None,
            "detail": detail,
            "monitor": item.get("monitor"),
        })
    return rows


def _parse_generation(raw_text):
    lines = (raw_text or "").strip().splitlines()
    first = lines[0].strip() if lines else ""
    citations, rationale, valid_json = [], None, False
    if len(lines) >= 2:
        try:
            obj = json.loads("\n".join(lines[1:]))
            citations = obj.get("citations", []) if isinstance(obj, dict) else []
            rationale = obj.get("rationale") if isinstance(obj, dict) else None
            valid_json = True
        except ValueError:
            pass
    return first, citations, rationale, valid_json


# ----------------------------------------------------------------------------- engine
class DemoEngine:
    def __init__(self, bundle, archive, frozen_manifest_path=None, freeze_record_path=None,
                 rules_path=DEFAULT_RULES, scenarios_path=DEFAULT_SCENARIOS,
                 freeze_manifest_path=DEFAULT_FREEZE_MANIFEST):
        self.bundle = bundle
        self.archive = Path(archive)
        self.split = bundle.split

        if not bundle.synthetic:
            if frozen_manifest_path is None:
                raise ValueError("A real bundle requires --frozen-manifest")
            actual = sha256_file(frozen_manifest_path)
            if actual != bundle.manifest["frozen_candidate_manifest_sha256"]:
                raise ValueError("Bundle was exported from a different frozen candidate manifest")
            # Same rule as the evaluation scripts: no test split without the T13 freeze record.
            verify_test_freeze_guard(self.split, freeze_record_path, frozen_manifest_path)
        elif self.split not in (TRAIN_SPLIT, VALIDATION_SPLIT):
            raise ValueError("Synthetic development bundles may only use relay_train or relay_validation")

        self.rules = json.loads(Path(rules_path).read_text(encoding="utf-8"))
        self.scenario_cfg = json.loads(Path(scenarios_path).read_text(encoding="utf-8"))
        self.freeze_info = None
        if Path(freeze_manifest_path).exists():
            fm = json.loads(Path(freeze_manifest_path).read_text(encoding="utf-8"))
            self.freeze_info = {"status": fm.get("status"), "git_commit": fm.get("git_commit"),
                                "created_utc": fm.get("created_utc")}

        wanted = set(bundle.case_ids)
        self.cases = {c.case_id: c for c in iter_cases(self.archive, self.split) if c.case_id in wanted}
        missing = wanted - set(self.cases)
        if missing:
            raise ValueError(f"{len(missing)} bundle windows are not in the archive split {self.split}")
        self.order = [cid for cid in bundle.case_ids]  # archive order, as exported

        # Scoring side: labels and relay ids, kept apart from everything above.
        truth, relays = load_scoring_metadata_for_split(self.archive, self.split)
        self.truth = {cid: truth[cid] for cid in self.order}
        self.relays = {cid: relays[cid] for cid in self.order}
        self.y = {cid: CLS_TO_INT[self.truth[cid]["diagnosis"]] for cid in self.order}
        self.scenarios = {cid: assign_scenarios_s1_s6(self.cases[cid], self.truth[cid]["detailed_label"], self.scenario_cfg)
                          for cid in self.order}
        self.e4 = set(bundle.e4_case_ids)
        self.e4_order = [cid for cid in self.order if cid in self.e4]

        self.thr = bundle.thresholds["systems"]
        self.reproduction = self._check_reproduction()
        self._citation_cache = {}

    # ------------------------------------------------------------------ live arbiters
    def arbiter_p3(self, name, case_ids, mask=0):
        params = self.bundle.arbiters[name]
        tasks = tuple(params["tasks"])
        table = _probs_table(self.bundle.probs[mask], case_ids, tasks)
        return logistic_p3(params, stack_prob_logprob(table, case_ids, tasks))

    def _check_reproduction(self):
        """Recompute every arbiter for every window and compare with the frozen output."""
        report = {}
        pairs = [("T41_MA_R1", "T41_MA_R1_arbiter"), ("T41_B3_recalibrated", "T41_B3_recalibrator")]
        pairs += [(f"E3_drop_{r}", f"E3_drop_{r}_arbiter") for r in ROLES]
        for mask in self.bundle.masks:
            outs = self.bundle.outputs[mask]
            for system, arbiter in pairs:
                live = self.arbiter_p3(arbiter, self.order, mask)
                frozen = np.array([outs[c]["p3"][system] for c in self.order])
                live_pred = apply_far_threshold_int(live, float(self.thr[system]["t_mal"]))
                frozen_pred = np.array([outs[c]["pred"][system] for c in self.order])
                report[f"{system}@mask{mask}"] = {
                    "max_abs_dp": float(np.max(np.abs(live - frozen))),
                    "decision_mismatches": int((live_pred != frozen_pred).sum()),
                    "windows": len(self.order),
                }
        worst = max(v["max_abs_dp"] for v in report.values())
        mismatches = sum(v["decision_mismatches"] for v in report.values())
        return {"ok": mismatches == 0 and worst < 1e-5, "max_abs_dp": worst, "decision_mismatches": mismatches,
                "by_system": report}

    # ------------------------------------------------------------------ status
    def status(self):
        m = self.bundle.manifest
        return {
            "split": self.split,
            "seed": self.bundle.seed,
            "synthetic": self.bundle.synthetic,
            "n_windows": len(self.order),
            "n_relays": len(set(self.relays.values())),
            "masks": self.bundle.masks,
            "e4_windows": len(self.e4_order),
            "bundle_verified": True,
            "bundle_created_utc": m.get("created_utc"),
            "bundle_git_commit": m.get("git_commit"),
            "frozen_candidate_manifest_sha256": m.get("frozen_candidate_manifest_sha256"),
            "freeze": self.freeze_info,
            "rules_status": self.rules.get("status"),
            "rules_target_split": self.rules.get("target_split"),
            "reproduction": {k: v for k, v in self.reproduction.items() if k != "by_system"},
            "reproduction_detail": self.reproduction["by_system"],
            "thresholds": {k: self.thr[k]["t_mal"] for k in self.thr},
            "b1_cutoff": self.bundle.thresholds.get("B1_threshold_cutoff"),
            "system_names": SYSTEM_NAMES,
            "ledger_systems": list(LEDGER_SYSTEMS),
            "units": list(UNIT_NAMES),
            "scenario_thresholds": self.scenario_cfg.get("thresholds", {}),
        }

    # ------------------------------------------------------------------ citations
    def citation_check(self, cid, task):
        """Live 1e-6 verification of the saved E4 generation for one task, or None if not sampled."""
        key = (cid, task)
        if key in self._citation_cache:
            return self._citation_cache[key]
        rec = self.bundle.generations.get(task, {}).get(cid)
        if rec is None:
            self._citation_cache[key] = None
            return None
        first, citations, rationale, valid_json = _parse_generation(rec.get("raw_text"))
        case = self.cases[cid]
        if task == "single_agent":
            views = {r: EVIDENCE_TOOLS[r](case) for r in ROLES}
            per = [verify_multi_view_citations(views, [c], tol=1e-6)["all_valid"] if isinstance(c, dict) else False
                   for c in citations]
        else:
            view = EVIDENCE_TOOLS[task](case)
            per = [verify_provenance_citations(view, [c], tol=1e-6)["all_valid"] if isinstance(c, dict) else False
                   for c in citations]
        all_ok = bool(valid_json and citations and all(per))
        result = {
            "sampled": True,
            "first_line": first,
            "valid_json": valid_json,
            "truncated": bool(rec.get("truncated")),
            "citations": [
                {"field": c.get("field") if isinstance(c, dict) else None,
                 "name": short_name(c.get("field", "")) if isinstance(c, dict) else None,
                 "value": c.get("value") if isinstance(c, dict) else None,
                 "verified": ok}
                for c, ok in zip(citations, per)
            ],
            "all_verified": all_ok,
            "stored_flag": bool(rec.get("all_citations_verified_1e6")),
            "template_text": rationale,
        }
        self._citation_cache[key] = result
        return result

    def all_four_verified(self, cid):
        checks = [self.citation_check(cid, r) for r in ROLES]
        return all(c is not None and c["all_verified"] for c in checks)

    def verify_custom(self, cid, task, citations):
        """Tamper test: verify user-edited citations against the live evidence view."""
        case = self.cases[cid]
        out = []
        for c in citations:
            if task == "single_agent":
                views = {r: EVIDENCE_TOOLS[r](case) for r in ROLES}
                ok = verify_multi_view_citations(views, [c], tol=1e-6)["all_valid"]
            else:
                ok = verify_provenance_citations(EVIDENCE_TOOLS[task](case), [c], tol=1e-6)["all_valid"]
            field = c.get("field")
            out.append({"field": field, "name": short_name(field) if isinstance(field, str) else None,
                        "value": c.get("value"), "verified": bool(ok)})
        return {"citations": out, "all_verified": bool(out) and all(x["verified"] for x in out)}

    # ------------------------------------------------------------------ model input / output
    def model_io(self, case, cid, task, mask):
        """The exact messages the model received for this window, and what it produced.

        The messages are rebuilt with the same builders the evaluation used (scripts/t41_views.py);
        evaluation then wrapped them in the model's chat template. The generated text exists only
        for the E4 sample at full evidence; the class probabilities exist for every window."""
        if task == "single_agent":
            _, msgs = build_single_agent_messages(case)
        else:
            _, msgs = build_specialist_messages(case, task)
        system, user = msgs[0]["content"], msgs[1]["content"]
        rec = self.bundle.generations.get(task, {}).get(cid) if mask == 0 else None
        gen = None
        if rec is not None:
            first, _, _, valid_json = _parse_generation(rec.get("raw_text"))
            gen = {"raw_text": rec.get("raw_text", ""), "first_line": first, "valid_json": valid_json,
                   "truncated": bool(rec.get("truncated")), "completion_tokens": rec.get("completion_tokens")}
        return {
            "system": system,
            "user": user,
            "user_lines": sum(1 for line in user.splitlines() if line.strip()),
            "prompt_tokens": self.bundle.prompt_tokens.get(mask, {}).get(task, {}).get(cid),
            "templated": self.bundle.templated.get(task, {}).get(cid) if mask == 0 else None,
            "class_probs": dict(self.bundle.probs[mask][task][cid]),
            "generation": gen,
        }

    # ------------------------------------------------------------------ one window
    def case_detail(self, cid, mask=0, drop=None, arbiter="learned"):
        if cid not in self.cases:
            raise KeyError(cid)
        if mask not in self.bundle.masks:
            raise ValueError(f"Mask level {mask}% is not in this bundle (available: {self.bundle.masks})")
        if drop is not None and drop not in ROLES:
            raise ValueError(f"Unknown role {drop!r}")
        case, masked_units = mask_case(self.cases[cid], mask)
        probs = self.bundle.probs[mask]
        outs = self.bundle.outputs[mask][cid]

        views = {r: EVIDENCE_TOOLS[r](case) for r in ROLES}
        refs_by_role = {r: {item["reference"] for item in views[r]["observations"]} for r in ROLES}
        roles = []
        for r in ROLES:
            p6 = probs[r][cid]
            p3 = p6_to_p3(np.array([[p6[k] for k in CLASS_CODES]]))[0]
            others = set().union(*(refs_by_role[o] for o in ROLES if o != r)) - refs_by_role[r]
            _, card = render_role_card(case, r)
            roles.append({
                "role": r,
                "status": views[r]["status"],
                "coverage": views[r]["coverage"],
                "fields": _field_rows(views[r]),
                "hidden_fields": sorted(short_name(x) for x in others),
                "card_text": card,
                "p6": {k: p6[k] for k in CLASS_CODES},
                "p3": [float(x) for x in p3],
                "top_code": max(CLASS_CODES, key=lambda k: p6[k]),
                "citations": self.citation_check(cid, r) if mask == 0 else None,
                "dropped": drop == r,
                "io": self.model_io(case, cid, r, mask),
            })

        # Arbiter: learned (optionally with a role removed) or an E5 rule.
        if drop is not None:
            name, arb = f"E3_drop_{drop}", f"E3_drop_{drop}_arbiter"
        else:
            name, arb = "T41_MA_R1", "T41_MA_R1_arbiter"
        p3_live = self.arbiter_p3(arb, [cid], mask)[0]
        t_mal = float(self.thr[name]["t_mal"])
        learned_pred = _verdict(p3_live, t_mal)
        e5 = None
        if self.bundle.e5_thresholds is not None:
            table = _probs_table(probs, [cid], ROLES)
            preds = e5_predictions_from_role_probs(table, [cid], float(self.bundle.e5_thresholds["t_mal"]))
            e5 = {
                "equal_mean": int(preds["E5_equal_mean_prob_far_cal"][0]),
                "majority_vote": int(preds["E5_majority_vote"][0]),
                "asymmetric_veto": int(preds["E5_asymmetric_veto"][0]),
                "equal_mean_t_mal": float(self.bundle.e5_thresholds["t_mal"]),
            }
        if arbiter == "learned" or e5 is None:
            final = learned_pred
        else:
            final = e5[arbiter]

        b3_p3 = self.arbiter_p3("T41_B3_recalibrator", [cid], mask)[0]
        single = {
            "p6": dict(probs["single_agent"][cid]),
            "p3_recalibrated": [float(x) for x in b3_p3],
            "t_mal": float(self.thr["T41_B3_recalibrated"]["t_mal"]),
            "pred": _verdict(b3_p3, self.thr["T41_B3_recalibrated"]["t_mal"]),
            "citations": self.citation_check(cid, "single_agent") if mask == 0 else None,
            "io": self.model_io(case, cid, "single_agent", mask),
        }

        baselines = {s: int(outs["pred"][s]) for s in outs["pred"] if not s.startswith("E3_")}
        baselines["T41_MA_R1"] = learned_pred if drop is None else int(outs["pred"]["T41_MA_R1"])
        ledger = {}
        for s in LEDGER_SYSTEMS:
            pred = final if s == "T41_MA_R1" else baselines[s]
            book = MockLedger(reputation_penalty=LEDGER_PENALTY)
            ev = book.apply(f"{cid}:{s}", self.relays[cid], CLASSES3[pred], REWARD_PER_WINDOW)
            ledger[s] = {"verdict": CLASSES3[pred], "reputation_loss": float(ev["reputation_loss"]),
                         "payment_withheld": float(ev["payment_withheld"]),
                         "payment_earned": float(ev["payment_earned"]), "rediagnose": ev["rediagnose"]}

        return {
            "case_id": cid,
            "relay": self.relays[cid],
            "split": self.split,
            "mask": mask,
            "masked_units": list(masked_units),
            "in_e4_sample": cid in self.e4,
            "scenarios": self.scenarios[cid],
            "schematic": self._schematic(views),
            "roles": roles,
            "arbiter": {
                "mode": arbiter if e5 is not None else "learned",
                "system": name,
                "dropped_role": drop,
                "p3": [float(x) for x in p3_live],
                "t_mal": t_mal,
                "learned_pred": learned_pred,
                "final_pred": final,
                "e5": e5,
                "frozen_pred": int(outs["pred"][name]),
            },
            "single_agent": single,
            "baselines": baselines,
            "ledger": ledger,
            "answer": {"diagnosis": self.truth[cid]["diagnosis"], "detailed_label": self.truth[cid]["detailed_label"]},
        }

    def _schematic(self, views):
        """Numbers for the node schematic, straight from the role views."""
        from iov_diagnosis.decision import citation_index
        il, ic, im, iw = (citation_index(views[r]) for r in ROLES)
        lw = "raw_sources.watchdog_direct_observation."
        loss = views["witness"]["loss_summary"]["observed_shortfall_fraction"]
        dur = iw.get("window.duration_s")
        prefixes = sorted({k.rsplit(".", 1)[0] for k in iw if "watchdog_reports[" in k})
        fresh = sum(1 for p in prefixes if iw.get(p + ".report_age_s") is not None and dur is not None
                    and iw[p + ".report_age_s"] <= dur)
        nb = views["witness"].get("neighbor_reports", {})
        return {
            "shortfall": loss["value"] if loss["status"] == "available" else None,
            "received": iw.get(lw + "packets_overheard_received"),
            "forwarded": iw.get(lw + "packets_overheard_forwarded"),
            "rssi_watchdog": il.get(lw + "watchdog_measured_rssi_from_node_dbm_samples#mean"),
            "rssi_upstream": il.get("raw_sources.node_or_neighbor_query.reported_link_quality_window.upstream_to_monitored_rssi_dbm_samples#mean"),
            "rssi_downstream": il.get("raw_sources.node_or_neighbor_query.reported_link_quality_window.monitored_to_downstream_rssi_dbm_samples#mean"),
            "queue_mean": ic.get("raw_sources.node_or_neighbor_query.monitored_node_report.queue_occupancy_percent_samples#mean"),
            "queue_drop": ic.get("raw_sources.node_or_neighbor_query.monitored_node_report.queue_drop_percent"),
            "delay_ms": ic.get(lw + "avg_forwarding_delay_ms"),
            "speed_mean": im.get("raw_sources.protocol_message.advertised_mobility_window.speed_samples_mps#mean"),
            "route_changes": im.get(lw + "observed_route_change_count"),
            "heading_change": im.get("raw_sources.protocol_message.advertised_mobility_window.heading_samples_deg#observed_total_heading_change_deg"),
            "neighbors_total": nb.get("report_count"),
            "neighbors_fresh": fresh,
            "neighbors_unidentified": nb.get("unidentified_reports"),
            "witness_coverage": views["witness"]["coverage"]["fraction"],
            "duration_s": dur,
        }

    # ------------------------------------------------------------------ explorer
    def _pred(self, cid, system, mask=0):
        return int(self.bundle.outputs[mask][cid]["pred"][system])

    def _right(self, cid, system, mask=0):
        return self._pred(cid, system, mask) == self.y[cid]

    def list_cases(self, flt="all", scenario=None, mask=0):
        rows = []
        for cid in self.order:
            ma_ok = self._right(cid, "T41_MA_R1", mask)
            comp_ok = [self._right(cid, s, mask) for s in COMPARATORS]
            keep = {
                "all": True,
                "ma_beat": ma_ok and not all(comp_ok),
                "ma_lost": (not ma_ok) and any(comp_ok),
                "all_agree": len({self._pred(cid, s, mask) for s in ("T41_MA_R1", *COMPARATORS)}) == 1,
                "all_wrong": (not ma_ok) and not any(comp_ok),
                "e4": cid in self.e4,
            }.get(flt)
            if keep is None:
                raise ValueError(f"Unknown filter {flt!r}")
            if keep and (scenario is None or any(t.startswith(scenario) for t in self.scenarios[cid])):
                rows.append({"case_id": cid, "relay": self.relays[cid], "e4": cid in self.e4,
                             "scenarios": [t.split("_")[0] for t in self.scenarios[cid]]})
        return rows

    def random_case(self, flt="all", scenario=None, seed=None):
        rows = self.list_cases(flt, scenario)
        if not rows:
            return None
        return random.Random(seed).choice(rows)["case_id"]

    # ------------------------------------------------------------------ stories (locked rules)
    def _citation_pass_rate(self):
        out = {}
        for task in (*ROLES, "single_agent"):
            checks = [self.citation_check(cid, task) for cid in self.e4_order]
            checks = [c for c in checks if c is not None]
            out[task] = {"verified": sum(c["all_verified"] for c in checks), "sampled": len(checks)}
        return out

    def stories(self):
        y, P, L = self.y, self._pred, lambda c: self.truth[c]["detailed_label"]
        B, U, M = 0, 1, 2
        e4, full = self.e4_order, self.order
        v4 = self.all_four_verified

        def first(pool, cond):
            return next((c for c in pool if cond(c)), None)

        def pick(tiers):
            for tier, pool, cond in tiers:
                cid = first(pool, cond)
                if cid is not None:
                    return {"case_id": cid, "tier": tier, "pool": "e4_60_sample" if pool is e4 else f"full_{self.split}",
                            "outside_e4": cid not in self.e4}
            return {"case_id": None, "tier": None, "pool": None, "outside_e4": None}

        def count(pool, cond):
            return sum(1 for c in pool if cond(c))

        hd = lambda c: L(c) in HONEST_DEGRADATION  # noqa: E731
        sf = lambda c: L(c) == "malicious_selective_forwarding"  # noqa: E731
        un = lambda c: L(c) == "uncertain_needs_more_evidence"  # noqa: E731
        comp_not = lambda c, k: P(c, "B2_RF_strong_142") != k or P(c, "T41_B3_recalibrated") != k  # noqa: E731
        comp_is = lambda c, k: P(c, "B2_RF_strong_142") == k or P(c, "T41_B3_recalibrated") == k  # noqa: E731
        comp_right = lambda c: comp_is(c, y[c])  # noqa: E731

        stories = {
            "rule_1_benign_exoneration": {
                "title": "Honest relay exonerated",
                **pick([
                    ("tier_1_primary", e4, lambda c: hd(c) and P(c, "T41_MA_R1") == B and v4(c) and comp_not(c, B)),
                    ("tier_2_fallback_plain_b2", e4, lambda c: hd(c) and P(c, "T41_MA_R1") == B and v4(c) and P(c, "B2_RF_142") != B),
                    ("tier_3_fallback_any_verified_benign", e4, lambda c: hd(c) and P(c, "T41_MA_R1") == B and v4(c)),
                ]),
                "base_rates": {
                    "multi_agent_right_comparator_wrong": count(full, lambda c: hd(c) and P(c, "T41_MA_R1") == B and comp_not(c, B)),
                    "comparator_right_multi_agent_wrong": count(full, lambda c: hd(c) and P(c, "T41_MA_R1") != B and comp_is(c, B)),
                    "population": count(full, hd),
                    "population_label": "honest link-degradation and congestion windows",
                },
            },
            "rule_2_malicious_selective_forwarding": {
                "title": "Selective forwarder caught",
                **pick([
                    ("tier_1_primary", e4, lambda c: sf(c) and P(c, "T41_MA_R1") == M and v4(c) and comp_not(c, M)),
                    ("tier_2_fallback_plain_b2", e4, lambda c: sf(c) and P(c, "T41_MA_R1") == M and v4(c) and P(c, "B2_RF_142") != M),
                    ("tier_3_fallback_any_verified_selective", e4, lambda c: sf(c) and P(c, "T41_MA_R1") == M and v4(c)),
                ]),
                "base_rates": {
                    "multi_agent_right_comparator_wrong": count(full, lambda c: sf(c) and P(c, "T41_MA_R1") == M and comp_not(c, M)),
                    "comparator_right_multi_agent_wrong": count(full, lambda c: sf(c) and P(c, "T41_MA_R1") != M and comp_is(c, M)),
                    "population": count(full, sf),
                    "population_label": "selective-forwarding windows",
                },
            },
            "rule_3_uncertain_abstention": {
                "title": "Uncertain window, safe abstention",
                **pick([
                    ("tier_1_primary", e4, lambda c: un(c) and P(c, "T41_MA_R1") == U and v4(c) and comp_is(c, M)),
                    ("tier_2_fallback_any_verified_abstention", e4, lambda c: un(c) and P(c, "T41_MA_R1") == U and v4(c)),
                ]),
                "base_rates": {
                    "multi_agent_right_comparator_wrong": count(full, lambda c: un(c) and P(c, "T41_MA_R1") == U and comp_is(c, M)),
                    "comparator_right_multi_agent_wrong": count(full, lambda c: un(c) and P(c, "T41_MA_R1") == M and comp_not(c, M)),
                    "population": count(full, un),
                    "population_label": "uncertain windows",
                },
            },
            "rule_4_ma_error_comparator_win": {
                "title": "Multi-agent error, comparator right",
                **pick([
                    ("tier_1_e4_benign_fa_comparator_right", e4, lambda c: y[c] == B and P(c, "T41_MA_R1") == M and comp_is(c, B)),
                    ("tier_2_e4_missed_malicious_comparator_right", e4, lambda c: y[c] == M and P(c, "T41_MA_R1") != M and comp_is(c, M)),
                    ("tier_3_e4_any_ma_error_comparator_right", e4, lambda c: P(c, "T41_MA_R1") != y[c] and comp_right(c)),
                    ("tier_4_full_split_benign_fa_comparator_right", full, lambda c: y[c] == B and P(c, "T41_MA_R1") == M and comp_is(c, B)),
                    ("tier_5_full_split_any_ma_error_comparator_right", full, lambda c: P(c, "T41_MA_R1") != y[c] and comp_right(c)),
                    ("tier_6_fallback_any_ma_error", full, lambda c: P(c, "T41_MA_R1") != y[c]),
                ]),
                "base_rates": {
                    "multi_agent_right_strong_forest_wrong": count(full, lambda c: P(c, "T41_MA_R1") == y[c] and P(c, "B2_RF_strong_142") != y[c]),
                    "strong_forest_right_multi_agent_wrong": count(full, lambda c: P(c, "B2_RF_strong_142") == y[c] and P(c, "T41_MA_R1") != y[c]),
                    "multi_agent_right_single_agent_wrong": count(full, lambda c: P(c, "T41_MA_R1") == y[c] and P(c, "T41_B3_recalibrated") != y[c]),
                    "single_agent_right_multi_agent_wrong": count(full, lambda c: P(c, "T41_B3_recalibrated") == y[c] and P(c, "T41_MA_R1") != y[c]),
                    "population": len(full),
                    "population_label": "all windows",
                },
            },
        }
        failure = first(e4, lambda c: not all((self.citation_check(c, r) or {}).get("all_verified", False) for r in ROLES))
        stories["rule_5_failure_and_verifier_guard"] = {
            "title": "Failure caught by the verifier",
            "case_id": failure if failure is not None else stories["rule_1_benign_exoneration"]["case_id"],
            "tier": "tier_1_real_e4_failure" if failure is not None else "tier_2_fallback_explicit_tamper_test",
            "pool": "e4_60_sample",
            "outside_e4": False,
            "base_rates": None,
        }
        return {
            "applied_to_split": self.split,
            "rules_target_split": self.rules.get("target_split"),
            "rules_locked_utc": self.rules.get("locked_utc"),
            "e4_citation_pass_rate": self._citation_pass_rate(),
            "stories": stories,
        }

    # ------------------------------------------------------------------ fleet replay
    def fleet(self, mask=0):
        """Per-window decisions in archive order, with cumulative ledger totals per system."""
        books = {s: MockLedger(reputation_penalty=LEDGER_PENALTY) for s in LEDGER_SYSTEMS}
        totals = {s: Counter() for s in LEDGER_SYSTEMS}
        steps = []
        for cid in self.order:
            yi = self.y[cid]
            row = {"case_id": cid, "relay": self.relays[cid], "y": yi, "pred": {}, "cum": {}}
            for s in LEDGER_SYSTEMS:
                pred = self._pred(cid, s, mask)
                ev = books[s].apply(f"{cid}:{s}", self.relays[cid], CLASSES3[pred], REWARD_PER_WINDOW)
                t = totals[s]
                t["windows"] += 1
                t["benign"] += yi == 0
                t["malicious"] += yi == 2
                t["false_accusations"] += yi == 0 and pred == 2
                t["attacks_caught"] += yi == 2 and pred == 2
                t["abstentions"] += pred == 1
                t["correct"] += pred == yi
                if yi == 0:
                    t["wrongful_reputation_milli"] += round(float(ev["reputation_loss"]) * 1000)
                    t["wrongful_payment_withheld_milli"] += round(float(ev["payment_withheld"]) * 1000)
                row["pred"][s] = pred
                row["cum"][s] = [t["false_accusations"], t["attacks_caught"], t["abstentions"],
                                 t["wrongful_reputation_milli"], t["correct"]]
            steps.append(row)
        summary = {}
        for s, t in totals.items():
            summary[s] = {
                "false_accusations": t["false_accusations"], "benign": t["benign"],
                "attacks_caught": t["attacks_caught"], "malicious": t["malicious"],
                "abstentions": t["abstentions"], "windows": t["windows"],
                "wrongful_reputation_loss": t["wrongful_reputation_milli"] / 1000,
                "wrongful_payment_withheld": t["wrongful_payment_withheld_milli"] / 1000,
                "accuracy": t["correct"] / max(t["windows"], 1),
            }
        return {"mask": mask, "steps": steps, "summary": summary,
                "cum_fields": ["false_accusations", "attacks_caught", "abstentions", "wrongful_reputation_milli", "correct"]}

    # ------------------------------------------------------------------ operating curve
    def curve(self, mask=0):
        y = np.array([self.y[c] for c in self.order])
        ben, mal = y == 0, y == 2
        out = {}
        systems = ("T41_MA_R1", "T41_B3_recalibrated", "B2_RF_strong_142", "B2_RF_142")
        for s in systems:
            p3 = np.array([self.bundle.outputs[mask][c]["p3"][s] for c in self.order])
            pts = []
            for t in np.round(np.arange(0.05, 0.951, 0.01), 2):
                pred = apply_far_threshold_int(p3, float(t))
                pts.append([float(((pred == 2) & ben).sum() / max(ben.sum(), 1)),
                            float(((pred == 2) & mal).sum() / max(mal.sum(), 1))])
            t_op = float(self.thr[s]["t_mal"])
            pred = apply_far_threshold_int(p3, t_op)
            out[s] = {"points": pts, "operating_point": {
                "t_mal": t_op,
                "far": float(((pred == 2) & ben).sum() / max(ben.sum(), 1)),
                "recall": float(((pred == 2) & mal).sum() / max(mal.sum(), 1)),
            }}
        return out
