# Instructions for AI coding agents

This repository is a course project submission: a Python 3.11/3.12 project that diagnoses
packet-forwarding failures in Internet-of-Vehicles networks. See [README.md](README.md) for the
overview and [paper/COSC630_Final_Report.pdf](paper/COSC630_Final_Report.pdf) for the report.

The user most likely wants you to **set the project up and verify it works**. Do that by following
the steps below in order, then report the result of each check. Everything runs on CPU and needs
no GPU, no API keys and no model download. The only download besides Python packages is a 20 MB
dataset archive from Google Drive (step 3).

## Ground rules

- Do not modify anything under `artifacts/` (except new output under `artifacts/local/`), `configs/`,
  `prompts/`, `Monitoring-Dataset/`, `iov_diagnosis/`, `demo/`, `tests/` or `paper/`. These are the frozen,
  submitted results and code. If a check fails, report it; do not "fix" the code or the results.
- Write all generated output under `artifacts/local/`.
- Create the virtual environment in `.venv/` at the project root. Do not install packages globally.
- Do not commit, push, switch branches or change git history unless the user asks. The dataset and
  everything under `artifacts/local/` except the demo bundle are git-ignored on purpose; never commit them.
- The full GPU training pipeline (`scripts/slurm_*.sh`, `scripts/train_lora*.py`) needs an H100
  Slurm cluster and model weights that are not included. Do not try to run it.

## Step 1: Find a suitable Python

Python 3.11 or 3.12 is required (3.13+ is untested with the pinned packages).

- macOS / Linux: try `python3.12 --version`, `python3.11 --version`, then `python3 --version`.
- Windows: try `py -3.12 --version`, `py -3.11 --version`, then `python --version`.

If none is 3.11 or 3.12, stop and tell the user to install Python 3.12 from https://www.python.org/downloads/
(macOS alternative: `brew install python@3.12`; Ubuntu: `sudo apt install python3.12 python3.12-venv`).
Ask before installing anything system-wide yourself.

## Step 2: Create the environment and install dependencies

macOS / Linux (substitute the interpreter found in step 1):

```bash
PYTHON=python3.12 bash scripts/setup.sh
```

Windows PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Python "py -3.12"
```

If the script cannot be used, do it manually:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt     # Windows: .venv\Scripts\python.exe -m pip install -r requirements.txt
.venv/bin/python -m pip check
```

Success: `pip check` prints `No broken requirements found.`

## Step 3: Download the dataset

Skip this step if `artifacts/local/relay-data-v1/relay-split-v1.zip` and `Monitoring-Dataset/` already exist.

The archive `IoV_data.zip` (20 MB) is in the Google Drive folder
https://drive.google.com/drive/folders/1trSuhOf7YBum1YOGL08nO4AsjZ3pLwT8 . Its paths are relative to the
repository root. Download, check the hash, and extract it in the repository root:

macOS / Linux:

```bash
curl -L -o IoV_data.zip "https://drive.usercontent.google.com/download?id=1aaJqpyzAcjazwohtGy1-sJd0KB6B2t10&export=download&confirm=t"
shasum -a 256 IoV_data.zip   # must be a2654431361e3365d22c0f4e6edb8336ea97accc5e42c5f4f3453f6cb419eb1e
unzip -o IoV_data.zip && rm IoV_data.zip
```

Windows PowerShell:

```powershell
Invoke-WebRequest -Uri "https://drive.usercontent.google.com/download?id=1aaJqpyzAcjazwohtGy1-sJd0KB6B2t10&export=download&confirm=t" -OutFile IoV_data.zip
(Get-FileHash IoV_data.zip -Algorithm SHA256).Hash   # must be A2654431361E3365D22C0F4E6EDB8336EA97ACCC5E42C5F4F3453F6CB419EB1E
Expand-Archive IoV_data.zip -DestinationPath . -Force; Remove-Item IoV_data.zip
```

Success: `artifacts/local/relay-data-v1/relay-split-v1.zip` and `Monitoring-Dataset/medium_train_sft.jsonl`
exist. If the download is an HTML page or the hash differs, ask the user to download `IoV_data.zip` from
the folder link in a browser and place it in the repository root, then extract it as above. If the
dataset cannot be obtained, continue anyway: checks 1–4 below still run (check 2 then reports
`skipped=2`), but check 5 (the demo) and the optional worked-trace run need the dataset; report them
as not run.

The second archive in that folder, `IoV_local_artifacts.zip` (153 MB, raw outputs of old development
runs), is not needed for any check. Do not download it unless the user asks.

