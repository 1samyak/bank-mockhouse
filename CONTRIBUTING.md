# Contributing

Keep changes focused on deterministic developer tests using wholly synthetic inputs. Add a regression test for every new transition; preserve idempotency, exact integer balance conservation and fail-closed validation. Run `python -m unittest discover -s tests -v` and the example in README. Avoid network dependencies, production credentials, proprietary bank protocols or claims of compliance. Original contributions are accepted under Apache-2.0.
