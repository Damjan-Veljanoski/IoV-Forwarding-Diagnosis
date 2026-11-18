#!/usr/bin/env bash
# T32 (Windows Git Bash): import the ft1 Q4_K_M GGUF into Ollama, run the declared batch on the 300 relay_train
# check-half windows with the candidate policy, and score it with scripts/ft1_eval.py.
set -u
cd /c/Users/USER/Desktop/IoV-Fresh
O="/c/Users/USER/AppData/Local/Programs/Ollama/ollama.exe"
sed 's/qwen35-base-old-q4_k_m.gguf/ft1-q4_k_m.gguf/' artifacts/local/ollama_import/Modelfile.base_old > artifacts/local/ollama_import/Modelfile.ft1
(cd artifacts/local/ollama_import && "$O" create iov-qwen35-ft1 -f Modelfile.ft1) > artifacts/local/ft1_ollama_create.log 2>&1
echo "ollama create exit=$?"
.venv/Scripts/python.exe scripts/check_environment.py --config artifacts/dev/ft1/model.json --inference --output artifacts/dev/ft1/environment.json > artifacts/local/ft1_env.log 2>&1
echo "environment check exit=$?"
.venv/Scripts/python.exe -m iov_diagnosis.batch --split relay_train --cases artifacts/dev/rule_candidates/baseline_check300/cases.json \
  --methods single_agent collaborative verifier_off --repeats 1 --environment artifacts/dev/ft1/environment.json \
  --model-config artifacts/dev/ft1/model.json --policy-config artifacts/dev/ft1/policy.json \
  --output-dir artifacts/local/runs/ft1_check300 > artifacts/local/runs/ft1_check300.log 2>&1
echo "batch exit=$?"
tail -1 artifacts/local/runs/ft1_check300.log
.venv/Scripts/python.exe scripts/ft1_eval.py --run-dir artifacts/local/runs/ft1_check300 --output artifacts/dev/ft1/eval_report.json
echo "eval exit=$?"