## Step 4: Verify

Below, `PY` means `.venv/bin/python` on macOS/Linux and `.venv\Scripts\python.exe` on Windows.
Run from the project root.

| # | Command | Pass condition |
|---|---|---|
| 1 | `PY scripts/check_environment.py --output artifacts/local/environment.json` | Prints `Dependencies ready: True` (`Ollama: unavailable` is expected and fine) |
| 2 | `PY -m unittest discover -s tests` | `Ran 180 tests` and `OK` (`OK (skipped=2)` if the dataset is missing) |
| 3 | `PY scripts/t17_generate_results.py --tables-only --output-dir artifacts/local/repro_tables` | Prints `T17_TABLES_ONLY_GENERATION_COMPLETE_OK`; every `artifacts/local/repro_tables/tables/*.md` is identical to the same file in `artifacts/results_t17/tables/`; the `.csv` files match after ignoring CR line endings |
| 4 | `PY scripts/run_sample_diagnosis.py --output artifacts/local/sample.json` | Six `SYNTH_*` lines with `1e-6_roles=4/4 tamper_guard=True` |
| 5 (needs dataset) | `PY scripts/run_demo.py --no-live --no-browser --port 8000` (start in the background, wait until it prints `Demo ready`, request `http://127.0.0.1:8000/`, then stop it) | Four lines `repro=OK ... mismatches=0`, and HTTP 200 |

Comparing tables (check 3):
- macOS/Linux: `for f in artifacts/local/repro_tables/tables/*.md; do cmp "$f" "artifacts/results_t17/tables/$(basename "$f")"; done` (no output means identical).
- Windows PowerShell: `Get-ChildItem artifacts\local\repro_tables\tables\*.md | ForEach-Object { if ((Get-FileHash $_).Hash -ne (Get-FileHash "artifacts\results_t17\tables\$($_.Name)").Hash) { "DIFF $($_.Name)" } }`

Optional, needs the dataset (about 2 minutes): `PY scripts/t17_generate_results.py --output-dir artifacts/local/repro_full`
also regenerates figures 1–4 and the worked traces. Per-specialist probabilities print as `n/a` in
the regenerated traces, and Figure 5 is skipped, because those need cluster prediction files that are
not included. This is expected.

## Step 5: Report to the user

Tell the user:
- which Python version and OS you used, and whether the dataset was downloaded,
- the result of each check above (pass/fail, with the error output for any failure),
- how to start the demo themselves:
  activate the environment (`source .venv/bin/activate`, or `.venv\Scripts\Activate.ps1` on Windows)
  and run `python scripts/run_demo.py --no-live`, which opens http://127.0.0.1:8000/.

## Known issues and fixes

| Symptom | Cause / fix |
|---|---|
| `No matching distribution found` during install | Python version outside 3.11–3.12; recreate `.venv` with 3.11 or 3.12 |
| PowerShell "running scripts is disabled" | Use `powershell -ExecutionPolicy Bypass -File ...` or `Set-ExecutionPolicy -Scope Process Bypass` |
| `ensurepip is not available` on Linux | Install the distro's venv package (`python3.12-venv`) |
| Demo `Address already in use` | Choose another `--port` |

## Project map (for answering questions)

- `iov_diagnosis/`: library. `evidence.py` (allowlisted evidence projection and role views),
  `specialists.py` / `single.py` (LLM specialists and single-agent baseline), `review.py` (citation
  verifier), `decision.py` (arbiter decision rule), `workflow.py` / `collaborate.py` (collaborative
  workflow), `threshold.py` (B1), `random_forest.py` (B2), `scoring.py`, `ledger.py` (MockLedger).
- `scripts/t17_generate_results.py`: builds all final tables, figures and worked traces from the
  saved sealed-test outputs in `artifacts/test_frozen/` and `artifacts/dev/t41_final_142_35/`.
- `demo/`: offline demo; `scripts/run_demo.py` launches it.
- `configs/evidence_contract.json`: the observable-field allowlist (labels never reach inference).
- `artifacts/freeze/`: hashes of every model and threshold, locked before any test data was evaluated.
- Data: `artifacts/local/relay-data-v1/relay-split-v1.zip` (relay-grouped partitions read by the code),
  derived from the course-supplied `Monitoring-Dataset/`; both come from `IoV_data.zip` on Google Drive.
- `paper/`: final report; `paper/build_final_report.py` rebuilds it from `paper/figures/` (needs Chrome or Edge).
