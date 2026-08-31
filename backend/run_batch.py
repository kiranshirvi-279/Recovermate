"""
run_batch.py — Batch Orchestrator (the core "backend" logic)

Ties together triage -> compliance -> conversation -> audit for every
record in the dataset, and produces:
  - logs/audit_trail.json     (full structured audit trail, all transactions)
  - logs/batch_summary.json   (recovery metrics for the dashboard)

Run with:  python run_batch.py
"""

import csv
import json
import os
import random
from datetime import datetime

from core.triage import triage_payment, InterventionType
from core.compliance import ComplianceGate
from core.conversation import run_conversation_turn
from core.audit import AuditStore

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_PATH = os.path.join(BACKEND_DIR, "data", "recovermate_failed_payments.csv")
AUDIT_OUT_PATH = os.path.join(BACKEND_DIR, "logs", "audit_trail.json")
SUMMARY_OUT_PATH = os.path.join(BACKEND_DIR, "logs", "batch_summary.json")

MAX_TURNS_PER_TXN = 3  # matches compliance MAX_CONTACT_ATTEMPTS
RANDOM_SEED = 42

# Batch runs (e.g. overnight cron, or a demo run at any hour) should simulate
# contact happening during allowed business hours, not depend on the real
# wall-clock time of whoever runs this script. Each simulated attempt
# advances by a few hours so repeated attempts land on different times too.
SIMULATED_START_HOUR = 10


def simulated_contact_time(attempt_number: int) -> datetime:
    base = datetime.now().replace(hour=SIMULATED_START_HOUR, minute=0, second=0, microsecond=0)
    return base.replace(hour=min(SIMULATED_START_HOUR + (attempt_number - 1) * 2, 19))


def load_records(path: str) -> list[dict]:
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def process_transaction(record: dict, store: AuditStore) -> dict:
    """
    Runs the full recovery flow for a single transaction. Returns a small
    result dict used to build the batch summary.
    """
    txn_id = record["transaction_id"]
    amount = float(record["amount_inr"])
    name = record["customer_name"]
    persona = record["customer_persona"]
    opted_out = record.get("opted_out_of_contact", "no").lower() == "yes"
    prior_attempts = int(record.get("prior_contact_attempts", 0))

    trail = store.get_trail(txn_id)
    trail.log("detected_failure",
              failure_reason=record["failure_reason"],
              amount_inr=amount,
              payment_method=record["payment_method"])

    # --- Triage ---
    triage_result = triage_payment(record)
    trail.log("triage_decision",
              eligible_for_contact=triage_result.eligible_for_contact,
              intervention_type=triage_result.intervention_type.value,
              rationale=triage_result.rationale,
              block_reason=triage_result.block_reason)

    if not triage_result.eligible_for_contact:
        trail.set_final_status("stopped")
        return {"transaction_id": txn_id, "amount": amount, "status": "stopped",
                "reason": triage_result.block_reason, "amount_recovered": 0.0}

    if triage_result.intervention_type == InterventionType.HUMAN_ESCALATION:
        trail.log("escalated_to_human", reason=triage_result.rationale)
        trail.set_final_status("escalated")
        return {"transaction_id": txn_id, "amount": amount, "status": "escalated",
                "reason": "human_escalation", "amount_recovered": 0.0}

    # --- Compliance-gated conversation loop ---
    gate = ComplianceGate(txn_id, opted_out=opted_out, prior_attempts=prior_attempts)
    prior_broken_promise = False
    recovered_amount = 0.0
    final_status = "pending"

    for attempt in range(1, MAX_TURNS_PER_TXN + 1):
        check = gate.check_can_contact(simulated_contact_time(attempt))
        trail.log("compliance_check", rule=check.rule, allowed=check.allowed, detail=check.detail)

        if not check.allowed:
            final_status = "stopped"
            break

        gate.record_contact_attempt()
        turn = run_conversation_turn(
            customer_name=name,
            persona=persona,
            intervention_type=triage_result.intervention_type,
            amount=amount,
            attempt_number=attempt,
            prior_broken_promise=prior_broken_promise,
        )
        trail.log("contact_attempt",
                  attempt_number=attempt,
                  agent_message=turn.agent_message,
                  customer_message=turn.customer_message,
                  customer_intent=turn.customer_intent)

        if turn.customer_intent == "dispute":
            trail.log("escalated_to_human", reason="Customer disputed charge mid-conversation.")
            final_status = "escalated"
            break

        if turn.customer_intent == "opt_out":
            gate.record_opt_out()
            trail.log("opt_out_recorded", detail="Customer asked to stop contact.")
            final_status = "stopped"
            break

        if turn.customer_intent == "retry_now":
            # simulate retry outcome — succeeds most of the time for a genuine retry_now intent
            import random
            success = random.random() < 0.85
            trail.log("retry_triggered", result="success" if success else "failed")
            if success:
                recovered_amount = amount
                final_status = "recovered"
                break
            else:
                prior_broken_promise = True
                continue

        if turn.customer_intent == "promise_to_pay":
            trail.log("promise_to_pay_recorded", promised_date=turn.promised_date)
            # simulate whether the promise gets kept; forgetful/price_sensitive personas
            # have a lower keep-rate, matching the persona design
            import random
            keep_rate = {"cooperative": 0.9, "forgetful": 0.6 if not prior_broken_promise else 0.85,
                         "price_sensitive": 0.55}.get(persona, 0.7)
            kept = random.random() < keep_rate
            if kept:
                trail.log("promise_kept", amount_recovered=amount)
                recovered_amount = amount
                final_status = "recovered"
                break
            else:
                gate.record_broken_promise()
                trail.log("promise_broken", detail="Customer did not pay by promised date.")
                prior_broken_promise = True
                continue

        if turn.customer_intent == "no_response":
            trail.log("no_response", attempt_number=attempt)
            continue

        if turn.customer_intent == "declined":
            trail.log("declined", detail="Customer declined to pay.")
            final_status = "stopped"
            break

    if final_status == "pending":
        final_status = "stopped"  # exhausted attempts without resolution

    trail.set_final_status(final_status)
    return {"transaction_id": txn_id, "amount": amount, "status": final_status,
            "reason": None, "amount_recovered": recovered_amount}


