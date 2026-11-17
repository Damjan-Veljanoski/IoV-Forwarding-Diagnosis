# GPU execution

One operator manages setup, pilots, validation, frozen evaluation and results. Keep run inputs fixed during execution.

## Setup

Use Python 3.11 and the locked dependencies. Start Ollama fresh with `OLLAMA_NUM_PARALLEL` matching [configs/batch.json](configs/batch.json). Record the actual model, hardware and server settings.

```powershell
.\.venv\Scripts\python.exe scripts/check_environment.py --inference --output artifacts/setup/environment.json
```

## Development checks

Use relay_train for live pilots. Record successful and failed cases, elapsed time, token usage, context limits, truncation reported by the server, and model identity. Use at least ten cases per LLM method for the timing forecast (T12). For E4, distinguish actual elapsed time from reused first-round time.

## Validation and final evaluation

Follow [EXPERIMENT_PROTOCOL.md](EXPERIMENT_PROTOCOL.md). Declare the validation selection procedure, fit B1 and B2, prepare matching protocols and case lists, run and score validation, apply the declared selection, check readiness and publish the freeze. Final evaluation uses the planned repetitions per test partition; deterministic CPU methods run once. Keep failures in every denominator, and use each test job's exact published freeze marker.

## Run records

Keep the exact command, configuration and source hashes, archive identity, case list, environment, model identity, seed and repetition, traces, terminal records, failures and scoring outputs. Preserve completed runs and never resume them under changed inputs. [BATCH_RUNNER.md](BATCH_RUNNER.md) defines resume, concurrency, deadlines and E4 accounting.
