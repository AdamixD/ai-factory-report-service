"""Calls with tokens of the local issuer (compose service `idp`, core US-15, US-27).

Managed by ai-factory-core (stack package `fastapi`): do not edit. The calls run when `OIDC_SMOKE=1`
(the stack's smoke and CI start the issuer first); otherwise they are skipped, and only the choice of
the persona is tested.

The persona comes from the product's own `idp/local.json` (core T-56, #439): the first persona of
the issuer in use (`OIDC_ISSUER` ends with its `issuerId`) whose token carries a role in the
profile's roles claim, a user (one with a name) before an application, and never the service's own
client. The test names no persona or role of the template, so a product with only its own personas
passes it.

The local issuer accepts any client assertion (it checks none of its signature, audience or expiry)
and leaves the audience out of a service's token, so the upstream calls here prove the requests'
format and that a delegated token names the user; tests/test_oidc_client.py proves the assertion and
the audiences against the in-process issuer.
"""

from __future__ import annotations

import asyncio
import base64
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import httpx2
import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core import oidc_client, upstream
from app.core.auth import ROLE, Principal, current_principal, get_validator, require_role
from app.core.oidc import OidcSettings, check
from app.core.settings import get_settings
from scripts.dev_token import new_client_key, token


class Smoke(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="OIDC_")

    smoke: bool = False


smoke = pytest.mark.skipif(not Smoke().smoke, reason="OIDC_SMOKE=1 runs it against the local issuer")

MANIFEST = Path(__file__).resolve().parents[1] / "idp" / "local.json"  # the product's personas
CLIENT_ID = re.compile(r"[A-Za-z0-9._-]+")  # a persona's literal client id, not a pattern of the issuer


@dataclass(frozen=True)
class Persona:
    client: str  # the client id the local issuer maps to the persona's claims
    roles: frozenset[str]
    name: str | None


def personas(manifest: object, issuer_id: str, roles_claim: str, name_claim: str) -> list[Persona]:
    """The personas of `issuer_id` in the local issuer's manifest whose token carries a role."""
    found: list[Persona] = []
    callbacks = manifest.get("tokenCallbacks") if isinstance(manifest, dict) else None
    for callback in callbacks if isinstance(callbacks, list) else []:
        if not isinstance(callback, dict) or callback.get("issuerId") != issuer_id:
            continue
        mappings = callback.get("requestMappings")
        for mapping in mappings if isinstance(mappings, list) else []:
            if not isinstance(mapping, dict) or mapping.get("requestParam") != "client_id":
                continue
            client, claims = mapping.get("match"), mapping.get("claims")
            if not isinstance(client, str) or not CLIENT_ID.fullmatch(client) or not isinstance(claims, dict):
                continue
            listed = claims.get(roles_claim)
            roles = (
                frozenset(role for role in listed if isinstance(role, str) and ROLE.fullmatch(role))
                if isinstance(listed, list)
                else frozenset()
            )
            name = claims.get(name_claim)
            if roles:
                found.append(Persona(client, roles, name if isinstance(name, str) and name else None))
    return found


def candidates(settings: OidcSettings, path: Path = MANIFEST) -> list[Persona]:
    """The personas the smoke test may take, in the manifest's order with users (a name) before
    applications (a stable sort), never the service's own client."""
    profile = check(settings)
    issuer_id = settings.issuer.rstrip("/").rsplit("/", 1)[-1]
    manifest = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    found = [
        each
        for each in personas(manifest, issuer_id, profile.roles, profile.name)
        if each.client != settings.client_id
    ]
    if not found:
        pytest.fail(
            f"{path}: no persona of issuer {issuer_id!r} carries a role <Object>.<Role> in the claim "
            f"{profile.roles!r}; the smoke test takes its persona from the product's idp/local.json"
        )
    return sorted(found, key=lambda each: each.name is None)


def persona(settings: OidcSettings, path: Path = MANIFEST) -> Persona:
    """The smoke test's persona: the first of `candidates`."""
    return candidates(settings, path)[0]


def absent_role(held: frozenset[str]) -> str:
    """A role of the right form that the persona does not hold."""
    return next(role for role in (f"Smoke.Absent{n}" for n in range(len(held) + 1)) if role not in held)


@smoke
def test_a_local_issuer_token_passes_and_the_role_is_checked() -> None:
    settings = OidcSettings()
    chosen = persona(settings)
    get_validator.cache_clear()
    app = FastAPI()
    router = APIRouter(prefix="/v1", dependencies=[Depends(current_principal)])
    seen: list[Principal] = []

    @router.get("/granted", dependencies=[require_role(sorted(chosen.roles)[0])])
    def granted(principal: Annotated[Principal, Depends(current_principal)]) -> dict[str, str]:
        seen.append(principal)
        return {"status": "ok"}

    @router.get("/absent", dependencies=[require_role(absent_role(chosen.roles))])
    def absent() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(router)
    with TestClient(app) as client:
        issued = token(settings.issuer, chosen.client, settings.audience, wait=90.0)
        bearer = {"Authorization": f"Bearer {issued}"}
        assert client.get("/v1/granted", headers=bearer).status_code == 200
        assert client.get("/v1/absent", headers=bearer).status_code == 403
    assert seen[0].roles >= chosen.roles
    assert seen[0].name == chosen.name


