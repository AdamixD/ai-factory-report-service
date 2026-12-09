# Rule checks

Each `MUST` rule of the organisation's policies that applies to this backend has a test
here named with its ID (`test_GR_<DOM>_<NNN>_...`, ai-factory-core ADR-0016, ADR-0058). A
test checks the effective tool configuration or the behaviour, each with an invalid and a
valid case: for a rule a tool checks (ruff, import-linter), `fixtures/<ID>/invalid.py` must
fail it and `fixtures/<ID>/valid.py` must pass it; for a rule checked by behaviour (problem
responses, log entries, redaction, `.gitignore`, decimals, upstreams, security schemes), both
cases are in the test itself. A comment with the ID is not evidence. Do not weaken a test to make a change pass: change the code, or ask for an
exception through a product ADR.

The tests of rules whose code core owns (`test_oidc_rules.py`, GR-AUTH-004 to GR-AUTH-008, and
their fixtures) are managed files: product sync refreshes them, so never edit them. GR-AUTH-007 (a
received token is never forwarded or read by application code) is also checked by
`tests/test_upstream.py` and `tests/test_oidc_client.py`; GR-AUTH-008 (`private_key_jwt`, no client
secret) by the managed schemas of `contracts/upstreams.yaml` and `contracts/idp.yaml`.
