# Bank Mockhouse

A small, deterministic fictional bank for testing payment-initiation integrations without credentials, network calls or real money. It is a library and local JSON scenario runner, not an implementation of any bank's API.

When onboarding a payment provider, teams need to answer questions such as "what happens if consent expires while a request is retrying?" without touching production accounts. Mockhouse gives developers an inspectable state machine with an explicit clock and exact integer balance changes.

## Quick start

Python 3.11+; no runtime dependencies.

```sh
python -m bank_mockhouse examples/daily-consent.json
python -m unittest discover -s tests -v
```

Optional installation: `python -m pip install .` then `bank-mockhouse examples/daily-consent.json`. Installation requires setuptools; the source entry point requires only Python.

The example seeds a fictional buyer with INR 50,000 minor units (₹500), and a seller with zero. Pending consent rejects the first request. Granting consent does not retroactively turn an old rejected request into a payment. A new request settles 25,000 minor units (₹250); exact replay returns the original result, a conflicting replay fails, and a later attempt cannot reuse the spent consent. Final balances are 25,000 each. No actual money moves.

## Embeddable API

```python
from bank_mockhouse import Bank
bank = Bank(now=0)
bank.add_account("test_buyer", "INR", 50000)
bank.add_account("test_seller", "INR", 0)
bank.request_consent("c1", "test_buyer", "test_seller", "INR", 25000, expires_at=10)
bank.decide("c1", True)  # simulated user decision
result = bank.initiate("p1", "c1", 25000, "INR")
assert result.status == "settled"
assert bank.initiate("p1", "c1", 25000, "INR") == result
assert bank.account("test_buyer").balance_minor == 25000
```

## Model

- Consent is bound to a debtor, creditor, currency, positive amount ceiling and exclusive expiry. It begins pending; simulated decisions can grant or deny it, and pending/granted consent can be revoked.
- At logical time greater than or equal to expiry, any pending/granted consent is expired. The clock cannot move backwards. Used, denied and revoked states are terminal.
- Only a granted, unexpired, unused consent with sufficient balance, matching currency and amount within the ceiling can settle. Settlement atomically updates the two **mock** balances in a single-threaded run and consumes consent even for an amount below its ceiling.
- The request ID is global within one Bank instance. Exact repeats of validly shaped requests return the original outcome including its timestamp, even if state changes. A conflicting payload raises ReplayConflict. Rejections are recorded; a different request ID is required to test a later attempt.
- Input validation fails before payment records or balances change. Transition errors and conflict errors are distinct from business rejections.
- Balances and amounts are integer minor units; each amount and balance is bounded by 10^15. Currency strings are syntactic three-letter uppercase labels, not a currency registry or exchange rate implementation.

## Scenario JSON

Top-level fields: `now` (logical nonnegative seconds) and `steps` (list). Each step has `op` and `args`; optional `expect_error` is either ReplayConflict or InvalidTransition. Supported operations are account/add_account, consent/request_consent, decide, revoke, advance and initiate. See the synthetic JSON in examples for parameter names. The runner emits results and a sorted snapshot. Unexpected errors return exit code 2, with no partial report. Input size and step count are bounded. Start a new scenario to reset state.

## Scope and limits

Technical preview v0.1: an in-memory, single-process, single-threaded model, no HTTP server, persistence, concurrent transactions, authentication, real bank protocol, FX, refund, chargeback, reversal, or asynchronous network/clearing simulation. Immediate mock settlement is a chosen simplification, not evidence of real settlement finality. Consent is a state-machine test fixture, not legal consent, and not a security mechanism. Never use real identifiers, bank records, credentials or transaction data. Not production payment infrastructure, certification or compliance assurance.

Licensed Apache-2.0. Contributions that add deterministic edge cases are welcome.
