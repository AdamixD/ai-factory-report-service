"""The service's OIDC client (core US-27, ADR-0045, ADR-0049): client credentials, delegated calls,
the token cache, the client identity and the issuer's checks of the client assertion.

Managed by ai-factory-core (stack package `fastapi`): do not edit.
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlencode

import httpx2
import pytest
from joserfc import jwt
from joserfc.jwk import ECKey, RSAKey
from pydantic import SecretStr

from app.core.oidc import OidcConfigError, OidcSettings, Principal
from app.core.oidc_client import ClientIdentity, MemoryTokenCache, TokenError, identity
from tests.oidc_issuer import ASSERTION_TYPE, Issuer


def principal_of(issuer: Issuer, **claims: object) -> Principal:
    return asyncio.run(issuer.validator().validate(issuer.token(**claims)))


def audience_of(issuer: Issuer, token: str, audience: str) -> Principal:
    return asyncio.run(issuer.validator_for(audience).validate(token))


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


# --- client credentials (US1)


def test_client_credentials_give_a_token_for_the_upstream() -> None:
    issuer = Issuer()
    source = issuer.token_source(issuer.client("service", roles=["Ledger.Reader"]))
    token = source.client_credentials("ledger", "api://ledger")
    caller = audience_of(issuer, token, "api://ledger")
    assert caller.client == "service"
    assert caller.roles == {"Ledger.Reader"}
    assert issuer.grants == ["client_credentials"]


def test_the_ping_profile_asks_with_the_audience_parameter() -> None:
    issuer = Issuer("https://issuer.test/local-ping", profile="local-ping")
    source = issuer.token_source(issuer.client())
    token = source.client_credentials("ledger", "api://ledger", "ledger.read")
    assert audience_of(issuer, token, "api://ledger").client == "service"


@pytest.mark.parametrize(("profile", "header"), [("local-entra", "x5t#S256"), ("local-ping", "kid")])
def test_the_assertion_names_the_key_in_the_profiles_header(profile: str, header: str) -> None:
    issuer = Issuer(f"https://issuer.test/{profile}", profile=profile)
    client = issuer.client()
    issuer.token_source(client).client_credentials("ledger", "api://ledger")
    assert issuer.assertion_headers[0][header] == client.key_id
    assert issuer.assertion_headers[0]["alg"] == "RS256"


def test_a_cached_token_is_reused_until_shortly_before_it_expires() -> None:
    issuer = Issuer()
    clock = Clock()
    source = issuer.token_source(issuer.client(), MemoryTokenCache(clock=clock))
    source.clock = clock
    first = source.client_credentials("ledger", "api://ledger")
    clock.now += 239  # lifetime 300 s, the last 60 s are never used
    assert source.client_credentials("ledger", "api://ledger") == first
    assert issuer.token_requests == 1
    clock.now += 2
    source.client_credentials("ledger", "api://ledger")
    assert issuer.token_requests == 2


def test_a_short_lived_token_is_not_cached() -> None:
    issuer = Issuer()
    issuer.lifetime = 60
    source = issuer.token_source(issuer.client())
    source.client_credentials("ledger", "api://ledger")
    source.client_credentials("ledger", "api://ledger")
    assert issuer.token_requests == 2


def test_the_cache_is_bounded_and_drops_the_least_recently_used() -> None:
    clock = Clock()
    cache = MemoryTokenCache(maxsize=2, clock=clock)
    cache.put("a", "token-a", 2000.0)
    cache.put("b", "token-b", 2000.0)
    assert cache.get("a") == "token-a"
    cache.put("c", "token-c", 2000.0)
    assert cache.get("b") is None
    assert cache.get("a") == "token-a"
    assert len(cache) == 2
    clock.now = 2000.0
    assert cache.get("a") is None


def test_an_unregistered_key_is_refused_and_nothing_is_cached() -> None:
    issuer = Issuer()
    issuer.client("service")
    stranger = ClientIdentity("service", RSAKey.generate_key(2048), "other-key")
    source = issuer.token_source(stranger)
    with pytest.raises(TokenError, match="invalid_client"):
        source.client_credentials("ledger", "api://ledger")
    assert issuer.refusals == ["signature"]
    assert source.cache.get("cc:ledger") is None


def unreachable(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ConnectError("connection refused", request=request)


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        (unreachable, "ConnectError"),
        (lambda _: httpx2.Response(500, text="<html>down</html>"), "HTTPStatusError"),
        (lambda _: httpx2.Response(200, text="<html>not a token answer</html>"), "ValueError"),
        (lambda _: httpx2.Response(200, json={"token_type": "Bearer"}), "no_access_token"),
    ],
)
def test_a_failing_token_endpoint_names_the_upstream_and_caches_nothing(
    answer: Callable[[httpx2.Request], httpx2.Response], error: str, caplog: pytest.LogCaptureFixture
) -> None:
    issuer = Issuer()
    source = issuer.token_source(issuer.client())
    source.token_endpoint()  # discovery succeeds; then the token endpoint fails

    def handler(request: httpx2.Request) -> httpx2.Response:
        return answer(request) if request.url.path.endswith("/token") else issuer.handle(request)

    source.transport = httpx2.MockTransport(handler)
    with caplog.at_level(logging.WARNING), pytest.raises(TokenError, match="ledger") as raised:
        source.client_credentials("ledger", "api://ledger")
    assert raised.value.error == error
    assert source.cache.get("cc:ledger") is None
    logged = " ".join(json.dumps(record.__dict__, default=str) for record in caplog.records)
    assert "eyJ" not in logged  # no assertion or token in a message or an extra field


def test_discovery_without_a_token_endpoint_is_a_token_error() -> None:
    issuer = Issuer()
    source = issuer.token_source(issuer.client())

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("/.well-known/openid-configuration"):
            return httpx2.Response(200, json={"issuer": issuer.issuer})
        return issuer.handle(request)

    source.transport = httpx2.MockTransport(handler)
    with pytest.raises(TokenError, match="ValueError"):
        source.client_credentials("ledger", "api://ledger")
    assert issuer.token_requests == 0


# --- the issuer verifies the client assertion (private_key_jwt, RFC 7523)


def assertion_form(issuer: Issuer, client: ClientIdentity, **overrides: object) -> dict[str, str]:
    now = int(time.time())
    claims: dict[str, object] = {
        "iss": client.client_id,
        "sub": client.client_id,
        "aud": issuer.token_endpoint,
        "iat": now,
        "exp": now + 60,
        "jti": str(uuid.uuid4()),
    }
    claims.update(overrides)
    signed = jwt.encode({"alg": "RS256", "kid": client.key_id}, claims, client.key)
    return {
        "grant_type": "client_credentials",
        "scope": "api://ledger/.default",
        "client_assertion_type": ASSERTION_TYPE,
        "client_assertion": signed,
    }


def post(issuer: Issuer, form: dict[str, str]) -> int:
    with httpx2.Client(transport=issuer.transport()) as client:
        return client.post(
            issuer.token_endpoint,
            content=urlencode(form),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        ).status_code


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"aud": "https://other.test/token"}, "aud"),
        ({"exp": int(time.time()) - 10}, "exp"),
        ({"exp": int(time.time()) + 3600}, "exp"),
        ({"sub": "someone-else"}, "sub"),
        ({"jti": None}, "jti"),
    ],
)
def test_a_wrong_client_assertion_is_refused(overrides: dict[str, object], reason: str) -> None:
    issuer = Issuer()
    client = issuer.client()
    form = assertion_form(issuer, client, **overrides)
    assert post(issuer, form) == 401
    assert issuer.refusals == [reason]


def test_a_replayed_client_assertion_is_refused() -> None:
    issuer = Issuer()
    form = assertion_form(issuer, issuer.client())
    assert post(issuer, form) == 200
    assert post(issuer, form) == 401
    assert issuer.refusals == ["jti"]


def test_a_request_without_an_assertion_is_refused() -> None:
    issuer = Issuer()
    issuer.client()
    assert post(issuer, {"grant_type": "client_credentials", "client_id": "service"}) == 401
    assert issuer.refusals == ["no assertion"]


# --- delegated calls (US2)


@pytest.mark.parametrize(
    ("profile", "grant"),
    [
        ("local-entra", "urn:ietf:params:oauth:grant-type:jwt-bearer"),
        ("local-ping", "urn:ietf:params:oauth:grant-type:token-exchange"),
    ],
)
def test_GR_AUTH_007_a_delegated_token_is_issued_to_the_upstream_for_the_user(
    profile: str, grant: str
) -> None:
    issuer = Issuer(f"https://issuer.test/{profile}", profile=profile)
    source = issuer.token_source(issuer.client())
    user = issuer.profile.subject
    caller = principal_of(issuer, roles=["Report.Reader"], **{user: "user-1"})
    token = source.delegated("reports", caller, "api://reports")
    assert token != caller.inbound_token
    callee = audience_of(issuer, token, "api://reports")
    assert callee.subject == "user-1"
    assert callee.roles == {"Report.Reader"}
    assert callee.client == "service"
    assert issuer.grants == [grant]


def test_delegated_tokens_are_cached_per_caller() -> None:
    issuer = Issuer()
    source = issuer.token_source(issuer.client())
    first = principal_of(issuer, oid="user-1")
    second = principal_of(issuer, oid="user-2")
    a = source.delegated("reports", first, "api://reports")
    assert source.delegated("reports", first, "api://reports") == a
    b = source.delegated("reports", second, "api://reports")
    assert a != b
    assert audience_of(issuer, b, "api://reports").subject == "user-2"
    assert issuer.token_requests == 2


def test_a_delegated_call_needs_the_callers_token() -> None:
    issuer = Issuer()
    source = issuer.token_source(issuer.client())
    with pytest.raises(TokenError, match="no_inbound_token"):
        source.delegated("reports", Principal(subject="user-1"), "api://reports")


def test_a_foreign_subject_token_is_refused_by_the_issuer() -> None:
    issuer = Issuer()
    source = issuer.token_source(issuer.client())
    foreign = Principal(subject="user-1", inbound_token=Issuer().token())
    with pytest.raises(TokenError, match="invalid_grant"):
        source.delegated("reports", foreign, "api://reports")


def test_the_principal_never_shows_its_token() -> None:
    issuer = Issuer()
    caller = principal_of(issuer, oid="user-1")
    assert caller.inbound_token
    assert caller.inbound_token not in repr(caller)
    assert caller == Principal(
        subject=caller.subject,
        roles=caller.roles,
        scopes=caller.scopes,
        client=caller.client,
        issuer=caller.issuer,
    )


def test_tokens_and_assertions_never_reach_the_log() -> None:
    issuer = Issuer()
    issuer.client("service")
    stranger = ClientIdentity("service", RSAKey.generate_key(2048), "other-key")
    buffer = io.StringIO()
    handler = logging.StreamHandler(buffer)
    logging.getLogger().addHandler(handler)
    try:
        caller = principal_of(issuer, oid="user-1")
        with pytest.raises(TokenError):
            issuer.token_source(stranger).delegated("reports", caller, "api://reports")
    finally:
        logging.getLogger().removeHandler(handler)
    assert caller.inbound_token is not None
    assert caller.inbound_token not in buffer.getvalue()
    assert "eyJ" not in buffer.getvalue()


# --- the client identity (GR-AUTH-008)


def settings(**values: str) -> OidcSettings:
    base = {"client_id": "service", "client_key_id": "key-1"}
    base.update(values)
    return OidcSettings(
        _env_file=None,
        client_id=base["client_id"],
        client_key=SecretStr(base.get("client_key", "")),
        client_key_id=base["client_key_id"],
    )


def jwk(key: RSAKey | ECKey, **extra: str) -> str:
    return json.dumps({**key.as_dict(private=True), **extra})


@pytest.mark.parametrize(
    ("make", "kind"),
    [
        (lambda: jwk(RSAKey.generate_key(2048), kid="key-1"), RSAKey),
        (lambda: jwk(ECKey.generate_key("P-256")), ECKey),
        (lambda: RSAKey.generate_key(2048).as_pem(private=True).decode(), RSAKey),
    ],
)
def test_the_client_key_is_a_one_line_jwk_or_a_pem(make: Callable[[], str], kind: type) -> None:
    found = identity(settings(client_key=make()))
    assert isinstance(found.key, kind)
    assert found.key_id == "key-1"
    assert "PRIVATE" not in repr(found)


@pytest.mark.parametrize(
    ("values", "named"),
    [
        ({"client_id": ""}, "OIDC_CLIENT_ID"),
        ({}, "OIDC_CLIENT_KEY"),
        ({"client_key": "x", "client_key_id": ""}, "OIDC_CLIENT_KEY_ID"),
        ({"client_key": "not-a-key-s3cr3t"}, "OIDC_CLIENT_KEY"),
        ({"client_key": jwk(RSAKey.generate_key(2048), kid="other")}, "OIDC_CLIENT_KEY"),
    ],
)
def test_a_missing_or_unreadable_identity_is_named_without_its_value(
    values: dict[str, str], named: str
) -> None:
    with pytest.raises(OidcConfigError, match=named) as raised:
        identity(settings(**values))
    assert "s3cr3t" not in str(raised.value)


def test_a_public_key_is_refused() -> None:
    public = json.dumps(RSAKey.generate_key(2048).as_dict(private=False))
    with pytest.raises(OidcConfigError, match="public key"):
        identity(settings(client_key=public))


def test_the_dev_key_script_writes_a_usable_identity_and_prints_only_the_public_key(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from scripts.dev_token import main

    env = tmp_path / ".env"
    assert main(["--new-client-key", str(env)]) == 0
    lines = dict(line.split("=", 1) for line in env.read_text(encoding="utf-8").splitlines())
    found = identity(settings(client_key=lines["OIDC_CLIENT_KEY"], client_key_id=lines["OIDC_CLIENT_KEY_ID"]))
    assert found.key_id == lines["OIDC_CLIENT_KEY_ID"]
    assert env.stat().st_mode & 0o777 == 0o600
    printed = capsys.readouterr().out
    private = json.loads(lines["OIDC_CLIENT_KEY"])
    assert private["d"] not in printed
    assert json.loads(printed.splitlines()[-1])["n"] == private["n"]
