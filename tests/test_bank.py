import json
from pathlib import Path
import subprocess
import sys
import unittest
from dataclasses import FrozenInstanceError

from bank_mockhouse import Bank, ReplayConflict, InvalidTransition
from bank_mockhouse.cli import run

ROOT = Path(__file__).resolve().parents[1]


class BankTests(unittest.TestCase):
    def setUp(self):
        self.b = Bank(5)
        self.b.add_account("buyer", "INR", 1000)
        self.b.add_account("seller", "INR", 50)
        self.b.request_consent("c", "buyer", "seller", "INR", 900, 10)

    def grant(self):
        self.b.decide("c", True)

    def pay(self, key="p", amount=900, currency="INR", consent="c"):
        return self.b.initiate(key, consent, amount, currency)

    def assert_balances(self, debtor=1000, creditor=50):
        self.assertEqual(self.b.account("buyer").balance_minor, debtor)
        self.assertEqual(self.b.account("seller").balance_minor, creditor)

    def test_pending_rejects_without_balance_change(self):
        self.assertEqual(self.pay().reason, "consent_pending")
        self.assert_balances()

    def test_grant_settles_and_conserves(self):
        self.grant()
        self.assertEqual(self.pay().status, "settled")
        self.assert_balances(100, 950)
        self.assertEqual(self.b.consent("c").state, "used")

    def test_replay_after_expiry_unchanged(self):
        self.grant()
        p = self.pay()
        self.b.advance(100)
        self.assertEqual(self.pay(), p)
        self.assert_balances(100, 950)

    def test_replayed_failure_not_retried(self):
        p = self.pay()
        self.grant()
        self.assertEqual(self.pay(), p)
        self.assert_balances()
        self.assertEqual(self.pay("retry").status, "settled")
        self.assert_balances(100, 950)

    def test_conflicting_replay(self):
        self.grant()
        self.pay()
        for changes in ({"amount": 800}, {"currency": "USD"}, {"consent": "other"}):
            with self.subTest(changes=changes), self.assertRaises(ReplayConflict):
                self.pay(**changes)
        self.assert_balances(100, 950)

    def test_used_consent_rejects_new_id(self):
        self.grant()
        self.pay()
        self.assertEqual(self.pay("different").reason, "consent_used")
        self.assert_balances(100, 950)

    def test_denial_terminal(self):
        self.b.decide("c", False)
        self.assertEqual(self.pay().reason, "consent_denied")
        with self.assertRaises(InvalidTransition):
            self.grant()
        self.assert_balances()

    def test_revocation_terminal(self):
        self.grant()
        self.b.revoke("c")
        self.assertEqual(self.pay().reason, "consent_revoked")
        self.assert_balances()

    def test_pending_revocation(self):
        self.b.revoke("c")
        with self.assertRaises(InvalidTransition):
            self.grant()

    def test_expiry_boundary(self):
        self.grant()
        self.b.advance(10)
        self.assertEqual(self.pay().reason, "consent_expired")
        self.assert_balances()

    def test_before_expiry(self):
        self.grant()
        self.b.advance(9)
        self.assertEqual(self.pay().status, "settled")

    def test_expired_pending_decision_fails(self):
        self.b.advance(10)
        with self.assertRaises(InvalidTransition):
            self.grant()

    def test_wrong_currency_and_excess_do_not_consume(self):
        self.grant()
        self.assertEqual(self.pay("a", currency="USD").reason, "currency_mismatch")
        self.assertEqual(self.pay("b", amount=901).reason, "amount_exceeds_limit")
        self.assert_balances()
        self.assertEqual(self.pay("good").status, "settled")

    def test_insufficient_funds(self):
        self.b.request_consent("big", "buyer", "seller", "INR", 1200, 12)
        self.b.decide("big", True)
        self.assertEqual(self.pay(amount=1200, consent="big").reason, "insufficient_funds")
        self.assertEqual(self.b.consent("big").state, "granted")
        self.assert_balances()

    def test_unknown_consent(self):
        self.assertEqual(self.pay(consent="unknown").reason, "unknown_consent")
        self.assert_balances()

    def test_invalid_amounts(self):
        self.grant()
        for x in (0, -1, 1.5, True, "1", 10**15+1):
            with self.subTest(x=x), self.assertRaises(ValueError):
                self.pay(amount=x)
        self.assert_balances()
        self.assertEqual(self.b.snapshot()["payments"], [])

    def test_clock_monotonic(self):
        with self.assertRaises(ValueError):
            self.b.advance(4)
        self.assertEqual(self.b.now, 5)

    def test_duplicate_and_self_transfer(self):
        with self.assertRaises(ValueError):
            self.b.add_account("buyer", "INR", 999)
        with self.assertRaises(ValueError):
            self.b.request_consent("self", "buyer", "buyer", "INR", 10, 11)
        with self.assertRaises(ValueError):
            self.b.request_consent("c", "buyer", "seller", "INR", 10, 11)
        self.assert_balances()

    def test_account_currency_mismatch(self):
        self.b.add_account("usd", "USD", 0)
        with self.assertRaises(ValueError):
            self.b.request_consent("cross", "buyer", "usd", "INR", 500, 10)

    def test_balance_overflow_is_rejected(self):
        self.b.add_account("full", "INR", 10**15)
        self.b.request_consent("overflow", "buyer", "full", "INR", 1, 10)
        self.b.decide("overflow", True)
        self.assertEqual(self.pay(consent="overflow", amount=1).reason, "balance_limit")
        self.assert_balances()
        self.assertEqual(self.b.account("full").balance_minor, 10**15)

    def test_records_are_immutable(self):
        with self.assertRaises(FrozenInstanceError):
            self.b.account("buyer").balance_minor = 0

    def test_fixture_cli(self):
        path = ROOT / "examples" / "daily-consent.json"
        result = subprocess.run([sys.executable, "-m", "bank_mockhouse", str(path)],
                                cwd=ROOT, capture_output=True, text=True, check=True)
        data = json.loads(result.stdout)
        self.assertEqual(data["outcomes"][3]["reason"], "consent_pending")
        self.assertEqual(data["outcomes"][3], data["outcomes"][5])
        self.assertEqual(data["outcomes"][6], data["outcomes"][7])
        self.assertEqual(data["outcomes"][8], {"error": "ReplayConflict"})
        self.assertEqual([a["balance_minor"] for a in data["snapshot"]["accounts"]], [25000, 25000])
        self.assertEqual(len(data["snapshot"]["payments"]), 3)
        self.assertEqual(data["outcomes"][10]["reason"], "consent_used")

    def test_invalid_operation(self):
        with self.assertRaises(ValueError):
            run({"now": 0, "steps": [{"op":"snapshot", "args":{}}]})

    def test_expected_error_is_required(self):
        with self.assertRaises(ValueError):
            run({"now": 0, "steps": [{"op":"advance", "args":{"now":1}, "expect_error":"ReplayConflict"}]})


if __name__ == "__main__":
    unittest.main()
