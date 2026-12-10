"""The product's overrides for gate 3 (called by the managed tests/contract/conftest.py)."""

from __future__ import annotations

from fastapi import FastAPI


def apply(app: FastAPI) -> None:
    """Gate 3 sends every example with one token: a limit of 20 per second would answer most of
    them 429 and leave the operations unexercised. The calls are still counted in the contract test
    database's `request_cnt`; tests/test_rate_limit.py proves the limit."""
    app.state.rate_limit_per_second = 1_000_000
