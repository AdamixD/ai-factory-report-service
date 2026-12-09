"""Calls with tokens of the local issuer (compose service `idp`, core US-15, US-27).

Managed by ai-factory-core (stack package `fastapi`): do not edit. Runs when `OIDC_SMOKE=1`
(the stack's smoke and CI start the issuer first); otherwise it is skipped.

The local issuer accepts any client assertion (it checks none of its signature, audience or expiry)
and leaves the audience out of a service's token, so the upstream calls here prove the requests'
format and that a delegated token names the user; tests/test_oidc_client.py proves the assertion and
the audiences against the in-process issuer.
"""

from __future__ import annotations

import asyncio
import base64
import json
from collections.abc import Iterator
from pathlib import Path

import httpx2
import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core import oidc_client, upstream
from app.core.auth import current_principal, get_validator, require_role
from app.core.oidc import OidcSettings
from app.core.settings import get_settings
from scripts.dev_token import new_client_key, token


class Smoke(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="OIDC_")

    smoke: bool = False


pytestmark = pytest.mark.skipif(not Smoke().smoke, reason="OIDC_SMOKE=1 runs it against the local issuer")


def test_a_local_issuer_token_passes_and_the_role_is_checked() -> None:
    settings = OidcSettings()
    get_validator.cache_clear()
    app = FastAPI()
    router = APIRouter(prefix="/v1", dependencies=[Depends(current_principal)])

    @router.get("/smoke", dependencies=[require_role("Example.Reader")])
    def smoke() -> dict[str, str]:
        return {"status": "ok"}

    @router.get("/author", dependencies=[require_role("Example.Author")])
    def author() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(router)
    with TestClient(app) as client:
        bearer = {"Authorization": f"Bearer {token(settings.issuer, 'viewer', settings.audience, wait=90.0)}"}
        assert client.get("/v1/smoke", headers=bearer).status_code == 200
        assert client.get("/v1/author", headers=bearer).status_code == 403


UPSTREAMS = """\
schema: 1
upstreams:
  - name: ledger
    base-url-env: SMOKE_LEDGER_URL
    mode: oidc-client-credentials
    in-idp: true
    audience: api://ledger
  - name: reports
    base-url-env: SMOKE_REPORTS_URL
    mode: oidc-delegated
    in-idp: true
    audience: api://reports
"""


@pytest.fixture
def upstreams(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Two upstreams in the identity provider and a fresh client key for the service."""
    path = tmp_path / "upstreams.yaml"
    path.write_text(UPSTREAMS, encoding="utf-8")
    lines = dict(line.split("=", 1) for line in new_client_key()[0].splitlines())
    for name, value in {
        "UPSTREAMS_FILE": str(path),
        "SMOKE_LEDGER_URL": "http://localhost:9",
        "SMOKE_REPORTS_URL": "http://localhost:9",
        "OIDC_CLIENT_ID": "local-api",  # not a persona of idp/local.json, so no mapping replaces the user
        **lines,
    }.items():
        monkeypatch.setenv(name, value)
    caches = (get_settings, upstream.upstreams, oidc_client.token_source, get_validator)
    for cache in caches:
        cache.cache_clear()
    yield
    for cache in caches:
        cache.cache_clear()


def claims(value: str) -> dict[str, object]:
    part = value.split(".")[1]
    found = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    assert isinstance(found, dict)
    return found


def fake(seen: list[httpx2.Request]) -> httpx2.MockTransport:
    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json={})

    return httpx2.MockTransport(handler)


def sent(request: httpx2.Request) -> str:
    return request.headers["authorization"].removeprefix("Bearer ")


@pytest.mark.usefixtures("upstreams")
def test_client_credentials_and_a_delegated_call_with_the_local_issuer() -> None:
    settings = OidcSettings()
    seen: list[httpx2.Request] = []
    with upstream.client("ledger", transport=fake(seen)) as client:
        client.get("/entries")
    assert claims(sent(seen[0]))["iss"] == settings.issuer

    inbound = token(settings.issuer, "technologist", settings.audience, wait=90.0)
    validator = get_validator()
    caller = asyncio.run(validator.validate(inbound))
    with upstream.client("reports", on_behalf_of=caller, transport=fake(seen)) as client:
        client.get("/reports/1")
    delegated = sent(seen[1])
    assert delegated != inbound
    assert claims(delegated)["iss"] == settings.issuer
    assert claims(delegated)[validator.profile.subject] == caller.subject
