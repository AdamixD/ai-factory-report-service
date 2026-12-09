"""Gate 3 (ADR-0050): the application behaves as `contracts/openapi.yaml` says.

Managed by ai-factory-core (stack package `fastapi`, T-29): do not edit.
Run by `uv run python -m scripts.gates behaviour` (pull requests: 25 examples per operation;
nightly `--full`: 100). The schema is the canon file; loading it from the application instead
would compare the code with itself. Planned operations (`x-planned`, core T-29) are left out
until the pull request that builds them removes the marker.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import schemathesis
from fastapi import FastAPI
from hypothesis import HealthCheck, settings

CANON = Path(__file__).resolve().parents[3] / "contracts" / "openapi.yaml"
pytestmark = [pytest.mark.contract, pytest.mark.db]


@pytest.fixture(scope="session")
def canon(contract_app: FastAPI) -> schemathesis.BaseSchema:
    """The canon file, sent to the application in process (no server, no network)."""
    schema = schemathesis.openapi.from_path(str(CANON))
    schema.app = contract_app
    return schema


schema = schemathesis.pytest.from_fixture("canon").exclude(
    func=lambda context: "x-planned" in context.operation.definition.raw
)


@schema.parametrize()
@settings(suppress_health_check=list(HealthCheck))
def test_the_application_conforms_to_the_canon(case: schemathesis.Case[Any]) -> None:
    case.call_and_validate(headers={"Authorization": "Bearer contract-test"})
