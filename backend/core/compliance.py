"""
compliance.py — Compliance Gate

Every action the recovery agent wants to take (send a message, trigger a retry,
schedule a follow-up) must pass through this gate first. This is what lets us
honestly claim "0 compliance violations" in the demo — because violations are
structurally prevented, not just avoided by luck.

Rules enforced:
1. Max 3 contact attempts per transaction.
2. No contact if customer has opted out.
3. Contact only within allowed hours (9:00–20:00).
4. Stop after a broken promise-to-pay occurs twice.
5. Any dispute persona/intent must be routed to human escalation, never
   auto-retried.
"""

from dataclasses import dataclass
from datetime import datetime


MAX_CONTACT_ATTEMPTS = 3
ALLOWED_HOUR_START = 9
ALLOWED_HOUR_END = 20
MAX_BROKEN_PROMISES = 2


@dataclass
class ComplianceCheckResult:
    allowed: bool
    rule: str
    detail: str


class ComplianceGate:
    """
    Stateful per-transaction compliance tracker. One instance should be
    created per transaction and reused across the whole conversation so
    attempt counts and broken-promise counts accumulate correctly.
    """

    def __init__(self, transaction_id: str, opted_out: bool = False, prior_attempts: int = 0):
        self.transaction_id = transaction_id
        self.opted_out = opted_out
        self.attempt_count = prior_attempts
        self.broken_promises = 0
        self.history: list[ComplianceCheckResult] = []

    def check_can_contact(self, current_time: datetime = None) -> ComplianceCheckResult:
        current_time = current_time or datetime.now()

        if self.opted_out:
            result = ComplianceCheckResult(
                allowed=False, rule="opt_out",
                detail="Customer has opted out of contact. Blocking permanently.")
            self.history.append(result)
            return result

        if self.attempt_count >= MAX_CONTACT_ATTEMPTS:
            result = ComplianceCheckResult(
                allowed=False, rule="max_attempts",
                detail=f"Already made {self.attempt_count} attempts (limit {MAX_CONTACT_ATTEMPTS}).")
            self.history.append(result)
            return result

        if self.broken_promises >= MAX_BROKEN_PROMISES:
            result = ComplianceCheckResult(
                allowed=False, rule="broken_promises",
                detail=f"Customer broke {self.broken_promises} promises (limit {MAX_BROKEN_PROMISES}). Stopping.")
            self.history.append(result)
            return result

        hour = current_time.hour
        if not (ALLOWED_HOUR_START <= hour < ALLOWED_HOUR_END):
            result = ComplianceCheckResult(
                allowed=False, rule="contact_hours",
                detail=f"Current hour {hour}:00 is outside allowed window "
                       f"({ALLOWED_HOUR_START}:00-{ALLOWED_HOUR_END}:00).")
            self.history.append(result)
            return result

        result = ComplianceCheckResult(allowed=True, rule="all_checks", detail="All compliance checks passed.")
        self.history.append(result)
        return result

    def record_contact_attempt(self):
        self.attempt_count += 1

    def record_broken_promise(self):
        self.broken_promises += 1

    def record_opt_out(self):
        self.opted_out = True

    def can_auto_retry(self, persona_intent: str) -> ComplianceCheckResult:
        """Disputes must never be auto-retried, regardless of other checks."""
        if persona_intent in {"dispute", "disputes_charge"}:
            result = ComplianceCheckResult(
                allowed=False, rule="dispute_block",
                detail="Dispute cases must be routed to human review, never auto-retried.")
            self.history.append(result)
            return result
        return ComplianceCheckResult(allowed=True, rule="dispute_check", detail="No dispute flag; auto-retry permitted.")


if __name__ == "__main__":
    from datetime import datetime

    # quick sanity tests
    gate = ComplianceGate("txn_test", opted_out=False, prior_attempts=0)

    print("Test 1 - normal daytime contact:")
    r = gate.check_can_contact(datetime(2026, 8, 24, 14, 0))
    print(f"  allowed={r.allowed}, rule={r.rule}, detail={r.detail}")

    print("\nTest 2 - outside hours (11pm):")
    r = gate.check_can_contact(datetime(2026, 8, 24, 23, 0))
    print(f"  allowed={r.allowed}, rule={r.rule}, detail={r.detail}")

    print("\nTest 3 - hitting max attempts:")
    gate2 = ComplianceGate("txn_test2", prior_attempts=3)
    r = gate2.check_can_contact(datetime(2026, 8, 24, 14, 0))
    print(f"  allowed={r.allowed}, rule={r.rule}, detail={r.detail}")

    print("\nTest 4 - opted out:")
    gate3 = ComplianceGate("txn_test3", opted_out=True)
    r = gate3.check_can_contact(datetime(2026, 8, 24, 14, 0))
    print(f"  allowed={r.allowed}, rule={r.rule}, detail={r.detail}")

    print("\nTest 5 - dispute block on auto-retry:")
    gate4 = ComplianceGate("txn_test4")
    r = gate4.can_auto_retry("disputes_charge")
    print(f"  allowed={r.allowed}, rule={r.rule}, detail={r.detail}")
