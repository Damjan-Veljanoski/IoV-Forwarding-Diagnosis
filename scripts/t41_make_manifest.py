"""Generate and verify the exact committed 142 Train_R / 35 Cal_R relay & case manifest on relay_train.

Reads ONLY relay_train from DEFAULT_ARCHIVE (never opens relay_validation or any test split).
Uses greedy class-balanced relay grouping (seed 630) so Train_R and Cal_R are strictly disjoint
by monitored_node relay ID and balanced across all 6 detailed labels.
"""

from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from iov_diagnosis.data import DEFAULT_ARCHIVE, TRAIN_SPLIT, iter_cases  # noqa: E402
from iov_diagnosis.scoring import load_truth  # noqa: E402
from scripts.train_analysis import scoring_side  # noqa: E402


def sha256_lines(items):
    return hashlib.sha256(("\n".join(items) + "\n").encode("utf-8")).hexdigest()


def build_manifest(archive=DEFAULT_ARCHIVE, cal_relays_target=35, seed=630):
    _, relays, _ = scoring_side(archive)
    truth = {t["case_id"]: t for t in load_truth(archive, TRAIN_SPLIT)}
    valid_cases = [c for c in iter_cases(archive, TRAIN_SPLIT) if c.status != "invalid_input"]

    by_relay = defaultdict(list)
    for c in valid_cases:
        by_relay[relays[c.case_id]].append(c.case_id)

    all_relays = sorted(by_relay)
    assert len(all_relays) == 177, f"Expected 177 relays in relay_train, got {len(all_relays)}"

    # Class-balanced greedy relay selection for 35 Cal_R relays (seed 630)
    total_counts = Counter(truth[c.case_id]["detailed_label"] for c in valid_cases)
    target_frac = cal_relays_target / len(all_relays)
    target_counts = {k: v * target_frac for k, v in total_counts.items()}

    rng = random.Random(seed)
    pool = list(all_relays)
    rng.shuffle(pool)
    pool.sort(key=lambda r: (-len(by_relay[r]), r))

    cal_set = set()
    cal_counts = Counter()
    # Greedy selection matching 5-bin stratified relay counts (equivalent to picking 1 of 5 balanced folds)
    n_bins = 5
    bin_counts = [Counter() for _ in range(n_bins)]
    bin_relays = [[] for _ in range(n_bins)]
    for r in pool:
        rc = Counter(truth[cid]["detailed_label"] for cid in by_relay[r])
        best_b = min(
            range(n_bins),
            key=lambda b: (
                len(bin_relays[b]) >= (36 if b < 2 else 35),
                sum((bin_counts[b][k] + rc[k]) ** 2 for k in total_counts),
                len(bin_relays[b]),
                b,
            ),
        )
        bin_relays[best_b].append(r)
        bin_counts[best_b].update(rc)

    # Pick the exact 35-relay bin closest to target label proportions
    cand_bins = [b for b in range(n_bins) if len(bin_relays[b]) == cal_relays_target]
    best_cal_bin = min(
        cand_bins,
        key=lambda b: sum((bin_counts[b][k] - target_counts[k]) ** 2 for k in total_counts),
    )
    cal_set = set(bin_relays[best_cal_bin])
    train_set = set(all_relays) - cal_set
    assert len(train_set) == 142 and len(cal_set) == 35 and train_set.isdisjoint(cal_set)

    # Preserve exact archive order for RF parity as well as sorted canonical lists
    train_ids_archive = [c.case_id for c in valid_cases if relays[c.case_id] in train_set]
    cal_ids_archive = [c.case_id for c in valid_cases if relays[c.case_id] in cal_set]
    assert set(train_ids_archive).isdisjoint(set(cal_ids_archive))
    assert len(train_ids_archive) + len(cal_ids_archive) == len(valid_cases)

    return {
        "manifest_id": "t41_relay_train_142_35_v1",
        "source_partition": TRAIN_SPLIT,
        "seed": seed,
        "total_relays": len(all_relays),
        "total_windows": len(valid_cases),
        "train_relay_count": len(train_set),
        "cal_relay_count": len(cal_set),
        "train_window_count": len(train_ids_archive),
        "cal_window_count": len(cal_ids_archive),
        "train_relays_sha256": sha256_lines(sorted(train_set)),
        "cal_relays_sha256": sha256_lines(sorted(cal_set)),
        "train_case_ids_archive_sha256": sha256_lines(train_ids_archive),
        "cal_case_ids_archive_sha256": sha256_lines(cal_ids_archive),
        "train_diagnosis_counts": dict(Counter(truth[c]["diagnosis"] for c in train_ids_archive)),
        "cal_diagnosis_counts": dict(Counter(truth[c]["diagnosis"] for c in cal_ids_archive)),
        "train_detailed_counts": dict(Counter(truth[c]["detailed_label"] for c in train_ids_archive)),
        "cal_detailed_counts": dict(Counter(truth[c]["detailed_label"] for c in cal_ids_archive)),
        "train_relays": sorted(train_set),
        "cal_relays": sorted(cal_set),
        "train_case_ids_archive": train_ids_archive,
        "cal_case_ids_archive": cal_ids_archive,
    }


def main():
    out = ROOT / "artifacts/dev/t41_final_142_35/split_manifest.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    m = build_manifest()
    out.write_text(json.dumps(m, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in m.items() if not isinstance(v, list)}, indent=2))


if __name__ == "__main__":
    main()
