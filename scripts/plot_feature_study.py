"""Render standalone scientific figures from the completed T25 run."""

import json
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from iov_diagnosis.artifacts import write_json
from iov_diagnosis.rf_baseline import sha

SOURCE_LABELS = ["Window duration", "Local received count", "Local forwarded count", "Forwarding delay",
                 "Route changes", "Local measured RSSI", "Reported queue occupancy", "Reported queue drops",
                 "Reported upstream RSSI", "Reported downstream RSSI", "Advertised speed", "Advertised heading",
                 "Queried upstream count", "Queried downstream count", "Neighbor received counts",
                 "Neighbor forwarded counts", "Neighbor RSSI", "Neighbor report age"]
BUNDLE_LABELS = {"all_forwarding_counts": "All forwarding counts", "all_radio": "All radio evidence",
                 "all_queue": "All queue evidence", "all_mobility": "All mobility evidence",
                 "all_neighbor_reports": "All neighbor reports"}


def main():
    folder = ROOT / "artifacts/feature_importance/training_cv"
    summary = json.loads((folder / "summary.json").read_text())
    groups = json.loads((folder / "feature_groups.json").read_text())["groups"]
    labels = {g["name"]: SOURCE_LABELS[int(g["id"].split("_")[-1])] for g in groups if g["kind"] == "source"}
    mi = summary["mutual_information"][:12][::-1]
    removal = [r for r in summary["removal"] if r["kind"] == "bundle"][::-1]
    permutation = {r["id"]: r for r in summary["permutation"]}
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False})
    fig, axes = plt.subplots(1, 3, figsize=(18, 6.5), gridspec_kw={"width_ratios": [1.2, 1, 1]})
    def display_label(row):
        statistic = row["name"].split("::", 1)[1]
        statistic = statistic.replace("observed_total_heading_change_deg", "total change").replace("circular_mean_deg", "circular mean")
        return labels[row["source_path"]] + ("" if statistic == "value" else " / " + statistic.replace("::", " / "))
    mi_labels = [display_label(r) for r in mi]
    positions = np.arange(len(mi))
    axes[0].barh(positions, [r["mi_bits_mean"] for r in mi], color="#3177a5", label="Observed labels")
    axes[0].scatter([r["shuffled_label_mi_bits_mean"] for r in mi], positions, marker="|", s=90, color="#d45d32", label="Shuffled-label reference")
    axes[0].set_yticks(positions, mi_labels)
    axes[0].set_xlabel("Marginal mutual information (bits)")
    axes[0].set_title("Most informative individual features")
    axes[0].legend(fontsize=8, loc="lower right")
    positions = np.arange(len(removal))
    names = [BUNDLE_LABELS[r["id"]] for r in removal]
    axes[1].barh(positions - .18, [100 * r["changes"]["macro_f1_loss"] for r in removal], height=.33, color="#3177a5", label="Remove + retrain")
    axes[1].barh(positions + .18, [100 * permutation[r["id"]]["mean_changes"]["macro_f1_loss"] for r in removal], height=.33, color="#d59b35", label="Permute fixed model")
    axes[1].set_yticks(positions, names)
    axes[1].axvline(0, color="#555555", linewidth=.8)
    axes[1].set_xlabel("Macro-F1 loss (percentage points)")
    axes[1].set_title("Dependence versus replaceability")
    axes[1].legend(fontsize=8, loc="lower right")
    changes = [r["changes"]["entropy_increase_bits"] for r in removal]
    axes[2].barh(positions, changes, color=["#ad633a" if v > 0 else "#39826c" for v in changes])
    axes[2].set_yticks(positions, names)
    axes[2].axvline(0, color="#555555", linewidth=.8)
    axes[2].set_xlabel("Change in mean predictive entropy (bits)")
    axes[2].set_title("Uncertainty after removal + retraining")
    for axis in axes:
        axis.grid(axis="x", alpha=.2)
        axis.set_axisbelow(True)
    fig.suptitle("Which evidence matters to B2?", fontsize=18, y=.99)
    fig.text(.5, .015, "Exploratory, three-fold CV within 7,000 training windows; five permutation repeats. No validation/test cases.\nUncalibrated probability entropy; correlated groups overlap. Results do not establish causal effects or justify automatic feature removal.", ha="center", fontsize=10)
    fig.tight_layout(rect=[0, .09, 1, .95], w_pad=2)
    destinations = [folder.parent / "feature_importance.png", folder.parent / "feature_importance.svg"]
    for path in destinations:
        fig.savefig(path, dpi=170, bbox_inches="tight")
    plt.close(fig)
    write_json(folder.parent / "figure_provenance.json", {
        "run_id": summary["run_id"], "summary_sha256": sha(folder / "summary.json"),
        "script_sha256": sha(Path(__file__)), "command": [sys.executable, "scripts/plot_feature_study.py"],
        "artifacts_sha256": {p.name: sha(p) for p in destinations}})
    print("Saved feature_importance.png and feature_importance.svg")


if __name__ == "__main__":
    main()
