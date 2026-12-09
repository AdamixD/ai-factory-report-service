"""The upstream factory (ADR-0049) against a fake upstream on httpx2.MockTransport.

Managed by ai-factory-core (stack package `fastapi`, US-27): do not edit.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
from collections.abc import Iterator
from pathlib import Path

import httpx2
import pytest

from app.core import oidc_client, upstream
from app.core.logging import JsonFormatter, trace_id_var
from app.core.oidc import Principal
from app.core.settings import get_settings
from tests.oidc_issuer import Issuer

LIST = """\
schema: 1
upstreams:
  - name: catalog
    base-url-env: CATALOG_URL
    mode: basic
    in-idp: false
    secrets: {username: CATALOG_USER, password: CATALOG_PASSWORD}
  - name: rates
    base-url-env: RATES_URL
    mode: api-key
    in-idp: false
    header: X-Api-Key
    secrets: {api-key: RATES_KEY}
    timeout-seconds: 3
  - name: legacy
    base-url-env: LEGACY_URL
    mode: api-key
    in-idp: false
    header: key
    in: query
    reason: the vendor accepts the key only as a query parameter
    secrets: {api-key: LEGACY_KEY}
  - name: billing
    base-url-env: BILLING_URL
    mode: oidc-client-credentials
    in-idp: true
    audience: api://billing
  - name: reports
    base-url-env: REPORTS_URL
    mode: oidc-delegated
    in-idp: true
    audience: api://reports
    scope: api://reports/Reports.Read
"""


@pytest.fixture(autouse=True)
def configured(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    path = tmp_path / "upstreams.yaml"
    path.write_text(LIST, encoding="utf-8")
    for name, value in {
        "UPSTREAMS_FILE": str(path),
        "CATALOG_URL": "https://catalog.example.com",
        "CATALOG_USER": "svc",
        "CATALOG_PASSWORD": "basic-s3cr3t",
        "RATES_URL": "https://rates.example.com",
        "RATES_KEY": "key-s3cr3t",
        "LEGACY_URL": "https://legacy.example.com",
        "LEGACY_KEY": "legacy-s3cr3t",
        "BILLING_URL": "https://billing.example.com",
        "REPORTS_URL": "https://reports.example.com",
    }.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    upstream.upstreams.cache_clear()
    yield
    get_settings.cache_clear()
    upstream.upstreams.cache_clear()


def fake(seen: list[httpx2.Request]) -> httpx2.MockTransport:
    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json={"ok": True})

    return httpx2.MockTransport(handler)


def logged(action: object) -> str:
    buffer = io.StringIO()
    handler = logging.StreamHandler(buffer)
    handler.setFormatter(JsonFormatter("api"))
    logging.getLogger().addHandler(handler)
    previous = logging.getLogger().level
    logging.getLogger().setLevel(logging.INFO)
    try:
        assert callable(action)
        action()
    finally:
        logging.getLogger().removeHandler(handler)
        logging.getLogger().setLevel(previous)
    return buffer.getvalue()


def test_basic_sends_the_header_and_never_logs_the_secret() -> None:
    seen: list[httpx2.Request] = []
    with upstream.client("catalog", transport=fake(seen)) as client:
        output = logged(lambda: client.get("/products"))
    expected = base64.b64encode(b"svc:basic-s3cr3t").decode()
    assert seen[0].headers["authorization"] == f"Basic {expected}"
    assert "basic-s3cr3t" not in output
    assert expected not in output
    entry = json.loads(output.splitlines()[-1])
    assert entry["event"] == "upstream_called"
    assert entry["upstream"] == "catalog"
    assert entry["status"] == 200


def test_api_key_in_a_header_with_timeout_and_traceparent() -> None:
    seen: list[httpx2.Request] = []
    token = trace_id_var.set("4bf92f3577b34da6a3ce929d0e0e4736")
    try:
        with upstream.client("rates", transport=fake(seen)) as client:
            output = logged(lambda: client.get("/rates"))
            assert client.timeout.read == 3
    finally:
        trace_id_var.reset(token)
    assert seen[0].headers["x-api-key"] == "key-s3cr3t"
    assert seen[0].headers["traceparent"].startswith("00-4bf92f3577b34da6a3ce929d0e0e4736-")
    assert "key-s3cr3t" not in output


def test_api_key_in_a_query_parameter_when_the_list_gives_a_reason() -> None:
    seen: list[httpx2.Request] = []
    with upstream.client("legacy", transport=fake(seen)) as client:
        output = logged(lambda: client.get("/items"))
    assert seen[0].url.params["key"] == "legacy-s3cr3t"
    assert "legacy-s3cr3t" not in output


def test_GR_AUTH_002_basic_on_an_upstream_in_the_identity_provider_is_refused() -> None:
    entries = {
        "schema": 1,
        "upstreams": [{"name": "x", "base-url-env": "X_URL", "mode": "basic", "in-idp": True}],
    }
    with pytest.raises(upstream.UpstreamError, match="GR-AUTH-002"):
        upstream.parse(entries)


@pytest.fixture
def issuer(monkeypatch: pytest.MonkeyPatch) -> Issuer:
    """The in-process issuer as the service's identity provider (core US-27)."""
    found = Issuer()
    source = found.token_source(found.client("service", roles=["Invoice.Reader"]))
    monkeypatch.setattr(oidc_client, "token_source", lambda: source)
    return found


