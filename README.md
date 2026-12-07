# Collaborative Multi-Agent Forwarding Diagnosis in Crowdsourced IoV Networks

COSC 630/788 Advanced Computer Networks, Track 1 (Collaborative Diagnosis Agents).
Team: Osama Hussein, Damjan Veljanoski, Mohammad Mohammad.

**Final report:** [paper/COSC630_Final_Report.pdf](paper/COSC630_Final_Report.pdf)

When a relay vehicle in an Internet-of-Vehicles network fails to forward packets, the cause may be
honest (a bad link, congestion, mobility) or malicious (black-hole or selective forwarding). This
project diagnoses each observation window as **benign**, **malicious** or **insufficient evidence**.

Four role-isolated specialists (**link**, **congestion**, **mobility**, **witness**) each see only
their own allowlisted slice of the evidence. Each one outputs class probabilities and exact numeric
citations, which a deterministic verifier checks to 1e-6. A calibrated logistic arbiter combines them
under a false-accusation cap (FAR ≤ 5%) selected on validation data. The specialists are
`Qwen/Qwen3.5-9B` bf16 LoRA fine-tunes. Baselines: B1 watchdog threshold, B2 random forests, and
B3 a single calibrated LLM agent.

Headline result on the sealed `relay_test` partition (1,370 windows, 38 unseen relays, seed 41):

| Method | Macro-F1 | Attack recall | Benign false accusations |
|---|---|---|---|
| B1 threshold watchdog | 0.4765 | 58.65% | 4.78% |
| B2 strong random forest | 0.9303 | 95.06% | 1.74% |
| B3 single LLM agent | 0.9375 | 95.51% | 1.74% |
| **Multi-agent system (MA_R1)** | **0.9399** (3-seed mean 0.9407) | 94.61% | 1.88% |

All tables are in [artifacts/results_t17/tables/](artifacts/results_t17/tables) and figures in
[artifacts/results_t17/figures/](artifacts/results_t17/figures).

---

## Fastest route: let an AI coding agent set it up

Clone the repository, open the folder in an AI coding agent (Claude Code, Codex, Cursor, Copilot agent
mode, etc.) and ask:

> Set up this project and verify it works.

The agent reads [AGENTS.md](AGENTS.md) (Claude Code reads [CLAUDE.md](CLAUDE.md), which points to the
same file). That file holds step-by-step instructions for macOS, Windows and Linux: create the
environment, download the dataset from Google Drive, run the checks. The agent reports back which
checks passed.

To do it by hand instead, follow the steps below.

---

## Requirements

- **Python 3.11 or 3.12** (tested on 3.11.9 Windows 11 and 3.12.3 macOS). Python 3.13+ is untested.
- About 600 MB free disk space for the virtual environment.
- Internet access once, to install the pinned packages from PyPI and download the dataset.
- **No GPU needed.** Everything below runs on CPU. The fine-tuned model weights (~30 GB) live on the
  university GPU cluster and are not included. The demo and the result tables replay the frozen
  model outputs saved in `artifacts/`.

## 1. Clone and set up

```bash
git clone https://github.com/Damjan-Veljanoski/IoV-Forwarding-Diagnosis.git
cd IoV-Forwarding-Diagnosis
```

### macOS / Linux

```bash
bash scripts/setup.sh
source .venv/bin/activate
```

Manual equivalent: `python3 -m venv .venv && .venv/bin/python -m pip install -r requirements.txt`.
To use a specific interpreter, run `PYTHON=python3.11 bash scripts/setup.sh`.
On Debian/Ubuntu you may first need `sudo apt install python3-venv`.

