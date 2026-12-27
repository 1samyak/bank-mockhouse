"""Run a local JSON scenario. No networking or arbitrary method invocation."""
import argparse
from dataclasses import asdict, is_dataclass
import json
from pathlib import Path
import sys

from .core import Bank, ReplayConflict, InvalidTransition

OPERATIONS = {
    "account": "add_account", "consent": "request_consent", "decide": "decide",
    "revoke": "revoke", "advance": "advance", "initiate": "initiate",
}


def run(scenario):
    if not isinstance(scenario, dict) or set(scenario) != {"now", "steps"}:
        raise ValueError("scenario requires exactly now and steps")
    steps = scenario["steps"]
    if not isinstance(steps, list) or len(steps) > 10000:
        raise ValueError("steps must be a list with at most 10000 entries")
    bank = Bank(scenario["now"])
    outcomes = []
    for step in steps:
        if not isinstance(step, dict) or set(step) - {"op", "args", "expect_error"} or not {"op", "args"} <= set(step):
            raise ValueError("invalid step")
        op, args = step["op"], step["args"]
        if not isinstance(op, str) or op not in OPERATIONS or not isinstance(args, dict):
            raise ValueError("unknown operation or invalid args")
        expected = step.get("expect_error")
        if expected not in (None, "ReplayConflict", "InvalidTransition"):
            raise ValueError("unknown expected error")
        try:
            result = getattr(bank, OPERATIONS[op])(**args)
        except (ReplayConflict, InvalidTransition) as exc:
            if type(exc).__name__ != expected:
                raise
            outcomes.append({"error": expected})
        else:
            if expected:
                raise ValueError("expected scenario error did not occur")
            outcomes.append(asdict(result) if is_dataclass(result) else None)
    return {"outcomes": outcomes, "snapshot": bank.snapshot()}


def _json_default(value):
    if is_dataclass(value):
        return asdict(value)
    raise TypeError("unexpected value")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", type=Path)
    args = parser.parse_args(argv)
    try:
        with args.scenario.open("rb") as file:
            raw = file.read(1_000_001)
        if len(raw) > 1_000_000:
            raise ValueError("scenario too large")
        result = run(json.loads(raw))
        print(json.dumps(result, indent=2, default=_json_default))
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        print("Invalid scenario or unexpected transition.", file=sys.stderr)
        return 2
    return 0
