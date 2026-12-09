"""The product's per-object rules (app/authz.py): deny by default until a rule allows."""

from __future__ import annotations

import pytest

from app.authz import Forbidden, authorize, ensure
from app.core.auth import Principal


def test_deny_by_default() -> None:
    principal = Principal(subject="someone", roles=frozenset({"Example.Author"}))
    assert not authorize(principal, "read", object())
    with pytest.raises(Forbidden):
        ensure(principal, "read", object())