### Windows (PowerShell)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
.\.venv\Scripts\Activate.ps1
```

If `python` is not on PATH, pass the interpreter explicitly, e.g. `-Python "py -3.11"`.
Manual equivalent: `py -3.11 -m venv .venv` then `.venv\Scripts\python.exe -m pip install -r requirements.txt`.
If activation is blocked, run `Set-ExecutionPolicy -Scope Process Bypass` first. In `cmd.exe`, use
`.venv\Scripts\activate.bat`.

After activation, every command below is the same on all three operating systems (`python ...`).
Without activation, use `.venv/bin/python` (macOS/Linux) or `.venv\Scripts\python.exe` (Windows) in
place of `python`.

## 2. Download the dataset (Google Drive)

The course dataset is not stored in git. It is in this Google Drive folder:
**https://drive.google.com/drive/folders/1trSuhOf7YBum1YOGL08nO4AsjZ3pLwT8**

| Archive | Size | Contents | Needed for |
|---|---|---|---|
| `IoV_data.zip` | 20 MB | `Monitoring-Dataset/` (course data), `artifacts/local/relay-data-v1/relay-split-v1.zip` (relay-grouped partitions the code reads) | The demo, worked traces, 2 data-backed tests, per-case inspection, retraining |
| `IoV_local_artifacts.zip` | 153 MB (1.1 GB unzipped) | Raw outputs of earlier development runs (T27–T30) under `artifacts/local/` | Only for inspecting old development runs |

`IoV_data.zip` SHA-256: `a2654431361e3365d22c0f4e6edb8336ea97accc5e42c5f4f3453f6cb419eb1e`.
`IoV_local_artifacts.zip` SHA-256: `57097605465d93e3a5d1d6cae843b9fdc2a4454e77bfb67c84f2f83f5bdd4242`.

Both archives store paths relative to the repository root, so extract them **in the repository root**.

macOS / Linux:

```bash
curl -L -o IoV_data.zip "https://drive.usercontent.google.com/download?id=1aaJqpyzAcjazwohtGy1-sJd0KB6B2t10&export=download&confirm=t"
shasum -a 256 IoV_data.zip
unzip -o IoV_data.zip && rm IoV_data.zip
```

Windows (PowerShell):

```powershell
Invoke-WebRequest -Uri "https://drive.usercontent.google.com/download?id=1aaJqpyzAcjazwohtGy1-sJd0KB6B2t10&export=download&confirm=t" -OutFile IoV_data.zip
Get-FileHash IoV_data.zip -Algorithm SHA256
Expand-Archive IoV_data.zip -DestinationPath . -Force; Remove-Item IoV_data.zip
```

Or download it from the folder in a browser and extract it into the repository root. The extracted
files are git-ignored. The unit tests, the result tables and the sample diagnosis run **without** the
dataset; the demo and the worked traces need it.

## 3. Run

| What | Command | Expected result | Needs dataset |
|---|---|---|---|
| Unit tests | `python -m unittest discover -s tests` | `Ran 180 tests ... OK` (~30 s; `skipped=2` without the dataset) | no |
| Reproduce the 12 result tables | `python scripts/t17_generate_results.py --tables-only --output-dir artifacts/local/repro_tables` | `T17_TABLES_ONLY_GENERATION_COMPLETE_OK`; tables match `artifacts/results_t17/tables/` | no |
| Tables + figures 1–4 + worked traces | `python scripts/t17_generate_results.py --output-dir artifacts/local/repro_full` | Figures in `artifacts/local/repro_full/figures/`; worked traces only with the dataset | for traces |
| Sample diagnosis on synthetic windows | `python scripts/run_sample_diagnosis.py --output artifacts/local/sample.json` | Six `SYNTH_*` cases diagnosed, citations verified | no |
| Interactive demo | `python scripts/run_demo.py --no-live` | Opens `http://127.0.0.1:8000/` (~30 s to load) | **yes** |
| Environment check | `python scripts/check_environment.py --output artifacts/local/environment.json` | `Dependencies ready: True` | no |

Notes:

- **Tables:** the regenerated `.md` files are byte-identical to `artifacts/results_t17/tables/`. The
  `.csv` files have identical content but may differ in line endings (CRLF vs LF).
