import random
import unittest
from datetime import datetime

from core.compliance import ComplianceGate
from core.triage import InterventionType, triage_payment
from run_batch import DATA_PATH, build_summary, load_records, process_transaction
from core.audit import AuditStore


class ComplianceTests(unittest.TestCase):
    def test_opt_out_blocks_contact(self):
        result = ComplianceGate("txn-test", opted_out=True).check_can_contact(
            datetime(2026, 8, 27, 14)
        )
        self.assertFalse(result.allowed)
        self.assertEqual(result.rule, "opt_out")

    def test_attempt_limit_blocks_contact(self):
        result = ComplianceGate("txn-test", prior_attempts=3).check_can_contact(
            datetime(2026, 8, 27, 14)
        )
        self.assertFalse(result.allowed)
        self.assertEqual(result.rule, "max_attempts")

    def test_outside_hours_blocks_contact(self):
        result = ComplianceGate("txn-test").check_can_contact(
            datetime(2026, 8, 27, 20)
        )
        self.assertFalse(result.allowed)
        self.assertEqual(result.rule, "contact_hours")

    def test_dispute_intent_blocks_auto_retry(self):
        result = ComplianceGate("txn-test").can_auto_retry("dispute")
        self.assertFalse(result.allowed)
        self.assertEqual(result.rule, "dispute_block")


class TriageTests(unittest.TestCase):
    def test_dispute_persona_escalates(self):
        result = triage_payment({
            "transaction_id": "txn-test",
            "customer_persona": "disputes_charge",
            "failure_reason": "insufficient_funds",
            "opted_out_of_contact": "no",
            "prior_contact_attempts": "0",
        })
        self.assertTrue(result.eligible_for_contact)
        self.assertEqual(result.intervention_type, InterventionType.HUMAN_ESCALATION)
        self.assertIn("human review", result.rationale)

    def test_opt_out_precedes_strategy(self):
        result = triage_payment({
            "transaction_id": "txn-test",
            "customer_persona": "cooperative",
            "failure_reason": "bank_timeout",
            "opted_out_of_contact": "yes",
            "prior_contact_attempts": "0",
        })
        self.assertFalse(result.eligible_for_contact)
        self.assertEqual(result.intervention_type, InterventionType.NO_CONTACT)
        self.assertEqual(result.block_reason, "opted_out")


class BatchTests(unittest.TestCase):
    def test_dataset_loads_from_module_path(self):
        records = load_records(DATA_PATH)
        self.assertEqual(len(records), 60)

    def test_seeded_results_and_summary_balance(self):
        records = load_records(DATA_PATH)
        random.seed(42)
        store = AuditStore()
        results = [process_transaction(record, store) for record in records]
        summary = build_summary(results, records)

        self.assertEqual(summary["total_transactions"], 60)
        self.assertEqual(summary["counts"], {"recovered": 41, "escalated": 3, "stopped": 16})
        self.assertEqual(
            sum(summary["counts"].values()), summary["total_transactions"]
        )
        self.assertEqual(
            sum(event.action == "contact_attempt" for trail in store.trails.values() for event in trail.events),
            81,
        )


if __name__ == "__main__":
    unittest.main()
