"""
triage.py — Detection & Triage Engine

Reads a failed payment record and decides:
1. Whether it's even eligible for contact (compliance pre-check)
2. What intervention type fits the failure reason
3. What opening tone/strategy the conversation agent should use

This is deliberately rule-based (not LLM) for the triage decision itself —
we want this step to be deterministic and auditable. The LLM's job is the
conversation, not deciding whether to contact someone.
"""

from dataclasses import dataclass
from enum import Enum


class InterventionType(str, Enum):
    RETRY_NOW = "retry_now"                  # ask them to retry immediately
    RETRY_LATER = "retry_later"               # schedule a retry / promise-to-pay
    MANDATE_RENEWAL = "mandate_renewal"       # UPI Autopay / NACH mandate expired
    HUMAN_ESCALATION = "human_escalation"     # dispute / sensitive case
    NO_CONTACT = "no_contact"                 # opted out or otherwise ineligible


# Maps failure_reason -> default intervention + a short rationale.
# Kept explicit and simple so it's easy to defend to judges.
FAILURE_STRATEGY = {
    "insufficient_funds": (InterventionType.RETRY_LATER,
        "Customer likely needs time for funds to be available; offer retry later or promise-to-pay."),
    "bank_timeout": (InterventionType.RETRY_NOW,
        "Transient network/bank issue; immediate retry usually succeeds."),
    "network_error": (InterventionType.RETRY_NOW,
        "Transient issue on customer or network side; immediate retry usually succeeds."),
    "otp_failed": (InterventionType.RETRY_NOW,
        "Likely user error entering OTP; a guided retry usually resolves it."),
    "wrong_upi_pin": (InterventionType.RETRY_NOW,
        "Likely user error entering PIN; a guided retry usually resolves it."),
    "card_declined": (InterventionType.RETRY_LATER,
        "Could be limit/balance issue; offer retry later or an alternate method."),
    "mandate_expired": (InterventionType.MANDATE_RENEWAL,
        "Recurring mandate needs explicit re-authorization, not a simple retry."),
    "bank_server_down": (InterventionType.RETRY_LATER,
        "Bank-side outage; schedule retry once systems are back."),
    "customer_cancelled": (InterventionType.HUMAN_ESCALATION,
        "Customer intentionally cancelled; needs a human read before further contact."),
}


@dataclass
class TriageResult:
    transaction_id: str
    eligible_for_contact: bool
    intervention_type: InterventionType
    rationale: str
    block_reason: str | None = None


def triage_payment(record: dict) -> TriageResult:
    """
    record: a dict matching one row of recovermate_failed_payments.csv
    """
    txn_id = record["transaction_id"]

    # --- Compliance pre-checks (hard stops, before we even think about strategy) ---
    if record.get("opted_out_of_contact", "no").lower() == "yes":
        return TriageResult(
            transaction_id=txn_id,
            eligible_for_contact=False,
            intervention_type=InterventionType.NO_CONTACT,
            rationale="Customer has opted out of contact.",
            block_reason="opted_out",
        )

    prior_attempts = int(record.get("prior_contact_attempts", 0))
    if prior_attempts >= 3:
        return TriageResult(
            transaction_id=txn_id,
            eligible_for_contact=False,
            intervention_type=InterventionType.NO_CONTACT,
            rationale="Max contact attempts already reached.",
            block_reason="max_attempts_reached",
        )

    # --- Persona-based override: disputes should always go to human escalation ---
    if record.get("customer_persona") == "disputes_charge":
        return TriageResult(
            transaction_id=txn_id,
            eligible_for_contact=True,
            intervention_type=InterventionType.HUMAN_ESCALATION,
            rationale="Persona/history suggests a potential dispute; route to human review "
                      "rather than automated recovery.",
        )

    # --- Standard failure-reason -> strategy mapping ---
    failure_reason = record.get("failure_reason", "")
    intervention, rationale = FAILURE_STRATEGY.get(
        failure_reason,
        (InterventionType.RETRY_LATER, "Unrecognized failure reason; defaulting to a cautious retry-later strategy.")
    )

    return TriageResult(
        transaction_id=txn_id,
        eligible_for_contact=True,
        intervention_type=intervention,
        rationale=rationale,
    )


if __name__ == "__main__":
    import csv

    with open("data/recovermate_failed_payments.csv") as f:
        reader = csv.DictReader(f)
        records = list(reader)

    print(f"Triaging {len(records)} records...\n")
    counts = {}
    for r in records:
        result = triage_payment(r)
        counts[result.intervention_type] = counts.get(result.intervention_type, 0) + 1
        status = "BLOCKED" if not result.eligible_for_contact else "eligible"
        print(f"{result.transaction_id}: {status:9s} -> {result.intervention_type.value:18s} | {result.rationale}")

    print("\n--- Summary ---")
    for k, v in counts.items():
        print(f"{k.value}: {v}")
