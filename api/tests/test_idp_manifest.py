"""The IdP manifest `contracts/idp.yaml` (core US-27, ADR-0045, ADR-0049).

Managed by ai-factory-core (stack package `fastapi`): do not edit.

The manifest tells the identity team what the product needs: the application and its audience,
its roles and who holds them, the delegated scopes, the redirect URIs and the service's client. It
follows `.factory/schemas/idp.schema.json` (managed), names every role a `/v1` operation requires,
and holds no secret (GR-AUTH-008). The services the product calls are the OIDC upstreams of
`contracts/upstreams.yaml`, each with its audience. A product whose API requires no role and calls no
upstream in the identity provider needs no manifest.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi import FastAPI
from jsonschema import Draft202012Validator

from app.core.auth import declared_roles

ROOT = Path(__file__).resolve().parents[2]  # the product: api/tests/ -> api/ -> root
MANIFEST = "contracts/idp.yaml"
SCHEMA = ".factory/schemas/idp.schema.json"
UPSTREAMS = "contracts/upstreams.yaml"
OIDC_MODES = {"oidc-delegated", "oidc-client-credentials"}


def load(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else None


def oidc_upstreams(found: object) -> list[dict[str, Any]]:
    entries = found.get("upstreams") if isinstance(found, dict) else None
    return [entry for entry in entries or [] if isinstance(entry, dict) and entry.get("mode") in OIDC_MODES]


def problems(manifest: object, schema: dict[str, Any], required: set[str], upstreams: object) -> list[str]:
    """What is wrong with the manifest for an API requiring `required` roles and these upstreams."""
    found: list[str] = []
    calls = oidc_upstreams(upstreams)
    for entry in calls:
        if not entry.get("audience"):
            found.append(f"{UPSTREAMS}: {entry.get('name')} ({entry.get('mode')}) names no audience")
    if manifest is None:
        if required or calls:
            found.append(
                f"{MANIFEST} is missing: the API requires roles or calls upstreams in the identity provider "
                "(declare the application, roles and client; core US-27)"
            )
        return found
    validator = Draft202012Validator(schema)
    for error in sorted(validator.iter_errors(manifest), key=lambda e: list(e.absolute_path)):
        where = "/".join(str(part) for part in error.absolute_path) or "(root)"
        found.append(f"{MANIFEST}: {where}: {error.message} (schema {SCHEMA})")
    roles = manifest.get("roles") if isinstance(manifest, dict) else None
    declared = {role.get("name") for role in roles or [] if isinstance(role, dict)}
    found.extend(
        f"{MANIFEST}: role {role} is required by the API but not declared"
        for role in sorted(required - declared)
    )
    return found


def required_roles(app: FastAPI) -> set[str]:
    return {role for roles in declared_roles(app).values() for role in roles}


def test_the_manifest_matches_the_api_and_its_upstreams(app: FastAPI) -> None:
    schema = load(ROOT / SCHEMA)
    assert isinstance(schema, dict), (
        f"{SCHEMA} is missing - it is managed by ai-factory-core (factory init / sync)"
    )
    found = problems(load(ROOT / MANIFEST), schema, required_roles(app), load(ROOT / UPSTREAMS))
    assert found == [], "\n".join(found)


# --- the checks themselves


@pytest.fixture
def schema() -> dict[str, Any]:
    found = load(ROOT / SCHEMA)
    assert isinstance(found, dict), f"{SCHEMA} is missing"
    return found


def manifest(**overrides: object) -> dict[str, Any]:
    found: dict[str, Any] = {
        "schema": 1,
        "application": {"name": "report-service", "audience": "api://report-service"},
        "roles": [
            {"name": "Report.Reader", "description": "Reads reports.", "members": ["users", "applications"]},
        ],
        "scopes": [{"name": "access_as_user", "description": "Act for the signed-in user."}],
        "redirect-uris": [],
        "client": {"authentication": "private_key_jwt", "key-ids": ["report-service-1"]},
    }
    found.update(overrides)
    return found


def test_a_valid_manifest_passes(schema: dict[str, Any]) -> None:
    assert problems(manifest(), schema, {"Report.Reader"}, None) == []


def test_a_role_the_api_requires_must_be_declared(schema: dict[str, Any]) -> None:
    found = problems(manifest(), schema, {"Report.Reader", "Report.Writer"}, None)
    assert found == [f"{MANIFEST}: role Report.Writer is required by the API but not declared"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"client": {"authentication": "client_secret_post", "key-ids": ["k"]}},
        {"client": {"authentication": "private_key_jwt", "key-ids": ["k"], "client-secret": "CLIENT_SECRET"}},
        {"roles": [{"name": "reports:read", "description": "x", "members": ["users"]}]},
        {"redirect-uris": ["http://example.com/callback"]},
        {"upstreams": []},
    ],
)
def test_a_manifest_outside_its_schema_fails(schema: dict[str, Any], overrides: dict[str, object]) -> None:
    found = problems(manifest(**overrides), schema, set(), None)
    assert found != []
    assert all(SCHEMA in line for line in found)


def test_an_oidc_upstream_needs_its_audience(schema: dict[str, Any]) -> None:
    upstreams = {"schema": 1, "upstreams": [{"name": "ledger", "mode": "oidc-client-credentials"}]}
    assert problems(manifest(), schema, set(), upstreams) == [
        f"{UPSTREAMS}: ledger (oidc-client-credentials) names no audience"
    ]


def test_a_product_without_roles_or_oidc_upstreams_needs_no_manifest(schema: dict[str, Any]) -> None:
    basic = {"schema": 1, "upstreams": [{"name": "catalog", "mode": "basic"}]}
    assert problems(None, schema, set(), basic) == []
    assert problems(None, schema, {"Report.Reader"}, None) != []
    oidc = {"schema": 1, "upstreams": [{"name": "ledger", "mode": "oidc-delegated", "audience": "api://l"}]}
    assert problems(None, schema, set(), oidc) != []
