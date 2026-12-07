#!/usr/bin/env bash
# T32 matched comparator: zero-shot qwen3.5:9b with the ft1 candidate policy on the same 300 check-half windows, so the
# ft1 comparison differs only in weights (the earlier zero-shot run used the development policy).
set -u
cd /c/Users/USER/Desktop/IoV-Fresh
.venv/Scripts/python.exe scripts/check_environment.py --config configs/diagnosis.json --inference --output artifacts/dev/ft1/environment_zeroshot.json > artifacts/local/ft1_zeroshot_env.log 2>&1
echo "environment check exit=$?"
.venv/Scripts/python.exe -m iov_diagnosis.batch --split relay_train --cases artifacts/dev/rule_candidates/baseline_check300/cases.json \
  --methods single_agent collaborative verifier_off --repeats 1 --environment artifacts/dev/ft1/environment_zeroshot.json \
  --model-config configs/diagnosis.json --policy-config artifacts/dev/ft1/policy.json \
  --output-dir artifacts/local/runs/zeroshot_candpolicy_check300 > artifacts/local/runs/zeroshot_candpolicy_check300.log 2>&1
echo "batch exit=$?"
tail -1 artifacts/local/runs/zeroshot_candpolicy_check300.log
