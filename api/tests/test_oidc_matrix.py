"""The compatibility matrix: the module's flows against a real identity provider (core US-27, ADR-0045).

Managed by ai-factory-core (stack package `fastapi`): do not edit. Skipped unless `OIDC_MATRIX=1`.
Before a product's release it runs against an Entra ID test tenant and PingFederate staging
(`docs/runbooks/idp-compatibility-matrix.md`, managed); ai-factory-core's own CI runs it against Keycloak.
Each passing test confirms the profile values its docstring names.

Environment: `OIDC_PROFILE`, `OIDC_ISSUER`, `OIDC_AUDIENCE` (this API), `OIDC_CLIENT_ID`,
`OIDC_CLIENT_KEY`, `OIDC_CLIENT_KEY_ID` (the service's client, `private_key_jwt`),
`OIDC_MATRIX_UPSTREAM_AUDIENCE` and optionally `OIDC_MATRIX_UPSTREAM_SCOPE` (a called service the
identity team registered), and optionally `OIDC_MATRIX_USER_TOKEN` (a user's access token for this
API; the delegated and introspection flows are skipped without it). Nothing is printed or logged
but the flows' results.
"""

from __future__ import annotations

import asyncio

import pytest
from joserfc.jwk import RSAKey
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core import oidc, oidc_client
from app.core.oidc import OidcSettings, Principal


class Matrix(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="OIDC_MATRIX_")

    enabled: bool = Field(default=False, validation_alias="OIDC_MATRIX")
    upstream_audience: str = ""
    upstream_scope: str = ""
    user_token: SecretStr = SecretStr("")


MATRIX = Matrix()
pytestmark = pytest.mark.skipif(not MATRIX.enabled, reason="OIDC_MATRIX=1 runs it against a real provider")


@pytest.fixture(scope="module")
def settings() -> OidcSettings:
    found = OidcSettings()
    oidc.check(found)
    return found


@pytest.fixture(scope="module")
def source(settings: OidcSettings) -> oidc_client.TokenSource:
    return oidc_client.TokenSource(oidc.check(settings), settings.issuer, oidc_client.identity(settings))


def validated(settings: OidcSettings, token: str, audience: str) -> Principal:
    validator = oidc.from_settings(settings.model_copy(update={"audience": audience, "token_mode": "jwt"}))
    return asyncio.run(validator.validate(token))


def user_token() -> str:
    value = MATRIX.user_token.get_secret_value()
    if not value:
        pytest.skip("OIDC_MATRIX_USER_TOKEN is not set")
    return value


def test_a_user_token_validates_with_the_profile(settings: OidcSettings) -> None:
    """Confirms `subject`, `roles`, `scopes`, `name`, `algorithms` and `issuer` of the profile."""
    caller = validated(settings, user_token(), settings.audience)
    assert caller.subject
    assert caller.roles, "the user has no role in the profile's roles claim"
    assert caller.name, "the user's token has no display name in the profile's name claim"


def test_client_credentials_give_a_token_for_the_upstream(
    settings: OidcSettings, source: oidc_client.TokenSource
) -> None:
    """Confirms `request`, `assertion-audience` (private_key_jwt) and the `client` claim."""
    assert MATRIX.upstream_audience, "set OIDC_MATRIX_UPSTREAM_AUDIENCE"
    token = source.client_credentials("matrix", MATRIX.upstream_audience, MATRIX.upstream_scope or None)
    service = validated(settings, token, MATRIX.upstream_audience)
    assert service.client == settings.client_id


def test_the_provider_refuses_an_assertion_signed_with_another_key(settings: OidcSettings) -> None:
    """Confirms that the provider verifies the `private_key_jwt` assertion (GR-AUTH-008)."""
    assert MATRIX.upstream_audience, "set OIDC_MATRIX_UPSTREAM_AUDIENCE"
    own = oidc_client.identity(settings)
    stranger = oidc_client.ClientIdentity(own.client_id, RSAKey.generate_key(2048), own.key_id)
    source = oidc_client.TokenSource(oidc.check(settings), settings.issuer, stranger)
    with pytest.raises(oidc_client.TokenError):
        source.client_credentials("matrix", MATRIX.upstream_audience, MATRIX.upstream_scope or None)


def test_a_delegated_call_gets_a_token_for_the_upstream_naming_the_user(
    settings: OidcSettings, source: oidc_client.TokenSource
) -> None:
    """Confirms `delegation` (on-behalf-of or token exchange) and GR-AUTH-007's exchanged token."""
    assert MATRIX.upstream_audience, "set OIDC_MATRIX_UPSTREAM_AUDIENCE"
    inbound = user_token()
    caller = validated(settings, inbound, settings.audience)
    token = source.delegated("matrix", caller, MATRIX.upstream_audience, MATRIX.upstream_scope or None)
    assert token != inbound
    callee = validated(settings, token, MATRIX.upstream_audience)
    assert callee.subject == caller.subject


def test_introspection_answers_for_a_user_token(settings: OidcSettings) -> None:
    """Confirms `introspection` of the profile (skipped for a profile without it)."""
    profile = oidc.check(settings)
    if not profile.introspection:
        pytest.skip(f"profile {profile.id} has no introspection")
    inbound = user_token()
    introspector = oidc.from_settings(settings.model_copy(update={"token_mode": "introspection"}))
    caller = asyncio.run(introspector.validate(inbound))
    assert caller.subject == validated(settings, inbound, settings.audience).subject