- **Worked traces:** with the dataset present, the full run selects the same five worked cases as the
  stored `artifacts/results_t17/worked_traces.md`. Per-specialist probabilities print as `n/a`
  because they come from cluster prediction files that are not included. The stored copy has them.
  Figure 5 needs those files too, so it is only in the stored `artifacts/results_t17/figures/`.
- **Demo:** at start-up it verifies the bundle hashes and recomputes every arbiter on CPU. Each test
  split should print `repro=OK ... mismatches=0`. It serves on `127.0.0.1` only. Stop it with
  `Ctrl+C`. Use `--port 8080` if port 8000 is busy, and `--no-browser` to skip opening a browser.
  The demo has three views: Replay (window by window), Stories (five preset cases) and Explore.
  `--no-live` skips probing for the optional GPU server, which only existed on the university cluster.
  See [demo/README.md](demo/README.md).

## 4. Repository layout

```text
iov_diagnosis/     Core library: evidence projection, specialists, verifier, arbiter, workflow,
                   baselines (B1 threshold, B2 random forest), scoring, MockLedger
demo/              Offline web demo (Python server + static HTML/JS)
scripts/           Results generation, demo launcher, setup scripts, training and Slurm scripts
configs/           Evidence allowlist, labels, decision policy, experiment plan, scenarios
prompts/           Specialist and single-agent prompt templates
tests/             180 unit tests with synthetic fixtures
examples/          Six synthetic sample windows (no course data)
paper/             Final report (PDF + HTML), its figures, and the script that builds it
artifacts/
  local/demo_bundle/seed_41/   Frozen outputs replayed by the demo
  freeze/          Pre-test freeze manifests (hashes of every model and threshold)
  test_frozen/     Saved outputs of the single sealed test run (Slurm job 1036)
  results_t17/     Final tables, figures and worked traces
  dev/, validation/, random_forest/, baseline/   Development and validation records
requirements.txt   Exact pinned dependencies
```

### Data partitions

The code reads `artifacts/local/relay-data-v1/relay-split-v1.zip` (from `IoV_data.zip`). It regroups
the medium-difficulty windows by relay, so every relay appears in exactly one of `relay_train`,
`relay_validation` and `relay_test`. The zip also carries the three challenge splits (`easy_test`,
`hard_stress_test`, `case_heldout_test`). Models were fitted on `relay_train` only, thresholds were
selected on `relay_validation`, and the configuration was frozen
([artifacts/freeze/](artifacts/freeze)) before the test partitions were evaluated once.

## 5. Full GPU pipeline (not needed to check results)

Training and live inference ran on a Slurm cluster with 2× NVIDIA H100 NVL. They used `torch`,
`transformers`, `peft` and `accelerate`, which are not in `requirements.txt`. The scripts are in
`scripts/` for reference:
`slurm_t41_train_ma.sh` / `slurm_t41_train_b3.sh` (fine-tune specialists and the single agent),
`t41_fit_arbiters.py` (fit arbiters and random forests), `slurm_t41_val_pass2.sh` (validation threshold
selection), `t41_make_freeze.py` (freeze manifest) and `slurm_t41_frozen_test_suite.sh` (sealed test
run). The full development history is in the git log.

## Troubleshooting

| Problem | Fix |
|---|---|
| `Use Python 3.11 or newer` | Install Python 3.11 or 3.12 from python.org and pass it to the setup script (`PYTHON=python3.11` / `-Python "py -3.11"`) |
| `pip` cannot find a pinned version | Your Python is too new or too old for the pinned wheels; use 3.11 or 3.12 |
| PowerShell refuses to run scripts | `Set-ExecutionPolicy -Scope Process Bypass` |
| `ensurepip is not available` (Linux) | `sudo apt install python3-venv` (or `python3.11-venv`) |
| Google Drive download is an HTML page, not a zip | Download `IoV_data.zip` from the folder link in a browser instead |
| Demo port in use | `python scripts/run_demo.py --no-live --port 8080` |