def build_summary(results: list[dict], all_records: list[dict]) -> dict:
    total_at_risk = sum(r["amount"] for r in results)
    total_recovered = sum(r["amount_recovered"] for r in results)
    n_total = len(results)
    n_recovered = sum(1 for r in results if r["status"] == "recovered")
    n_escalated = sum(1 for r in results if r["status"] == "escalated")
    n_stopped = sum(1 for r in results if r["status"] == "stopped")

    by_failure_reason = {}
    for rec, res in zip(all_records, results):
        reason = rec["failure_reason"]
        by_failure_reason.setdefault(reason, {"total": 0, "recovered": 0})
        by_failure_reason[reason]["total"] += 1
        if res["status"] == "recovered":
            by_failure_reason[reason]["recovered"] += 1

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "total_transactions": n_total,
        "total_amount_at_risk": round(total_at_risk, 2),
        "total_amount_recovered": round(total_recovered, 2),
        "recovery_rate_pct": round(100 * n_recovered / n_total, 1) if n_total else 0,
        "amount_recovery_rate_pct": round(100 * total_recovered / total_at_risk, 1) if total_at_risk else 0,
        "counts": {
            "recovered": n_recovered,
            "escalated": n_escalated,
            "stopped": n_stopped,
        },
        "by_failure_reason": by_failure_reason,
        "transactions": results,
    }


def main():
    random.seed(RANDOM_SEED)
    print(f"Loading records from {DATA_PATH}...")
    records = load_records(DATA_PATH)
    print(f"Loaded {len(records)} records.")

    store = AuditStore()
    results = []
    for record in records:
        result = process_transaction(record, store)
        results.append(result)
        print(f"  {result['transaction_id']}: {result['status']:10s} "
              f"(₹{result['amount']:,.0f}, recovered ₹{result['amount_recovered']:,.0f})")

    os.makedirs(os.path.dirname(AUDIT_OUT_PATH), exist_ok=True)
    audit_path = store.save(AUDIT_OUT_PATH)
    print(f"\nSaved audit trail: {audit_path}")

    summary = build_summary(results, records)
    with open(SUMMARY_OUT_PATH, "w") as f:
        json.dump(summary, f, indent=2)
    print(f"Saved batch summary: {SUMMARY_OUT_PATH}")

    print("\n=== SUMMARY ===")
    print(f"Total transactions: {summary['total_transactions']}")
    print(f"Total at risk: ₹{summary['total_amount_at_risk']:,.2f}")
    print(f"Total recovered: ₹{summary['total_amount_recovered']:,.2f}")
    print(f"Recovery rate (count): {summary['recovery_rate_pct']}%")
    print(f"Recovery rate (amount): {summary['amount_recovery_rate_pct']}%")
    print(f"Counts: {summary['counts']}")


if __name__ == "__main__":
    main()
