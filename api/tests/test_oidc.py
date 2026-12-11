"""The OIDC resource server (ADR-0045, core US-15): valid tokens, negatives, roles, key rotation.

Managed by ai-factory-core (stack package `fastapi`): do not edit.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Iterator
from typing import Annotated

import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient
from joserfc import jwt
from joserfc.jwk import ECKey, OctKey, RSAKey
from pydantic import SecretStr

from app.core.auth import Principal, current_principal, get_validator, require_role
from app.core.oidc import InvalidToken, Validator
from tests.oidc_issuer import Issuer


@pytest.fixture
def issuer() -> Issuer:
    return Issuer()


@pytest.fixture
def api(issuer: Issuer) -> Iterator[TestClient]:
    app = FastAPI()
    from app.core import problems

    problems.install(app)
    router = APIRouter(prefix="/v1", dependencies=[Depends(current_principal)])

    @router.get("/probe", dependencies=[require_role("Probe.Reader")])
    def probe(principal: Annotated[Principal, Depends(current_principal)]) -> dict[str, object]:
        return {"subject": principal.subject, "roles": sorted(principal.roles), "client": principal.client}

    app.include_router(router)
    validator = issuer.validator()
    app.dependency_overrides[get_validator] = lambda: validator
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def validate(validator: Validator, token: str) -> Principal:
    return asyncio.run(validator.validate(token))


def test_a_valid_token_gives_the_principal(api: TestClient, issuer: Issuer) -> None:
    answer = api.get("/v1/probe", headers=issuer.bearer(roles=["Probe.Reader", "Other.Author"]))
    assert answer.status_code == 200, answer.text
    assert answer.json() == {
        "subject": "subject-1",
        "roles": ["Other.Author", "Probe.Reader"],
        "client": "client-1",
    }


def test_without_a_token_401_with_the_challenge(api: TestClient) -> None:
    answer = api.get("/v1/probe")
    assert answer.status_code == 401
    assert answer.headers["WWW-Authenticate"] == "Bearer"
    assert answer.headers["content-type"].startswith("application/problem+json")


def test_another_scheme_than_bearer_401(api: TestClient) -> None:
    for header in ("Basic dXNlcjpwYXNz", "Bearer", "token"):
        answer = api.get("/v1/probe", headers={"Authorization": header})
        assert answer.status_code == 401, header
        assert answer.headers["www-authenticate"] == "Bearer"


def test_the_schema_declares_the_role_as_the_oauth2_scope(api: TestClient) -> None:
    """GR-AUTH-004, core T-29: contract gate 1 compares each operation's role with the canon."""
    schema = api.get("/openapi.json").json()
    assert schema["paths"]["/v1/probe"]["get"]["security"] == [{"oauth2": ["Probe.Reader"]}]
    scheme = schema["components"]["securitySchemes"]["oauth2"]
    assert scheme["type"] == "oauth2"
    assert set(scheme["flows"]) == {"clientCredentials"}


def test_without_the_role_403(api: TestClient, issuer: Issuer) -> None:
    answer = api.get("/v1/probe", headers=issuer.bearer(roles=["Probe.Writer"]))
    assert answer.status_code == 403
    assert "Probe.Reader" in answer.json()["detail"]


def test_scopes_never_grant_a_role(api: TestClient, issuer: Issuer) -> None:
    answer = api.get("/v1/probe", headers=issuer.bearer(scp="Probe.Reader"))
    assert answer.status_code == 403


def test_an_application_token_without_scopes_uses_its_roles(issuer: Issuer) -> None:
    principal = validate(issuer.validator(), issuer.token(roles=["Report.Writer"]))
    assert principal.roles == {"Report.Writer"}
    assert principal.scopes == frozenset()


@pytest.mark.parametrize(
    ("claims", "reason"),
    [
        ({"iss": "https://other.test/local-entra"}, "iss"),
        ({"aud": "api://other"}, "aud"),
        ({"exp": int(time.time()) - 3600}, "exp"),
        ({"nbf": int(time.time()) + 3600}, "nbf"),
        ({"exp": None}, "exp missing"),
        ({"oid": None}, "subject missing"),
    ],
)
def test_wrong_claims_are_refused(
    api: TestClient, issuer: Issuer, claims: dict[str, object], reason: str
) -> None:
    answer = api.get("/v1/probe", headers=issuer.bearer(roles=["Probe.Reader"], **claims))
    assert answer.status_code == 401, reason
    assert answer.headers["WWW-Authenticate"] == 'Bearer error="invalid_token"'


def test_clock_skew_within_the_leeway_is_accepted(issuer: Issuer) -> None:
    principal = validate(issuer.validator(), issuer.token(exp=int(time.time()) - 30))
    assert principal.subject == "subject-1"


