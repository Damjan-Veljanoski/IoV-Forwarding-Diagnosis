# Offline demo (T19)

A local web app that replays the frozen T41 system window by window. It needs no GPU and no
internet, and it serves on `127.0.0.1` only.

## What is replayed and what runs live

| Replayed from the frozen run (hash-verified bundle) | Recomputed live on the CPU for every request |
|---|---|
| Specialist and single-agent 6-way probabilities | Evidence projection and the four role views (what each role may and may not see) |
| E4 generated outputs (citations) for the 60-window sample | The exact input card each specialist received |
| Random-forest and B1 decisions | 1e-6 citation verification, including the tamper test |
| E2 masked-run probabilities (25% and 50%) | Logistic arbiters (multi-agent, B3 calibration, E3 role removal) from exported parameters |
| | E5 alternative arbiters, E2 unit masking, S1–S6 scenario tags, the simulated ledger |

At start-up the app recomputes every arbiter for every window and mask level and compares the
result with the frozen output. The header shows the largest probability difference and the number
of decision mismatches, which must be zero.

Labels are read on the scoring side from the archive and stay hidden until "Reveal true label".

## 1. Export a bundle on the cluster

Validation (development data, safe to rehearse with):

```
python scripts/demo_export_bundle.py --seed 41 --split relay_validation \
  --eval-dir artifacts/local/t41_final_142_35/seed_41/eval_relay_validation \
  --thresholds-json artifacts/local/t41_final_142_35/seed_41/eval_relay_validation/selected_thresholds_relay_validation.json \
  --output-dir artifacts/local/demo_bundle/seed_41/relay_validation
```

relay_test (only after the frozen test run; refused without the T13 freeze record):

```
python scripts/demo_export_bundle.py --seed 41 --split relay_test \
  --eval-dir <relay_test eval dir> --e2-dir <relay_test E2 dir> \
  --thresholds-json artifacts/dev/t41_final_142_35/seed_41/val_pass2/selected_thresholds_relay_validation.json \
  --freeze-record artifacts/freeze/freeze_seed_41.json \
  --output-dir artifacts/local/demo_bundle/seed_41/relay_test
```

Copy the bundle folder to the same path on the laptop (`artifacts/local/` is git-ignored).

## 2. Run the app (all 4 sealed test splits + optional Live H100 mode)

```powershell
# Auto-loads relay_test, easy_test, hard_stress_test, and case_heldout_test bundles under seed_41/
.\.venv\Scripts\python.exe scripts/run_demo.py --bundle-dir artifacts/local/demo_bundle/seed_41
```

It opens `http://127.0.0.1:8000/` with:
- **Multi-split switcher** in the header (`relay_test`, `easy_test`, `hard_stress_test`, `case_heldout_test`)
- **3 views:** `Replay` (window-by-window schematic, 4 isolated specialists → learned arbiter combining gauge → model verdict & toggleable ground-truth label), `Stories` (5 locked `demo_case_rules.json` presets with 6-scene animated walkthrough & `E2`/`E3`/`E5` what-if controls), and `Explore`
- **Light / Dark theme toggle** (Light default for classroom projectors)
- **Optional Step-2 Live H100 Mode (1-GPU Slurm allocation + SSH tunnel on uni Wi-Fi):**
  ```bash
  # On the cluster (runs inside a 1-GPU Slurm allocation, never on the login node):
  sbatch scripts/slurm_demo_live_h100.sh
  # On your laptop (use the compute node printed in logs/iov-demo-live-h100-<jobid>.out):
  ssh -N -L 8001:<COMPUTE_NODE>:8001 acn_group1@<CLUSTER_LOGIN>
  ```
  When reachable, the header switches automatically to **Live H100** and enables **Run Live on H100** on any window (generating fresh `1e-6` citations even outside the 60-case `E4` sample and verifying `max |Δp|` against the frozen run). If the cluster is busy, the app seamlessly stays in **Offline replay** mode with zero crash risk.

## Development without the cluster

`scripts/demo_make_dev_bundle.py` builds a SYNTHETIC bundle from real relay_train or relay_validation
windows with fake model outputs. Never present it as results.

```
python scripts/demo_make_dev_bundle.py --split relay_validation --output-dir artifacts/local/demo_bundle/dev_synthetic
python scripts/run_demo.py --bundle artifacts/local/demo_bundle/dev_synthetic
```

## Using it in a talk

The app is built for a projector (fits 1280×720 without scrolling, light theme).

- **Replay** (opens first): one recorded test window at a time, showing the road schematic, the four
  isolated specialists, the learned arbiter combining gauge with its locked attack threshold, the
  final verdict, and the ground-truth label (toggleable with **Truth: Shown / Hidden**). Use **Prev**
  / **Next window** (or ← / → / Space) to step, or **Walkthrough ›** to inspect any window in full.
- **Living road**: an animated schematic driven by the window's own values (packets lost at the
  measured rate, hold time from the forwarding delay, queue stack from the claimed queue, weak or
  hidden links, watchdog pings). It runs above every scene. It has no positions; it is not a map.
- **Stories**: five cards, each opening one window chosen by the locked rules.
- **The six scenes** of a window, advanced with → / ← or Space, each animated: the window; what
  was observed; who sees what (readings fly into each specialist, then the lock closes); what each
  specialist concluded (bars fill, citations are checked one by one); the arbiter's decision (inputs
  flow in, the needle swings, the verdict stamps); and "Was it right?" (cards flip on Reveal).
- **Model input and output**: each specialist (and the single agent) has summary chips such as
  "Input: 8 lines, 1,034 tok" and "Output: "U" + 3 cites". Clicking opens the exact system and user
  messages the model received (plus the chat-templated text for the 60 sampled windows, when the
  bundle has it), its first-token probabilities for every class, and its raw generated text
  (recorded only for the 60-window sample, at full evidence).
- Motion is switched off when the viewer's system asks for reduced motion.
- **What-if bar**: hide 25% or 50% of the evidence (frozen E2 runs), remove a specialist
  (frozen E3 arbiters), or switch to a simpler arbiter (E5).
- **Show the data**: a side drawer with the technical detail for the current scene: field paths,
  exact model inputs, 6-way probabilities, cited values, the fixed template text and the tamper test.
- **Explore**: every window, with balanced filters (including "another right, ours wrong").
- The **Verified replay** chip opens the integrity details (hash checks, live recomputation, freeze).

## Stories

The five story buttons apply `configs/demo_case_rules.json` (locked before test results were opened):
strict archive-order first match with ordered fallback tiers. Each button shows the tier that
matched and the base-rate counts for its window type across the whole split, and the sidebar shows
the citation pass rate on the 60-window sample.

## Tests

`python -m unittest discover -s tests -p "test_demo.py"` builds a synthetic archive and bundle and
checks bundle integrity, live-vs-frozen arbiter agreement, the story rules, masking, ablations,
the verifier, ledger totals, the test-split guard and the server.