def bearer(request: httpx2.Request) -> str:
    scheme, _, token = request.headers["authorization"].partition(" ")
    assert scheme == "Bearer"
    return token


def test_client_credentials_send_a_token_for_the_upstreams_audience(issuer: Issuer) -> None:
    seen: list[httpx2.Request] = []
    with upstream.client("billing", transport=fake(seen)) as client:
        output = logged(lambda: (client.get("/invoices"), client.get("/invoices")))
    token = bearer(seen[0])
    assert bearer(seen[1]) == token
    assert issuer.token_requests == 1
    caller = asyncio.run(issuer.validator_for("api://billing").validate(token))
    assert caller.client == "service"
    assert caller.roles == {"Invoice.Reader"}
    assert token not in output


def test_GR_AUTH_007_a_delegated_call_sends_an_exchanged_token_never_the_callers(issuer: Issuer) -> None:
    inbound = issuer.token(oid="user-1", roles=["Report.Reader"])
    caller = asyncio.run(issuer.validator().validate(inbound))
    seen: list[httpx2.Request] = []
    with upstream.client("reports", on_behalf_of=caller, transport=fake(seen)) as client:
        output = logged(lambda: client.get("/reports/1"))
    sent = bearer(seen[0])
    assert sent != inbound
    callee = asyncio.run(issuer.validator_for("api://reports").validate(sent))
    assert callee.subject == "user-1"
    assert callee.client == "service"
    assert inbound not in output
    assert sent not in output


def test_a_refused_client_assertion_never_reaches_the_upstream(monkeypatch: pytest.MonkeyPatch) -> None:
    issuer = Issuer()
    issuer.client("service")
    from joserfc.jwk import RSAKey

    stranger = oidc_client.ClientIdentity("service", RSAKey.generate_key(2048), "other-key")
    source = issuer.token_source(stranger)
    monkeypatch.setattr(oidc_client, "token_source", lambda: source)
    seen: list[httpx2.Request] = []
    with upstream.client("billing", transport=fake(seen)) as client, pytest.raises(oidc_client.TokenError):
        client.get("/invoices")
    assert seen == []
    assert issuer.refusals == ["signature"]


def test_GR_AUTH_007_a_delegated_upstream_needs_the_callers_principal(issuer: Issuer) -> None:
    with pytest.raises(upstream.UpstreamError, match="on_behalf_of"):
        upstream.client("reports")
    with pytest.raises(upstream.UpstreamError, match="on_behalf_of"):
        upstream.client("reports", on_behalf_of=Principal(subject="user-1"))


def test_on_behalf_of_is_refused_for_other_modes(issuer: Issuer) -> None:
    caller = asyncio.run(issuer.validator().validate(issuer.token()))
    for name in ("billing", "catalog"):
        with pytest.raises(upstream.UpstreamError, match="only for an oidc-delegated"):
            upstream.client(name, on_behalf_of=caller)


def test_an_oidc_upstream_needs_its_audience_and_the_identity_provider() -> None:
    for entry in (
        {"name": "x", "base-url-env": "X_URL", "mode": "oidc-client-credentials", "in-idp": True},
        {
            "name": "x",
            "base-url-env": "X_URL",
            "mode": "oidc-delegated",
            "in-idp": False,
            "audience": "api://x",
        },
    ):
        with pytest.raises(upstream.UpstreamError, match="audience"):
            upstream.parse({"schema": 1, "upstreams": [entry]})


def test_a_missing_client_identity_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("OIDC_CLIENT_ID", "OIDC_CLIENT_KEY", "OIDC_CLIENT_KEY_ID"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("OIDC_PROFILE", "local-entra")
    monkeypatch.setenv("OIDC_ISSUER", "http://localhost:8080/local-entra")
    monkeypatch.setenv("OIDC_AUDIENCE", "api://local-api")
    oidc_client.token_source.cache_clear()
    try:
        with pytest.raises(upstream.UpstreamError, match="OIDC_CLIENT_ID"):
            upstream.client("billing")
    finally:
        oidc_client.token_source.cache_clear()


def test_GR_AUTH_001_an_upstream_outside_the_list_has_no_client() -> None:
    with pytest.raises(upstream.UpstreamError, match="GR-AUTH-001"):
        upstream.client("unknown")


def test_https_is_required_outside_development_hosts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CATALOG_URL", "http://catalog.example.com")
    with pytest.raises(upstream.UpstreamError, match="https"):
        upstream.client("catalog")
    monkeypatch.setenv("CATALOG_URL", "http://localhost:9000")
    assert upstream.client("catalog").base_url.host == "localhost"


def test_a_missing_secret_is_named_without_its_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RATES_KEY")
    with pytest.raises(upstream.UpstreamError, match="RATES_KEY"):
        upstream.client("rates")