def test_alg_none_is_refused(issuer: Issuer) -> None:
    with pytest.raises(InvalidToken, match="algorithm"):
        validate(issuer.validator(), issuer.unsigned())


def test_a_symmetric_algorithm_is_refused(issuer: Issuer) -> None:
    token = jwt.encode({"alg": "HS256", "kid": issuer.key.kid}, issuer.claims(), OctKey.generate_key(256))
    with pytest.raises(InvalidToken, match="algorithm"):
        validate(issuer.validator(), token)


def test_a_foreign_signature_is_refused(issuer: Issuer) -> None:
    other = RSAKey.generate_key(2048, parameters={"kid": "key-1"})
    token = jwt.encode({"alg": "RS256", "kid": issuer.key.kid}, issuer.claims(), other)
    with pytest.raises(InvalidToken):
        validate(issuer.validator(), token)


def test_garbage_is_refused(issuer: Issuer) -> None:
    for token in ("", "abc", "a.b.c", "eyJhbGciOiJSUzI1NiJ9.e30.x"):
        with pytest.raises(InvalidToken):
            validate(issuer.validator(), token)


def test_an_unknown_key_is_refused(issuer: Issuer) -> None:
    other = RSAKey.generate_key(2048, parameters={"kid": "unknown"})
    token = jwt.encode({"alg": "RS256", "kid": "unknown"}, issuer.claims(), other)
    with pytest.raises(InvalidToken):
        validate(issuer.validator(), token)


def test_a_rotated_key_is_fetched_once(issuer: Issuer) -> None:
    validator = issuer.validator()
    validate(validator, issuer.token())
    issuer.rotate()
    assert validate(validator, issuer.token()).subject == "subject-1"
    assert issuer.fetches == 2
    validate(validator, issuer.token())
    assert issuer.fetches == 2


def test_refetches_are_rate_limited(issuer: Issuer) -> None:
    validator = issuer.validator()
    validator.keys.interval = 3600.0
    validate(validator, issuer.token())
    other = RSAKey.generate_key(2048, parameters={"kid": "flood"})
    for _ in range(5):
        with pytest.raises(InvalidToken):
            validate(validator, jwt.encode({"alg": "RS256", "kid": "flood"}, issuer.claims(), other))
    assert issuer.fetches == 1


def test_an_unreachable_issuer_answers_401_not_500(api: TestClient, issuer: Issuer) -> None:
    issuer.online = False
    answer = api.get("/v1/probe", headers=issuer.bearer(roles=["Probe.Reader"]))
    assert answer.status_code == 401


@pytest.mark.parametrize("roles", [None, "Probe.Reader", {"a": 1}, [1, None]])
def test_a_malformed_roles_claim_gives_no_roles(issuer: Issuer, roles: object) -> None:
    principal = validate(issuer.validator(), issuer.token(roles=roles))
    assert principal.roles == frozenset()


def test_the_users_name_comes_from_the_name_claim(issuer: Issuer) -> None:
    """Core T-56 (#439): the display name through the profile, never a claim in application code."""
    principal = validate(issuer.validator(), issuer.token(name="Ada Lovelace"))
    assert principal.name == "Ada Lovelace"
    assert "Ada Lovelace" not in repr(principal)


@pytest.mark.parametrize("name", [None, "", 7, ["Ada"]])
def test_a_token_without_a_name_gives_none(issuer: Issuer, name: object) -> None:
    principal = validate(issuer.validator(), issuer.token(name=name))
    assert principal.name is None


def test_the_ping_profile_reads_its_own_claims() -> None:
    ping = Issuer(issuer="https://issuer.test/local-ping", profile="local-ping")
    principal = validate(ping.validator(), ping.token(roles=["Report.Reader"], scope="openid profile"))
    assert (principal.subject, principal.client) == ("subject-1", "client-1")
    assert principal.scopes == {"openid", "profile"}


def test_a_role_must_be_object_dot_role() -> None:
    for wrong in ("reports:write", "Reader", "report.reader", "Report.Reader.Extra"):
        with pytest.raises(ValueError, match="GR-AUTH-004"):
            require_role(wrong)


