"""Start the interactive IoV demo app:

  python scripts/run_demo.py
  python scripts/run_demo.py --bundle-dir artifacts/local/demo_bundle/seed_41
  python scripts/run_demo.py --bundle artifacts/local/demo_bundle/seed_41/relay_test --live-url http://127.0.0.1:8001

Replays hash-verified frozen T41 bundles (supporting instant switching across relay_test
and challenge splits) while running role isolation, 1e-6 citation verification, arbiters,
E2/E3/E5 ablations, and MockLedger live on CPU. Automatically connects to an optional
1-GPU Slurm Live H100 inference server when --live-url is reachable, with instant offline fallback.
Serves on http://127.0.0.1:<port> only.
"""

import argparse
from pathlib import Path
import sys
import threading
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from iov_diagnosis.data import DEFAULT_ARCHIVE  # noqa: E402
from demo.bundle import Bundle  # noqa: E402
from demo.engine import DemoEngine  # noqa: E402
from demo.server import DemoAppState, serve  # noqa: E402

SPLIT_LOAD_ORDER = ("relay_test", "easy_test", "hard_stress_test", "case_heldout_test", "relay_validation")


def load_one_engine(bundle_dir: Path, archive: Path, frozen_override, freeze_override):
    bundle = Bundle(bundle_dir)
    frozen = frozen_override or ROOT / f"artifacts/dev/t41_final_142_35/seed_{bundle.seed}/frozen_candidate_manifest.json"
    freeze = freeze_override
    if freeze is None and bundle.split not in ("relay_train", "relay_validation"):
        freeze = ROOT / f"artifacts/freeze/freeze_seed_{bundle.seed}.json"
    eng = DemoEngine(bundle, archive, None if bundle.synthetic else frozen, freeze)
    rep = eng.reproduction
    print(
        f"  [{bundle.split:18s}] seed={bundle.seed} n={len(eng.order):4d} masks={bundle.masks} "
        f"repro={'OK' if rep['ok'] else 'FAILED'} (max |dp|={rep['max_abs_dp']:.2e}, mismatches={rep['decision_mismatches']})",
        flush=True,
    )
    return eng


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bundle", type=Path, default=None, help="Path to one exported bundle dir (e.g. artifacts/local/demo_bundle/seed_41/relay_test)")
    ap.add_argument("--bundle-dir", type=Path, default=None, help="Parent dir holding multiple split bundles (default: artifacts/local/demo_bundle/seed_41)")
    ap.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    ap.add_argument("--frozen-manifest", type=Path, default=None)
    ap.add_argument("--freeze-record", type=Path, default=None)
    ap.add_argument("--live-url", type=str, default="http://127.0.0.1:8001", help="Optional 1-GPU Slurm Live H100 server URL (auto-falls back to offline replay if unreachable)")
    ap.add_argument("--no-live", action="store_true", help="Disable Live H100 probing completely")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    print("Verifying bundle hashes and recomputing arbiters ...", flush=True)
    engines = {}
    active_split = None

    if args.bundle is not None:
        eng = load_one_engine(args.bundle, args.archive, args.frozen_manifest, args.freeze_record)
        engines[eng.split] = eng
        active_split = eng.split
    else:
        bdir = args.bundle_dir or (ROOT / "artifacts/local/demo_bundle/seed_41")
        if (bdir / "bundle_manifest.json").exists():
            eng = load_one_engine(bdir, args.archive, args.frozen_manifest, args.freeze_record)
            engines[eng.split] = eng
            active_split = eng.split
        else:
            candidates = []
            for sp in SPLIT_LOAD_ORDER:
                sub = bdir / sp
                if (sub / "bundle_manifest.json").exists():
                    candidates.append(sub)
            for sub in sorted(bdir.iterdir()) if bdir.exists() else []:
                if sub.is_dir() and (sub / "bundle_manifest.json").exists() and sub not in candidates:
                    candidates.append(sub)
            if not candidates:
                raise FileNotFoundError(f"No demo bundles found under {bdir}. Run scripts/demo_export_bundle.py first.")
            for sub in candidates:
                eng = load_one_engine(sub, args.archive, args.frozen_manifest, args.freeze_record)
                engines[eng.split] = eng
            active_split = "relay_test" if "relay_test" in engines else next(iter(engines))

    live_url = None if args.no_live else args.live_url
    state = DemoAppState(engines, active_split=active_split, live_url=live_url)
    httpd = serve(state, port=args.port)
    url = f"http://127.0.0.1:{args.port}/"
    print(f"Demo ready at {url}  (active: {active_split}, loaded splits: {list(engines)}, live probe: {live_url or 'disabled'})", flush=True)
    if not args.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
