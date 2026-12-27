"""Deterministic, single-threaded payment consent and settlement sandbox."""
from dataclasses import dataclass, replace
import re


class ReplayConflict(ValueError):
    """An existing request key was reused for different input."""


class InvalidTransition(ValueError):
    """The requested consent transition is not allowed."""


def _id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("identifier must be 1–64 ASCII letters, digits, underscores or hyphens")
    return value


def _integer(value, *, minimum=0):
    if type(value) is not int or not minimum <= value <= 10**15:
        raise ValueError("integer outside permitted bounds")
    return value


def _currency(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Z]{3}", value):
        raise ValueError("currency must be a three-letter uppercase test code")
    return value


@dataclass(frozen=True)
class Account:
    account_id: str
    currency: str
    balance_minor: int


@dataclass(frozen=True)
class Consent:
    consent_id: str
    debtor: str
    creditor: str
    currency: str
    limit_minor: int
    expires_at: int
    state: str = "pending"


@dataclass(frozen=True)
class Payment:
    request_id: str
    consent_id: str
    currency: str
    amount_minor: int
    status: str
    reason: str
    at: int


class Bank:
    """One-use consent; all amounts in fictional minor units, logical time in seconds.

    A successful payment immediately adjusts two mock balances together.
    Rejected initiation is immutable by request ID; retry with a new ID.
    """
    def __init__(self, now=0):
        self._now = _integer(now)
        self._accounts = {}
        self._consents = {}
        self._payments = {}

    @property
    def now(self):
        return self._now

    def advance(self, now):
        now = _integer(now)
        if now < self._now:
            raise ValueError("clock cannot move backwards")
        self._now = now

    def add_account(self, account_id, currency, balance_minor):
        a = Account(_id(account_id), _currency(currency), _integer(balance_minor))
        if a.account_id in self._accounts:
            raise ValueError("duplicate account")
        self._accounts[a.account_id] = a
        return a

    def account(self, account_id):
        return self._accounts[_id(account_id)]

    def request_consent(self, consent_id, debtor, creditor, currency, limit_minor, expires_at):
        c = Consent(_id(consent_id), _id(debtor), _id(creditor), _currency(currency),
                    _integer(limit_minor, minimum=1), _integer(expires_at))
        if c.consent_id in self._consents:
            raise ValueError("duplicate consent")
        if c.debtor == c.creditor:
            raise ValueError("debtor and creditor must differ")
        if self.account(c.debtor).currency != c.currency or self.account(c.creditor).currency != c.currency:
            raise ValueError("account currencies must match consent")
        if c.expires_at <= self.now:
            raise ValueError("expiry must be in the future")
        self._consents[c.consent_id] = c
        return c

    def consent(self, consent_id):
        c = self._consents[_id(consent_id)]
        if c.state in ("pending", "granted") and self.now >= c.expires_at:
            return replace(c, state="expired")
        return c

    def decide(self, consent_id, grant):
        if type(grant) is not bool:
            raise ValueError("grant must be boolean")
        c = self.consent(consent_id)
        if c.state != "pending":
            raise InvalidTransition("only pending unexpired consent may be decided")
        changed = replace(c, state="granted" if grant else "denied")
        self._consents[c.consent_id] = changed
        return changed

    def revoke(self, consent_id):
        c = self.consent(consent_id)
        if c.state not in ("pending", "granted"):
            raise InvalidTransition("only pending or granted unexpired consent may be revoked")
        changed = replace(c, state="revoked")
        self._consents[c.consent_id] = changed
        return changed

    def initiate(self, request_id, consent_id, amount_minor, currency):
        request_id, consent_id = _id(request_id), _id(consent_id)
        amount_minor, currency = _integer(amount_minor, minimum=1), _currency(currency)
        old = self._payments.get(request_id)
        if old:
            if (old.consent_id, old.amount_minor, old.currency) != (consent_id, amount_minor, currency):
                raise ReplayConflict("request ID already used with different input")
            return old
        c = self._consents.get(consent_id)
        reason = ""
        if c is None:
            reason = "unknown_consent"
        else:
            c = self.consent(consent_id)
            if c.state != "granted":
                reason = "consent_" + c.state
            elif currency != c.currency:
                reason = "currency_mismatch"
            elif amount_minor > c.limit_minor:
                reason = "amount_exceeds_limit"
            elif self.account(c.debtor).balance_minor < amount_minor:
                reason = "insufficient_funds"
            elif self.account(c.creditor).balance_minor + amount_minor > 10**15:
                reason = "balance_limit"
        result = Payment(request_id, consent_id, currency, amount_minor,
                         "rejected" if reason else "settled", reason or "ok", self.now)
        if not reason:
            debtor, creditor = self.account(c.debtor), self.account(c.creditor)
            self._accounts[c.debtor] = replace(debtor, balance_minor=debtor.balance_minor - amount_minor)
            self._accounts[c.creditor] = replace(creditor, balance_minor=creditor.balance_minor + amount_minor)
            self._consents[c.consent_id] = replace(c, state="used")
        self._payments[request_id] = result
        return result

    def snapshot(self):
        """Immutable records, sorted by ID for reproducible output."""
        return {
            "now": self.now,
            "accounts": [self.account(key) for key in sorted(self._accounts)],
            "consents": [self.consent(key) for key in sorted(self._consents)],
            "payments": [self._payments[key] for key in sorted(self._payments)],
        }
