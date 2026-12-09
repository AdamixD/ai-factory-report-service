"""OIDC client of the service: client credentials, delegated calls and introspection (ADR-0045, ADR-0049).

Managed by ai-factory-core (stack package `fastapi`, US-27): do not edit; a change comes from core
with product sync. Application code never imports it: it calls `app.core.upstream.client(name)` or
`client(name, on_behalf_of=principal)`, and the API validates tokens through `app.core.auth`.

- The service has one client at its identity provider (`OIDC_CLIENT_ID`), authenticated with
  `private_key_jwt` (RFC 7523): `OIDC_CLIENT_KEY` holds the private key as a one-line JWK or a PEM,
  `OIDC_CLIENT_KEY_ID` its key id. There is no client secret (GR-AUTH-008); mTLS is not offered yet.
- `oidc-client-credentials` asks for a token for the upstream's audience; `oidc-delegated` exchanges
  the caller's token for one issued to the upstream (on-behalf-of or RFC 8693 token exchange, as
  the profile says). The received token is never sent on (GR-AUTH-007).
- Tokens are cached behind `TokenCache` (in process memory by default) until 60 s before they
  expire, delegated ones per caller's token; a token, an assertion or a key never reaches a log.
  A shared cache (for many replicas with many delegated calls) is a later implementation of the
  same protocol.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Generator
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Protocol

import httpx2
from authlib.integrations.base_client import OAuthError  # type: ignore[import-untyped]
from authlib.integrations.httpx_client import AsyncOAuth2Client, OAuth2Client  # type: ignore[import-untyped]
from authlib.oauth2.rfc7523 import PrivateKeyJWT, private_key_jwt_sign  # type: ignore[import-untyped]
from joserfc.errors import JoseError
from joserfc.jwk import ECKey, RSAKey

from app.core.oidc import (
    Discovery,
    IntrospectionFailed,
    OidcConfigError,
    OidcSettings,
    Principal,
    Profile,
    check,
    discover,
    missing_client,
)

logger = logging.getLogger(__name__)

EXPIRY_MARGIN = 60.0  # seconds before its expiry a cached token is no longer used
CACHE_SIZE = 1024
TIMEOUT = 10.0
ASSERTION_LIFETIME = 60  # seconds; a fresh `jti` on every assertion
EXCHANGE_GRANT = "urn:ietf:params:oauth:grant-type:token-exchange"  # RFC 8693
JWT_BEARER = "urn:ietf:params:oauth:grant-type:jwt-bearer"  # on-behalf-of (RFC 7523 grant)
ACCESS_TYPE = "urn:ietf:params:oauth:token-type:access_token"
ON_BEHALF_OF = {"requested_token_use": "on_behalf_of"}
ACCESS_HINT = {"token_type_hint": "access_token"}


class TokenError(Exception):
    """The identity provider gave no token for an upstream; names the error code, never a token."""

    def __init__(self, upstream: str, error: str) -> None:
        super().__init__(f"{upstream}: the identity provider refused a token ({error})")
        self.upstream = upstream
        self.error = error


@dataclass(frozen=True)
class ClientIdentity:
    client_id: str
    key: RSAKey | ECKey
    key_id: str

    def __repr__(self) -> str:  # the key never reaches a log or a traceback
        return f"ClientIdentity(client_id={self.client_id!r}, key_id={self.key_id!r})"


def identity(settings: OidcSettings) -> ClientIdentity:
    """The service's client identity, or OidcConfigError naming the variable (never a value)."""
    missing = missing_client(settings)
    if missing:
        raise OidcConfigError(f"{', '.join(missing)} not set: the service's client at the identity provider")
    text = settings.client_key.get_secret_value().strip()
    key: RSAKey | ECKey
    try:
        if text.startswith("{"):
            found = json.loads(text)
            if not isinstance(found, dict) or found.get("kty") not in {"RSA", "EC"}:
                raise ValueError("not an RSA or EC JWK")
            if found.get("kid", settings.client_key_id) != settings.client_key_id:
                raise ValueError("the JWK's kid differs from OIDC_CLIENT_KEY_ID")
            key = RSAKey.import_key(found) if found["kty"] == "RSA" else ECKey.import_key(found)
        else:
            key = ECKey.import_key(text) if "EC PRIVATE KEY" in text else RSAKey.import_key(text)
    except (ValueError, TypeError, KeyError, JoseError) as exc:
        raise OidcConfigError(f"OIDC_CLIENT_KEY is not a private JWK or PEM ({type(exc).__name__})") from exc
    if not key.is_private:
        raise OidcConfigError("OIDC_CLIENT_KEY holds a public key; the service needs its private key")
    return ClientIdentity(settings.client_id, key, settings.client_key_id)


