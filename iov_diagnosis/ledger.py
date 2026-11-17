"""Idempotent in-memory simulated ledger with caller-supplied window rewards."""

from copy import deepcopy
from decimal import Decimal, InvalidOperation
import hashlib
import json
from threading import RLock


class MockLedger:
    def __init__(self, reputation_penalty=0.1):
        penalty = Decimal(str(reputation_penalty))
        if not penalty.is_finite() or not 0 <= penalty <= 1:
            raise ValueError("Reputation penalty must be between zero and one")
        self.penalty = penalty
        self.accounts = {}
        self.events = {}
        self._lock = RLock()

    def apply(self, event_id, relay_id, diagnosis, reward, execution_status="completed"):
        with self._lock:
            return self._apply(event_id, relay_id, diagnosis, reward, execution_status)

    def _apply(self, event_id, relay_id, diagnosis, reward, execution_status):
        try:
            reward = Decimal(str(reward)).normalize()
        except InvalidOperation as error:
            raise ValueError("Reward must be a finite nonnegative number") from error
        if not reward.is_finite() or reward < 0 or diagnosis not in ("benign", "malicious", "insufficient_evidence", None):
            raise ValueError("Invalid ledger reward or diagnosis")
        if not isinstance(event_id, str) or not isinstance(relay_id, str) or not event_id or not relay_id or (execution_status == "completed" and diagnosis is None):
            raise ValueError("Ledger event requires identifiers and a completed diagnosis")
        payload = [relay_id, diagnosis, str(reward), execution_status]
        signature = hashlib.sha256(json.dumps(payload).encode()).hexdigest()
        if event_id in self.events:
            if self.events[event_id]["signature"] != signature:
                raise ValueError("Conflicting retry for the same ledger event")
            return deepcopy(self.events[event_id])
        account = self.accounts.get(relay_id, {"reputation": Decimal("1"), "payment": Decimal("0")})
        penalize = execution_status == "completed" and diagnosis == "malicious"
        reputation_loss = min(account["reputation"], self.penalty) if penalize else Decimal("0")
        paid = Decimal("0") if penalize else reward
        if execution_status != "completed":
            paid = Decimal("0")
        event = {"event_id": event_id, "relay_id": relay_id, "diagnosis": diagnosis,
                 "execution_status": execution_status, "signature": signature,
                 "reputation_loss": str(reputation_loss), "payment_withheld": str(reward if penalize else 0),
                 "payment_earned": str(paid), "rediagnose": diagnosis == "insufficient_evidence" or execution_status != "completed"}
        self.accounts[relay_id] = {"reputation": account["reputation"] - reputation_loss, "payment": account["payment"] + paid}
        self.events[event_id] = event
        return deepcopy(event)


def wrongful_loss(events, truth_by_event):
    """Evaluation-side aggregation only; the ledger does not receive ground truth."""
    reputation, payment = Decimal("0"), Decimal("0")
    seen = set()
    for event in events:
        if event["event_id"] in seen:
            raise ValueError("Duplicate event in wrongful-loss accounting")
        seen.add(event["event_id"])
        if truth_by_event[event["event_id"]] not in ("benign", "malicious", "insufficient_evidence"):
            raise ValueError("Unknown ledger scoring label")
        if truth_by_event[event["event_id"]] == "benign":
            reputation += Decimal(event["reputation_loss"])
            payment += Decimal(event["payment_withheld"])
    return {"reputation_lost": str(reputation), "payment_withheld": str(payment)}
