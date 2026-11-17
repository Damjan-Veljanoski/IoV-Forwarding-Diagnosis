# T19 local demo and saved workflow playback

17 November 2026. The laptop implementation is ready. It captures a training demonstration through the existing T09 entry point and builds a standalone HTML replay. Four mock capture paths and an interactive three-case gallery were rehearsed on the laptop; **Osama's live-model demonstration/rehearsal and the actual presentation slide version remain required before T19 is Done**. No real model performance is claimed by the mock gallery.

## Run the local mock demonstration

Use a new destination, from the repository root:

```powershell
.\.venv\Scripts\python.exe scripts/demo.py run --mode mock --case-id MEDIUM_01210 --mock-reports artifacts/decision/controlled_reports.json --output-dir artifacts/local/T19-mock
```

Open artifacts/local/T19-mock/replay/index.html in a browser. It needs no server, dataset archive, model connection or installation once exported. The page embeds its bounded data/CSS/JavaScript and permits no page network requests. Previous/Next, the slider, Play/Pause and the case selector show the saved sequence. The controls also work with normal keyboard focus; the range supports its native arrow keys.

Capture outputs are source/ (the original T09 bundle), replay/ (index.html, replay.json, demo_manifest.json), capture.log and capture_manifest.json. The source entry point uses medium_train only. No test inference or scoring is added by this wrapper. Scripts/demo.py, assets/demo/* and configs/demo.json sit outside inference fingerprints; current prompts/model/policy/limits and frozen validation identities are unchanged.

Run the complete integration/browser rehearsal with:

```powershell
.\.venv\Scripts\python.exe scripts/verify_demo.py
```

This creates fresh ignored local captures for supported reports, voluntary abstention, service failure and correction/debate with unsupported-score rollback. The gallery combines correction/rollback, completed insufficient_evidence and execution failure over the same training window with explicitly synthetic responses. It does not present these as three independently measured diagnoses or ground-truth case studies. [Verification](artifacts/demo/verification.json) gives exact commands/run IDs, source hashes and the generated gallery location. Browser QA uses a fresh hidden Edge profile, tests controls/desktop/mobile layout and retains screenshots locally. Its existing locked websockets dependency is for QA, not for viewing the exported page.

## Replay existing standalone or batch cases

```powershell
.\.venv\Scripts\python.exe scripts/demo.py replay --run-dir artifacts/local/T09-live --output-dir artifacts/local/T19-live-replay
```

Repeated --run-dir flags create an offline gallery (maximum eight cases). Source bundles must have the original T09 run_manifest.json and trace.json/prediction.json/reports.json. The exporter checks their exact hashes, case/run/origin/status agreement, final decision/report agreement and attempt/event consistency. Unknown trace versions or uncommitted/partial bundles are refused. Output must be new and separate from source directories. Source files are never rewritten.

For a committed collaborative or verifier_off terminal in a T10 batch:

```powershell
.\.venv\Scripts\python.exe scripts/demo.py replay --batch-dir artifacts/local/T13-runs/medium_validation_gpu --case-key CASE_KEY_SHA256 --output-dir artifacts/local/T19-batch-replay
```

Replace CASE_KEY_SHA256 with the full record filename stem from records/. The exporter checks the registered case/method/repetition, committed terminal and outcome, trace hash and identity. Other methods are not presented as a four-specialist workflow. Neutral verifier-off weights and empty passed-peer lists remain explicit; saved own-view changed-score guard checks are displayed separately. A batch may still be running on other cases while an immutable committed terminal is replayed. An interrupted checkpoint without a completed workflow cannot be promoted to a committed replay; retain its original artifacts for diagnosis.

The replay shows actual source references, measured values, units, provenance, unavailable loss timing/packet identities and causal coverage from saved tool views. It displays own-cause scores/confidence, recorded citation checks, correction dispositions, frozen peer context, accepted/discarded revisions, cause support, benign-assessment/witness gates and the final simulated ledger event. A failed execution has no diagnosis; a completed uncertain diagnosis remains insufficient_evidence. The page does not turn missing usage into measured zero or simulate real payments.

Only selected evidence/report/decision fields are exported. Raw model requests, prompts, response/thinking fields, arbitrary metadata and hidden truth are not included. Source citation values retain their precision; summary display rounding does not alter the saved data. JSON/text is escaped into an inert template, rendered via textContent and protected by inline-asset CSP hashes. Keep exports/traces/screenshots under ignored artifacts/local because they can contain course observations. Transfer restricted data only under the existing course-access rules.

This is playback of a recorded execution, not a new model run or recomputation under today's policy. Hash checks establish consistency with the supplied manifest, not remote authenticity or diagnostic correctness. Independent report re-evaluation remains a separate iov_diagnosis.review operation with the original case/policy; it is not a substitute for replaying every model/correction/debate call.

## Osama's live command and rehearsal

After pulling the fixed demo revision, use saved live T09 bundles for an offline rehearsal while the GPU is busy. For a fresh live training capture, schedule it between long GPU batches and run:

```powershell
.\.venv\Scripts\python.exe scripts/demo.py run --mode live --case-id MEDIUM_01210 --environment artifacts/local/gpu-environment.json --output-dir artifacts/local/T19-live
```

Live mode requires the passed environment record for the configured model and refuses mock inputs. It delegates to the unchanged CLI and records actual source/config/archive/prompt/model/environment references. No model is downloaded or changed. Future final-configuration demonstrations can pass --config, --workflow and --policy explicitly. Do not assume the model will return the mock gallery's verdict or take a particular branch.

Configs/demo.json versions the playback limits and a 420s parent capture deadline. The existing workflow still enforces its own budgets. A local process timeout retains the capture record and any partial source checkpoints, exports no committed replay and cannot certify remote GPU cancellation. Replay never writes to the ledger; source inference's ledger is simulated and case-local.

CLI outcomes:

- replay exits 0 when a valid saved run was exported, including a correctly recorded failed execution. This does not convert it into a successful diagnosis.
- run exits 0 only for a completed captured workflow; a failed workflow exits 1 and still has a replay if the original bundle committed correctly.
- Invalid/tampered/over-limit sources or incomplete capture exit 1. Existing directories are never overwritten.

Osama closes the remaining execution portion without approval pauses after recording:

1. The actual operator, fixed revision, environment/model identity and live capture/replay artifact hashes.
2. A walkthrough from input/tool views through own reports, citation checks, any correction/debate and final verdict, with an uncertain or failure replay. Existing v2 live traces can supply branches the new case does not naturally trigger.
3. Observed rehearsal timing, any failure/limitation, and the exact presentation deck path/version or SHA-256 used. No slide deck was used in the laptop mock rehearsal, so that evidence is pending.
4. The updated task row and dated project log. Preserve real-model evidence separately from the mock rehearsal and link any screenshots/recordings under the permitted sharing rules.

T19's laptop work does not cancel the outstanding T13 final-configuration decisions/freeze. Keep those actual prerequisites and ongoing GPU work intact.
