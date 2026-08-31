"""
audit.py — Audit Trail

Every meaningful action in the recovery flow (detection, contact attempt,
customer response, compliance check, retry trigger, final outcome) gets
logged here as a structured event. One AuditTrail per transaction; at the
end we dump everything to a single JSON file the dashboard can read.

Design choice: we log in-memory during a run and flush to disk at the end,
rather than writing line-by-line, to keep this simple for a hackathon demo.
"""

import json
import os
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any


@dataclass
class AuditEvent:
    timestamp: str
    action: str
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class AuditTrail:
    transaction_id: str
    events: list[AuditEvent] = field(default_factory=list)
    final_status: str = "pending"  # recovered / escalated / stopped / pending

    def log(self, action: str, **detail):
        self.events.append(AuditEvent(
            timestamp=datetime.now().isoformat(timespec="seconds"),
            action=action,
            detail=detail,
        ))

    def set_final_status(self, status: str):
        self.final_status = status

    def to_dict(self):
        return {
            "transaction_id": self.transaction_id,
            "final_status": self.final_status,
            "events": [asdict(e) for e in self.events],
        }


class AuditStore:
    """Holds AuditTrail objects for a whole batch run and writes them to disk."""

    def __init__(self):
        self.trails: dict[str, AuditTrail] = {}

    def get_trail(self, transaction_id: str) -> AuditTrail:
        if transaction_id not in self.trails:
            self.trails[transaction_id] = AuditTrail(transaction_id=transaction_id)
        return self.trails[transaction_id]

    def save(self, path: str):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        data = [t.to_dict() for t in self.trails.values()]
        with open(path, "w") as f:
            json.dump(data, f, indent=2)
        return path


if __name__ == "__main__":
    store = AuditStore()
    trail = store.get_trail("txn_demo1")
    trail.log("detected_failure", failure_reason="insufficient_funds", amount_inr=2450)
    trail.log("compliance_check", rule="all_checks", allowed=True)
    trail.log("contact_attempt", attempt_number=1, channel="chat",
               message_summary="Asked customer if they'd like to retry now or later.")
    trail.log("customer_response", intent="promise_to_pay", promised_date="2026-08-26")
    trail.log("follow_up_scheduled", date="2026-08-26")
    trail.set_final_status("pending")

    out = store.save("logs/demo_audit.json")
    print(f"Saved demo audit trail to {out}")
    print(json.dumps(trail.to_dict(), indent=2))
