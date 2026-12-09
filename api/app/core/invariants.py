"""Checks of the invariant registry (ai-factory-core FR-29, ADR-0016).

An entry of `app/invariants.py` maps a vector file's invariant to a `Check`: it runs one case's
input through the domain type the application itself uses and returns `Valid()` or
`Invalid(error_code)`. `pydantic_check` builds one from a Pydantic type, like the web's
`zodCheck`: the first error's type gives the error code, and an error type without a code
raises, so a vector never passes by accident.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import TypeAdapter, ValidationError


@dataclass(frozen=True)
class Valid:
    """The input satisfies the invariant."""


@dataclass(frozen=True)
class Invalid:
    """The input breaks the invariant; `error_code` is the vector's `errorCode`, never a message."""

    error_code: str


type CheckResult = Valid | Invalid
type Check = Callable[[object], CheckResult]


def pydantic_check(adapter: TypeAdapter[Any], codes: Mapping[str, str]) -> Check:
    """Check an input (a value of `json.load`) with a domain type.

    `codes` maps a Pydantic error type to the error code (`DecimalString`:
    `decimal_string_pattern`, `decimal_string_type`; `Field` bounds: `greater_than`, …). A
    `PydanticCustomError` whose context carries a `code` names its own error code.
    """

    def check(value: object) -> CheckResult:
        try:
            adapter.validate_python(value, strict=False)
        except ValidationError as exc:
            error = exc.errors()[0]
            own = (error.get("ctx") or {}).get("code")
            code = own if isinstance(own, str) else codes.get(error["type"])
            if code is None:
                raise LookupError(
                    f"No error code for the Pydantic error type {error['type']!r} at {list(error['loc'])} "
                    f"({error['msg']}): map it in the entry's codes or give the error a ctx code"
                ) from exc
            return Invalid(code)
        return Valid()

    return check