class TokenCache(Protocol):
    """Where obtained tokens wait for their next use; keys never contain a token."""

    def get(self, key: str) -> str | None: ...

    def put(self, key: str, token: str, expires_at: float) -> None: ...


class MemoryTokenCache:
    """The default cache: in process memory, least recently used out, at most `maxsize` entries."""

    def __init__(self, maxsize: int = CACHE_SIZE, clock: Callable[[], float] = time.monotonic) -> None:
        self.maxsize = maxsize
        self.clock = clock
        self.entries: OrderedDict[str, tuple[str, float]] = OrderedDict()
        self.lock = threading.Lock()

    def get(self, key: str) -> str | None:
        with self.lock:
            entry = self.entries.get(key)
            if entry is None:
                return None
            if entry[1] <= self.clock():
                del self.entries[key]
                return None
            self.entries.move_to_end(key)
            return entry[0]

    def put(self, key: str, token: str, expires_at: float) -> None:
        with self.lock:
            self.entries[key] = (token, expires_at)
            self.entries.move_to_end(key)
            while len(self.entries) > self.maxsize:
                self.entries.popitem(last=False)

    def __len__(self) -> int:
        return len(self.entries)


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class TokenSource:
    """Tokens for upstreams in the identity provider, obtained with the service's client identity."""

    def __init__(
        self,
        profile: Profile,
        issuer: str,
        client: ClientIdentity,
        cache: TokenCache | None = None,
        *,
        transport: httpx2.BaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.profile = profile
        self.issuer = issuer.rstrip("/")
        self.client = client
        self.cache: TokenCache = cache if cache is not None else MemoryTokenCache(clock=clock)
        self.transport = transport
        self.clock = clock
        self.metadata: dict[str, Any] | None = None
        self.lock = threading.Lock()

    def token_endpoint(self) -> str:
        with self.lock:
            if self.metadata is None:
                self.metadata = discover(self.issuer, self.transport)
            endpoint = self.metadata.get("token_endpoint")
        if not isinstance(endpoint, str):
            raise ValueError("discovery names no token endpoint")
        return endpoint

    def oauth(self, endpoint: str) -> OAuth2Client:
        session = OAuth2Client(
            client_id=self.client.client_id,
            client_secret=self.client.key,  # the private key signs the assertion; it is not sent
            token_endpoint_auth_method=PrivateKeyJWT.name,
            timeout=TIMEOUT,
            transport=self.transport,
        )
        session.register_client_auth_method(assertion(endpoint, self.client, self.profile))
        return session

    def audience(self, audience: str, scope: str | None) -> dict[str, str]:
        """How this profile asks for a token for `audience` (research R5 of core spec 304)."""
        if self.profile.request == "scope-default":
            return {"scope": scope or f"{audience.rstrip('/')}/.default"}
        return {"audience": audience, **({"scope": scope} if scope else {})}

    def fetch(self, upstream: str, key: str, **params: str) -> str:
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        try:
            endpoint = self.token_endpoint()
            with self.oauth(endpoint) as session:
                answer = session.fetch_token(endpoint, **params)
        except OAuthError as exc:
            logger.warning("oidc_token_refused", extra={"upstream": upstream, "error": exc.error})
            raise TokenError(upstream, str(exc.error)) from exc
        except (httpx2.HTTPError, ValueError) as exc:
            logger.warning("oidc_token_failed", extra={"upstream": upstream, "error": type(exc).__name__})
            raise TokenError(upstream, type(exc).__name__) from exc
        token = answer.get("access_token")
        if not isinstance(token, str) or not token:
            raise TokenError(upstream, "no_access_token")
        lifetime = answer.get("expires_in")
        if isinstance(lifetime, int | float) and not isinstance(lifetime, bool) and lifetime > EXPIRY_MARGIN:
            self.cache.put(key, token, self.clock() + float(lifetime) - EXPIRY_MARGIN)
        return token

    def client_credentials(self, upstream: str, audience: str, scope: str | None = None) -> str:
        return self.fetch(
            upstream,
            f"cc:{upstream}",
            grant_type="client_credentials",
            **self.audience(audience, scope),
        )

    def delegated(self, upstream: str, principal: Principal, audience: str, scope: str | None = None) -> str:
        inbound = principal.inbound_token
        if not inbound:
            raise TokenError(upstream, "no_inbound_token")
        key = f"obo:{upstream}:{digest(inbound)}"
        if self.profile.delegation == "on-behalf-of":
            return self.fetch(
                upstream,
                key,
                grant_type=JWT_BEARER,
                assertion=inbound,
                **ON_BEHALF_OF,
                **self.audience(audience, scope),
            )
        return self.fetch(
            upstream,
            key,
            grant_type=EXCHANGE_GRANT,
            subject_token=inbound,
            subject_token_type=ACCESS_TYPE,
            requested_token_type=ACCESS_TYPE,
            **self.audience(audience, scope),
        )


class SigningClient(Protocol):
    client_id: str
    client_secret: RSAKey | ECKey


class ShortAssertion(PrivateKeyJWT):  # type: ignore[misc]  # Authlib has no type hints
    """`private_key_jwt` with a short-lived assertion and a new `jti` each time (Authlib's default
    lives an hour, and a fixed claims dict would repeat its `jti`)."""

    def sign(self, auth: SigningClient, token_endpoint: str) -> str:
        signed: str = private_key_jwt_sign(
            auth.client_secret,
            client_id=auth.client_id,
            token_endpoint=token_endpoint,
            header=self.headers,
            alg=self.alg,
            expires_in=ASSERTION_LIFETIME,
        )
        return signed


def assertion(token_endpoint: str, client: ClientIdentity, profile: Profile) -> ShortAssertion:
    """`private_key_jwt` with the token endpoint as the assertion's audience (core spec 304, R4) and
    the key named in the profile's header (`kid`, or `x5t#S256` for Entra ID)."""
    method = ShortAssertion(token_endpoint, headers={profile.key_header: client.key_id})
    method.alg = "ES256" if isinstance(client.key, ECKey) else "RS256"
    return method


class BearerAuth(httpx2.Auth):
    """Sets `Authorization: Bearer` from `token()` on every request (cached by the source)."""

    def __init__(self, token: Callable[[], str]) -> None:
        self.token = token

    def auth_flow(self, request: httpx2.Request) -> Generator[httpx2.Request, httpx2.Response]:
        request.headers["Authorization"] = f"Bearer {self.token()}"
        yield request


@lru_cache
def token_source() -> TokenSource:
    """The service's token source from the environment; OidcConfigError when it cannot be built."""
    settings = OidcSettings()
    return TokenSource(check(settings), settings.issuer, identity(settings))


def introspection(
    client: ClientIdentity,
    profile: Profile,
    discovery: Discovery,
    transport: httpx2.AsyncBaseTransport | None = None,
) -> Callable[[str], Awaitable[dict[str, Any]]]:
    """The introspection call (RFC 7662) of `Introspector`, authenticated with `private_key_jwt`."""

    async def ask(token: str) -> dict[str, Any]:
        try:
            metadata = await discovery.get()
            endpoint = metadata.get("introspection_endpoint")
            token_endpoint = metadata.get("token_endpoint")
            if not isinstance(endpoint, str) or not isinstance(token_endpoint, str):
                raise IntrospectionFailed(f"profile {profile.id}: discovery names no introspection endpoint")
            async with AsyncOAuth2Client(
                client_id=client.client_id,
                client_secret=client.key,
                token_endpoint_auth_method=PrivateKeyJWT.name,
                timeout=TIMEOUT,
                transport=transport,
            ) as session:
                session.register_client_auth_method(assertion(token_endpoint, client, profile))
                answer = await session.introspect_token(endpoint, token=token, **ACCESS_HINT)
                answer.raise_for_status()
                value = answer.json()
        except (httpx2.HTTPError, ValueError, OAuthError) as exc:
            raise IntrospectionFailed(type(exc).__name__) from exc
        if not isinstance(value, dict):
            raise IntrospectionFailed("the answer is not an object")
        return value

    return ask
