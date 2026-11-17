"""Point the suite at the synthetic test policy before iov_diagnosis is imported."""
import os
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent / "fixtures"
os.environ.setdefault("IOV_THRESHOLD_CONFIG", str(FIXTURES / "baselines/threshold_config.json"))
os.environ.setdefault("IOV_RF_DIR", str(FIXTURES / "baselines/random_forest"))
os.environ.setdefault("IOV_DECISION_POLICY", str(Path(__file__).resolve().parent / "fixtures/decision_policy_test.json"))