@smoke
def test_every_persona_gets_its_roles_and_name_from_the_issuer() -> None:
    """Each persona with a role, users and applications: the principal carries the manifest's roles
    and name (`None` for a persona without one, as an application), in the profile in use."""
    settings = OidcSettings()
    get_validator.cache_clear()
    validator = get_validator()
    for each in candidates(settings):
        issued = token(settings.issuer, each.client, settings.audience, wait=90.0)
        principal = asyncio.run(validator.validate(issued))
        assert principal.roles >= each.roles, each.client
        assert principal.name == each.name, each.client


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


@smoke
@pytest.mark.usefixtures("upstreams")
def test_client_credentials_and_a_delegated_call_with_the_local_issuer() -> None:
    settings = OidcSettings()
    seen: list[httpx2.Request] = []
    with upstream.client("ledger", transport=fake(seen)) as client:
        client.get("/entries")
    assert claims(sent(seen[0]))["iss"] == settings.issuer

    inbound = token(settings.issuer, persona(settings).client, settings.audience, wait=90.0)
    validator = get_validator()
    caller = asyncio.run(validator.validate(inbound))
    with upstream.client("reports", on_behalf_of=caller, transport=fake(seen)) as client:
        client.get("/reports/1")
    delegated = sent(seen[1])
    assert delegated != inbound
    assert claims(delegated)["iss"] == settings.issuer
    assert claims(delegated)[validator.profile.subject] == caller.subject


# --- the choice of the persona, without the issuer (core T-56, #439)


def own_manifest(issuer_id: str, *, named: bool = True) -> dict[str, object]:
    """A product's manifest with none of the template's personas; without `named`, no user with a
    role has a name."""

    def mapping(client: str, **claims: object) -> dict[str, object]:
        return {"requestParam": "client_id", "match": client, "claims": claims}

    return {
        "tokenCallbacks": [
            {
                "issuerId": "elsewhere",
                "requestMappings": [mapping("planner", roles=["Plan.Writer"], name="P")],
            },
            {
                "issuerId": issuer_id,
                "requestMappings": [
                    mapping("*", roles=["Plan.Reader"]),
                    mapping("local-api", roles=["Plan.Reader"]),
                    mapping("batch", roles=["Plan.Reader"]),
                    mapping("nobody", roles=["not a role"], name="Nobody"),
                    mapping("solo", roles="Plan.Reader", name="Solo"),  # a string, not a list of roles
                    mapping(
                        "auditor", roles=["Plan.Reader", "Plan.Auditor"], name="Auditor" if named else None
                    ),
                    # a named user listed after auditor: the manifest's order, not the names', decides
                    mapping("approver", roles=["Plan.Approver"], name="Approver" if named else None),
                ],
            },
        ]
    }


def local_settings(**values: str) -> OidcSettings:
    found = {
        "profile": "local-entra",
        "issuer": "http://localhost:8080/local-entra",
        "audience": "api://local-api",
        "client_id": "local-api",
        **values,
    }
    return OidcSettings.model_validate(found)


def test_the_persona_is_the_products_own_user_with_a_role(tmp_path: Path) -> None:
    path = tmp_path / "local.json"
    path.write_text(json.dumps(own_manifest("local-entra")), encoding="utf-8")
    chosen = persona(local_settings(), path)
    assert chosen == Persona("auditor", frozenset({"Plan.Reader", "Plan.Auditor"}), "Auditor")
    assert absent_role(chosen.roles) not in chosen.roles


def test_an_application_persona_serves_when_no_user_has_a_role(tmp_path: Path) -> None:
    path = tmp_path / "local.json"
    path.write_text(json.dumps(own_manifest("local-ping", named=False)), encoding="utf-8")
    settings = local_settings(profile="local-ping", issuer="http://localhost:8080/local-ping")
    assert persona(settings, path).client == "batch"


def test_a_manifest_without_a_persona_with_a_role_fails_naming_it(tmp_path: Path) -> None:
    path = tmp_path / "local.json"
    path.write_text(json.dumps(own_manifest("local-ping")), encoding="utf-8")
    with pytest.raises(
        pytest.fail.Exception,
        match=re.escape(
            f"{path}: no persona of issuer 'local-entra' carries a role <Object>.<Role> in the claim 'roles'"
        ),
    ):
        persona(local_settings(), path)