def test_a_refusal_logs_its_reason_without_the_token(
    api: TestClient, issuer: Issuer, caplog: pytest.LogCaptureFixture
) -> None:
    token = issuer.token(roles=["Probe.Reader"], aud="api://other")
    with caplog.at_level(logging.INFO, logger="app.core.auth"):
        assert api.get("/v1/probe", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    messages = [record.getMessage() for record in caplog.records]
    assert any(message.startswith("token_refused: ") for message in messages), messages
    assert all(token not in message and token.split(".")[1] not in message for message in messages)


def test_a_key_of_another_type_under_a_known_kid_is_refused() -> None:
    ping = Issuer(issuer="https://issuer.test/ping", profile="ping")  # RS256 and ES256 allowed
    token = jwt.encode({"alg": "ES256", "kid": ping.key.kid}, ping.claims(), ECKey.generate_key("P-256"))
    with pytest.raises(InvalidToken):
        validate(ping.validator(), token)


# --- introspection of reference tokens (RFC 7662, core US-27)


@pytest.fixture
def ping() -> Issuer:
    return Issuer(issuer="https://issuer.test/local-ping", profile="local-ping")


def test_introspection_an_active_reference_token_gives_the_principal(ping: Issuer) -> None:
    introspector = ping.introspector(ping.client())
    token = ping.reference(roles=["Report.Reader"], sub="user-1", client_id="web", name="User One")
    principal = validate(introspector, token)
    assert (principal.subject, principal.client, principal.name) == ("user-1", "web", "User One")
    assert principal.roles == {"Report.Reader"}
    assert principal.inbound_token == token


def test_introspection_through_the_api(ping: Issuer) -> None:
    app = FastAPI()
    router = APIRouter(prefix="/v1", dependencies=[Depends(current_principal)])

    @router.get("/probe", dependencies=[require_role("Probe.Reader")])
    def probe() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(router)
    introspector = ping.introspector(ping.client())
    app.dependency_overrides[get_validator] = lambda: introspector
    with TestClient(app) as client:
        active = ping.reference(roles=["Probe.Reader"])
        assert client.get("/v1/probe", headers={"Authorization": f"Bearer {active}"}).status_code == 200
        assert client.get("/v1/probe", headers={"Authorization": "Bearer unknown"}).status_code == 401


@pytest.mark.parametrize(
    ("claims", "reason"),
    [
        ({"iss": "https://other.test/local-ping"}, "iss"),
        ({"aud": "api://other"}, "aud"),
        ({"exp": None}, "exp"),
        ({"exp": int(time.time()) - 3600}, "exp"),
    ],
)
def test_introspection_refuses_a_foreign_or_expired_answer(
    ping: Issuer, claims: dict[str, object], reason: str
) -> None:
    introspector = ping.introspector(ping.client())
    with pytest.raises(InvalidToken, match=reason):
        validate(introspector, ping.reference(**claims))


def test_introspection_refuses_an_inactive_token(ping: Issuer) -> None:
    introspector = ping.introspector(ping.client())
    token = ping.reference()
    ping.revoke(token)
    with pytest.raises(InvalidToken, match="inactive"):
        validate(introspector, token)
    assert ping.introspections == 1


def test_introspection_unreachable_or_unauthenticated_is_refused(ping: Issuer) -> None:
    from app.core.oidc_client import ClientIdentity

    stranger = ClientIdentity("service", RSAKey.generate_key(2048), "other")
    with pytest.raises(InvalidToken, match="introspection"):
        validate(ping.introspector(stranger), ping.reference())
    introspector = ping.introspector(ping.client())
    ping.online = False
    with pytest.raises(InvalidToken, match="introspection"):
        validate(introspector, ping.reference())


def test_introspection_answers_are_reused_for_a_short_time(ping: Issuer) -> None:
    now = [time.time()]
    introspector = ping.introspector(ping.client())
    introspector.clock = lambda: now[0]
    token = ping.reference()
    validate(introspector, token)
    validate(introspector, token)
    assert ping.introspections == 1
    now[0] += 31
    validate(introspector, token)
    assert ping.introspections == 2


def test_introspection_is_refused_for_a_profile_without_it() -> None:
    from app.core.oidc import OidcConfigError, OidcSettings, check

    def settings(profile: str, client: str = "") -> OidcSettings:
        return OidcSettings(
            _env_file=None,
            profile=profile,
            issuer=f"http://localhost:8080/{profile}",
            audience="api://local-api",
            token_mode="introspection",
            client_id=client,
            client_key=SecretStr("x" if client else ""),
            client_key_id="k" if client else "",
        )

    for profile in ("local-entra", "entra"):
        with pytest.raises(OidcConfigError, match="no introspection"):
            check(settings(profile))
    with pytest.raises(OidcConfigError, match="OIDC_CLIENT_ID, OIDC_CLIENT_KEY, OIDC_CLIENT_KEY_ID"):
        check(settings("local-ping"))
    found = check(settings("local-ping", client="service"))
    assert found.introspection


def test_introspection_answers_are_bounded_in_memory(ping: Issuer) -> None:
    introspector = ping.introspector(ping.client())
    introspector.maxsize = 2
    for _ in range(3):
        validate(introspector, ping.reference())
    assert len(introspector.cache) == 2
