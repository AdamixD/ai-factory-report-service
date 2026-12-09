"""GR-AUTH-002 and GR-AUTH-003 by behaviour (GR-AUTH-001 and the bans: test_lint_rules, test_import_rules)."""

from __future__ import annotations

from collections.abc import Mapping

import pytest
from fastapi import APIRouter, Depends, FastAPI

from app.core.auth import current_principal
from app.core.upstream import UpstreamError, parse

ALLOWED_SCHEMES = {("http", "bearer"), ("oauth2", None), ("openIdConnect", None)}


def refused_schemes(openapi: Mapping[str, object]) -> list[str]:
    """Security schemes other than OIDC, OAuth2 or bearer (GR-AUTH-003)."""
    components = openapi.get("components")
    schemes = components.get("securitySchemes", {}) if isinstance(components, dict) else {}
    found = []
    for name, scheme in schemes.items():
        kind = (scheme["type"], scheme.get("scheme") if scheme["type"] == "http" else None)
        if kind not in ALLOWED_SCHEMES:
            found.append(name)
    return found


@pytest.mark.parametrize("mode", ["basic", "api-key"])
def test_GR_AUTH_002_shared_secrets_only_outside_the_identity_provider(mode: str) -> None:
    entry = {"name": "x", "base-url-env": "X_URL", "mode": mode, "in-idp": True, "header": "X-Key"}
    with pytest.raises(UpstreamError, match="GR-AUTH-002"):
        parse({"schema": 1, "upstreams": [entry]})
    assert parse({"schema": 1, "upstreams": [{**entry, "in-idp": False}]})["x"].mode == mode


def test_GR_AUTH_003_the_api_offers_only_oidc_oauth2_or_bearer(app: FastAPI) -> None:
    probe = APIRouter(prefix="/v1", dependencies=[Depends(current_principal)])

    @probe.get("/probe")
    def get_probe() -> dict[str, str]:
        return {}

    app.include_router(probe)
    app.openapi_schema = None
    schema = app.openapi()
    assert schema["components"]["securitySchemes"], (
        "the /v1 routers declare the oauth2 scheme (app.core.auth)"
    )
    assert refused_schemes(schema) == []


def test_GR_AUTH_003_basic_and_api_key_schemes_are_refused() -> None:
    schema = {
        "components": {
            "securitySchemes": {
                "basic": {"type": "http", "scheme": "basic"},
                "key": {"type": "apiKey", "in": "header", "name": "X-Key"},
                "bearer": {"type": "http", "scheme": "bearer"},
            }
        }
    }
    assert refused_schemes(schema) == ["basic", "key"]
