"""Gate 3 (ADR-0050): the application behaves as `contracts/openapi.yaml` says.

Managed by ai-factory-core (stack package `fastapi`, T-29): do not edit.
Run by `uv run python -m scripts.gates behaviour` (pull requests: 25 examples per operation;
nightly `--full`: 100). The schema is the canon file; loading it from the application instead
would compare the code with itself. Planned operations (`x-planned`, core T-29) are left out
until the pull request that builds them removes the marker. A 422 that refuses a body breaking
one of the operation's invariants with the vector's `errorCode` is the canon's answer, not a
rejected valid request (`conftest.invariant_refusal`, core #403); every other check still runs.
On an operation that declares `x-invariants` itself (rules over stored state), a 409 to valid
data must carry one of their vectors' `errorCode`s as the problem's `code`
(`conftest.conflict_failure`, core #447), or a code the operation lists in `x-preconditions`, which
also binds an operation without `x-invariants` (core #486). Generated strings never hold `\\x00`, which core
refuses with 422 `text_invalid` (`conftest.contract_schema`, core #447).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import schemathesis
from fastapi import FastAPI
from hypothesis import HealthCheck, settings
from schemathesis.checks import positive_data_acceptance

from tests.contract.conftest import (
    TOKEN,
    UNPROCESSABLE,
    body_of,
    contract_schema,
    invariant_refusal,
    unbound_conflict,
)

CANON = Path(__file__).resolve().parents[3] / "contracts" / "openapi.yaml"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}
pytestmark = [pytest.mark.contract, pytest.mark.db]


@pytest.fixture(scope="session")
def canon(contract_app: FastAPI) -> schemathesis.BaseSchema:
    """The canon file, sent to the application in process (no server, no network)."""
    return contract_schema(CANON, contract_app)


schema = schemathesis.pytest.from_fixture("canon").exclude(
    func=lambda context: "x-planned" in context.operation.definition.raw
)


def refuses_an_invariant(case: schemathesis.Case[Any], response: Any) -> bool:
    if response.status_code != UNPROCESSABLE:  # only then is the body read
        return False
    return invariant_refusal(
        case.operation.definition.raw,
        case.operation.schema.raw_schema,
        response.status_code,
        body_of(response),
    )


@schema.parametrize()
@settings(suppress_health_check=list(HealthCheck))
def test_the_application_conforms_to_the_canon(case: schemathesis.Case[Any]) -> None:
    response = case.call(headers=HEADERS)
    excluded = [positive_data_acceptance] if refuses_an_invariant(case, response) else []
    case.validate_response(
        response, headers=HEADERS, excluded_checks=excluded, transport_kwargs={"headers": HEADERS}
    )
    failure = unbound_conflict(case, response)
    if failure is not None:
        pytest.fail(f"{case.operation.label}: {failure}")  # Hypothesis prints the case
