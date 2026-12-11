"""OIDC resource server: settings, identity-provider profiles, the key set, token validation.

Managed by ai-factory-core (stack package `fastapi`, US-15, US-27, ADR-0045): do not edit; a
change comes from core with product sync. The product's own rules are in `app/authz.py`.

A profile describes one identity provider; the service picks it from the environment
(`OIDC_PROFILE`, `OIDC_ISSUER`, `OIDC_AUDIENCE`). This is the only module that names a
provider's claims (GR-AUTH-006). Values marked unconfirmed wait for the compatibility matrix
of a real tenant (the product's `docs/runbooks/idp-compatibility-matrix.md`, managed).

Tokens are validated locally (`OIDC_TOKEN_MODE=jwt`, the default) or, for a provider that issues
reference tokens, by introspection (RFC 7662, `OIDC_TOKEN_MODE=introspection`) with the service's
client identity (`OIDC_CLIENT_ID`, `OIDC_CLIENT_KEY`, `OIDC_CLIENT_KEY_ID`; GR-AUTH-008). One
identity provider per service: a product calling services in two providers needs a new ADR.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import ipaddress
import json
import logging
import math
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx2
from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import KeySet
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

REFETCH_INTERVAL = 30.0  # seconds between two fetches of the key set
FETCH_TIMEOUT = 5.0
INTROSPECTION = "introspection"  # OIDC_TOKEN_MODE of reference tokens
INTROSPECTION_TTL = 30.0  # seconds an introspection answer is reused, never past the token's expiry


@dataclass(frozen=True)
class Principal:
    """The authenticated caller: a user or, with client credentials, an application."""

    subject: str
    roles: frozenset[str] = frozenset()
    scopes: frozenset[str] = frozenset()
    client: str | None = None
    issuer: str | None = None
    # The token the caller sent: only app.core.oidc_client reads it, to exchange it for a delegated
    # call; never forwarded, never logged, never read by application code (GR-AUTH-007).
    inbound_token: str | None = field(default=None, repr=False, compare=False, hash=False)
    # The user's display name from the profile's name claim (core T-56); None for a token without
    # one, as with client credentials. Personal data: left out of the representation, never logged.
    name: str | None = field(default=None, repr=False)


Delegation = Literal["on-behalf-of", "token-exchange"]
AudienceRequest = Literal["scope-default", "audience"]


@dataclass(frozen=True)
class Profile:
    id: str
    subject: str  # claim of the stable subject
    roles: str  # claim of the application roles `<Object>.<Role>` (never a groups claim)
    scopes: str  # claim of the delegated scopes; scopes never grant a role
    client: str  # claim of the calling client
    algorithms: tuple[str, ...]
    local: bool = False  # development and CI only; refused in production (GR-AUTH-005)
    issuer: re.Pattern[str] | None = None  # production issuers; None: any https, non-loopback
    unconfirmed: tuple[str, ...] = ()
    # Outbound (core US-27): how a delegated call gets a token for the callee (on-behalf-of or
    # RFC 8693 token exchange), how a token for an audience is asked for (`scope=<audience>/.default`
    # or `audience=<audience>`), and whether the provider offers introspection (RFC 7662).
    delegation: Delegation = "token-exchange"
    request: AudienceRequest = "audience"
    introspection: bool = False
    # The header of the client assertion that names the service's key (OIDC_CLIENT_KEY_ID): `kid`, or
    # Entra ID's `x5t#S256` (the SHA-256 thumbprint of the certificate registered for the key).
    key_header: str = "kid"
    name: str = "name"  # claim of the user's display name (OIDC standard claim; absent: Principal.name None)


ENTRA_ISSUER = re.compile(r"https://login\.microsoftonline\.com/[0-9a-f-]{36}/v2\.0")

# The client assertion's audience is the token endpoint for every profile (Entra ID requires it).
OUTBOUND_UNCONFIRMED = ("delegation", "request", "introspection", "assertion-audience", "key-header")

PROFILES: dict[str, Profile] = {
    "entra": Profile(
        "entra",
        "oid",
        "roles",
        "scp",
        "azp",
        ("RS256",),
        issuer=ENTRA_ISSUER,
        unconfirmed=(
            "subject",
            "roles",
            "scopes",
            "client",
            "name",
            "algorithms",
            "issuer",
            *OUTBOUND_UNCONFIRMED,
        ),
        delegation="on-behalf-of",
        request="scope-default",
        introspection=False,  # Entra ID has no introspection endpoint
        key_header="x5t#S256",
    ),
    "ping": Profile(
        "ping",
        "sub",
        "roles",
        "scope",
        "client_id",
        ("RS256", "ES256"),
        unconfirmed=("subject", "roles", "scopes", "client", "name", "algorithms", *OUTBOUND_UNCONFIRMED),
        delegation="token-exchange",
        request="audience",
        introspection=True,
    ),
    "local-entra": Profile(
        "local-entra",
        "oid",
        "roles",
        "scp",
        "azp",
        ("RS256",),
        local=True,
        delegation="on-behalf-of",
        request="scope-default",
        key_header="x5t#S256",
    ),
    "local-ping": Profile(
        "local-ping",
        "sub",
        "roles",
        "scope",
        "client_id",
        ("RS256",),
        local=True,
        delegation="token-exchange",
        request="audience",
        introspection=True,
    ),
}


class OidcSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="OIDC_", env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    profile: str = ""
    issuer: str = ""
    audience: str = ""
    leeway: int = Field(default=60, ge=0, le=300)  # seconds of clock skew on exp and nbf
    environment: str = Field(default="development", validation_alias="ENVIRONMENT")
    token_mode: Literal["jwt", "introspection"] = Field(default="jwt")
    # The service's one client at the identity provider, authenticated with private_key_jwt
    # (GR-AUTH-008): a private JWK (one line) or PEM, and its key id. There is no client secret.
    client_id: str = ""
    client_key: SecretStr = SecretStr("")
    client_key_id: str = ""


class OidcConfigError(Exception):
    """The OIDC configuration is missing or not allowed; the service must not start."""


class IntrospectionFailed(Exception):
    """The introspection endpoint could not answer (unreachable, an error answer, malformed)."""


class InvalidToken(Exception):  # named after the OAuth 2 error "invalid_token"
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def loopback(host: str) -> bool:
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check(settings: OidcSettings) -> Profile:
    """The profile of `settings`, or OidcConfigError naming what is wrong (GR-AUTH-005)."""
    profile = PROFILES.get(settings.profile)
    if profile is None:
        raise OidcConfigError(f"OIDC_PROFILE must be one of {', '.join(PROFILES)} (got {settings.profile!r})")
    if not settings.issuer or not settings.audience:
        raise OidcConfigError("OIDC_ISSUER and OIDC_AUDIENCE must be set")
    if settings.environment == "production":
        if profile.local:
            raise OidcConfigError(f"GR-AUTH-005: the local profile {profile.id} is refused in production")
        parts = urlsplit(settings.issuer)
        allowed = (
            profile.issuer.fullmatch(settings.issuer) is not None
            if profile.issuer is not None
            else parts.scheme == "https" and bool(parts.hostname) and not loopback(parts.hostname or "")
        )
        if not allowed:
            raise OidcConfigError(
                f"GR-AUTH-005: {settings.issuer} is not an allowed issuer of profile {profile.id}"
            )
    if settings.token_mode == INTROSPECTION:
        if not profile.introspection:
            raise OidcConfigError(
                f"OIDC_TOKEN_MODE=introspection: profile {profile.id} has no introspection endpoint"
            )
        missing = missing_client(settings)
        if missing:
            raise OidcConfigError(f"OIDC_TOKEN_MODE=introspection needs {', '.join(missing)}")
    return profile


def missing_client(settings: OidcSettings) -> list[str]:
    """The unset variables of the service's client identity (GR-AUTH-008)."""
    return [
        name
        for name, value in (
            ("OIDC_CLIENT_ID", settings.client_id),
            ("OIDC_CLIENT_KEY", settings.client_key.get_secret_value()),
            ("OIDC_CLIENT_KEY_ID", settings.client_key_id),
        )
        if not value
    ]


def discovery_url(issuer: str) -> str:
    return f"{issuer.rstrip('/')}/.well-known/openid-configuration"


def metadata(found: httpx2.Response) -> dict[str, Any]:
    """The issuer's metadata from a discovery answer; raises on an error answer or another shape."""
    found.raise_for_status()
    value = found.json()
    if not isinstance(value, dict):
        raise ValueError("discovery is not an object")
    return value


def discover(issuer: str, transport: httpx2.BaseTransport | None = None) -> dict[str, Any]:
    """The issuer's metadata, fetched synchronously (the outbound client of app.core.oidc_client)."""
    with httpx2.Client(transport=transport, timeout=FETCH_TIMEOUT) as client:
        return metadata(client.get(discovery_url(issuer)))


class Discovery:
    """The issuer's metadata (`/.well-known/openid-configuration`), fetched once and kept."""

    def __init__(self, issuer: str, *, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        self.issuer = issuer.rstrip("/")
        self.transport = transport
        self.metadata: dict[str, Any] | None = None
        self.lock = asyncio.Lock()

    async def get(self) -> dict[str, Any]:
        if self.metadata is None:
            async with self.lock:
                if self.metadata is None:
                    async with httpx2.AsyncClient(transport=self.transport, timeout=FETCH_TIMEOUT) as client:
                        self.metadata = metadata(await client.get(discovery_url(self.issuer)))
        return self.metadata


class KeySetCache:
    """The issuer's public keys from discovery; refetched when a token names an unknown key."""

    def __init__(
        self,
        issuer: str,
        *,
        transport: httpx2.AsyncBaseTransport | None = None,
        interval: float = REFETCH_INTERVAL,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.issuer = issuer.rstrip("/")
        self.transport = transport
        self.interval = interval
        self.clock = clock
        self.keys: KeySet | None = None
        self.fetched = -math.inf
        self.lock = asyncio.Lock()

    def has(self, kid: str | None) -> bool:
        return self.keys is not None and (kid is None or any(key.kid == kid for key in self.keys.keys))

    async def get(self, kid: str | None) -> KeySet | None:
        if self.has(kid):
            return self.keys
        async with self.lock:
            if self.has(kid) or self.clock() - self.fetched < self.interval:
                return self.keys
            self.fetched = self.clock()
            try:
                self.keys = await self.fetch()
            except (httpx2.HTTPError, ValueError, KeyError, JoseError) as exc:
                logger.warning("oidc_keys_unavailable: %s", type(exc).__name__)
            return self.keys

    async def fetch(self) -> KeySet:
        async with httpx2.AsyncClient(transport=self.transport, timeout=FETCH_TIMEOUT) as client:
            found = await client.get(metadata(await client.get(discovery_url(self.issuer)))["jwks_uri"])
            found.raise_for_status()
            return KeySet.import_key_set(found.json())


def header(token: str) -> dict[str, Any]:
    try:
        segment = token.split(".", 1)[0]
        value = json.loads(base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4)))
    except (ValueError, UnicodeDecodeError) as exc:
        raise InvalidToken("malformed") from exc
    if not isinstance(value, dict):
        raise InvalidToken("malformed")
    return value


def names(value: object, *, split: bool) -> frozenset[str]:
    """A claim of names: a list of strings, or with `split` a space-separated string."""
    if isinstance(value, list):
        return frozenset(item for item in value if isinstance(item, str) and item)
    if split and isinstance(value, str):
        return frozenset(value.split())
    return frozenset()


class Validator:
    def __init__(
        self, profile: Profile, issuer: str, audience: str, keys: KeySetCache, *, leeway: int = 60
    ) -> None:
        self.profile = profile
        self.issuer = issuer
        self.audience = audience
        self.keys = keys
        self.leeway = leeway
        self.claims = jwt.JWTClaimsRegistry(
            leeway=leeway,
            iss={"essential": True, "value": issuer},
            aud={"essential": True, "value": audience},
            exp={"essential": True},
        )

    async def validate(self, token: str) -> Principal:
        found = header(token)
        if found.get("alg") not in self.profile.algorithms:
            raise InvalidToken("algorithm")
        kid = found.get("kid")
        keys = await self.keys.get(kid if isinstance(kid, str) else None)
        if keys is None:
            raise InvalidToken("keys_unavailable")
        try:
            decoded = jwt.decode(token, keys, algorithms=list(self.profile.algorithms))
            self.claims.validate(decoded.claims)
        except JoseError as exc:
            raise InvalidToken(exc.error) from exc
        except ValueError as exc:
            raise InvalidToken("malformed") from exc
        return self.principal(decoded.claims, token)

    def principal(self, claims: dict[str, Any], token: str | None = None) -> Principal:
        subject = claims.get(self.profile.subject)
        if not isinstance(subject, str) or not subject:
            raise InvalidToken("subject")
        client = claims.get(self.profile.client)
        name = claims.get(self.profile.name)
        return Principal(
            subject=subject,
            roles=names(claims.get(self.profile.roles), split=False),
            scopes=names(claims.get(self.profile.scopes), split=True),
            client=client if isinstance(client, str) else None,
            issuer=self.issuer,
            inbound_token=token,
            name=name if isinstance(name, str) and name else None,
        )


def audiences(value: object) -> set[str]:
    if isinstance(value, str):
        return {value}
    if isinstance(value, list):
        return {item for item in value if isinstance(item, str)}
    return set()


class Introspector(Validator):
    """Validation by introspection (RFC 7662) for reference tokens: the provider says whether a token
    is active; the answer must name this issuer and audience and an expiry still ahead."""

    def __init__(
        self,
        profile: Profile,
        issuer: str,
        audience: str,
        keys: KeySetCache,
        ask: Callable[[str], Awaitable[dict[str, Any]]],
        *,
        leeway: int = 60,
        clock: Callable[[], float] = time.time,
        ttl: float = INTROSPECTION_TTL,
    ) -> None:
        super().__init__(profile, issuer, audience, keys, leeway=leeway)
        self.ask = ask  # async (token) -> the introspection answer; raises IntrospectionFailed
        self.clock = clock
        self.ttl = ttl
        self.cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self.maxsize = 1024

    async def validate(self, token: str) -> Principal:
        key = hashlib.sha256(token.encode()).hexdigest()
        now = self.clock()
        cached = self.cache.get(key)
        if cached is not None and cached[0] > now:
            return self.principal(cached[1], token)
        try:
            answer = await self.ask(token)
        except IntrospectionFailed as exc:  # an unreachable provider refuses the token, never 500
            logger.warning("oidc_introspection_failed", extra={"cause": str(exc)})
            raise InvalidToken("introspection") from exc
        if not isinstance(answer, dict) or answer.get("active") is not True:
            raise InvalidToken("inactive")
        if answer.get("iss") != self.issuer:
            raise InvalidToken("iss")
        if self.audience not in audiences(answer.get("aud")):
            raise InvalidToken("aud")
        expiry = answer.get("exp")
        if not isinstance(expiry, int | float) or isinstance(expiry, bool) or expiry + self.leeway <= now:
            raise InvalidToken("exp")
        principal = self.principal(answer, token)
        if len(self.cache) >= self.maxsize:
            self.cache.pop(next(iter(self.cache)))
        self.cache[key] = (min(now + self.ttl, float(expiry)), answer)
        return principal


def from_settings(settings: OidcSettings, *, transport: httpx2.AsyncBaseTransport | None = None) -> Validator:
    profile = check(settings)
    keys = KeySetCache(settings.issuer, transport=transport)
    if settings.token_mode == INTROSPECTION:
        from app.core import oidc_client  # the client module needs this one; imported only when used

        discovery = Discovery(settings.issuer, transport=transport)
        ask = oidc_client.introspection(oidc_client.identity(settings), profile, discovery, transport)
        return Introspector(profile, settings.issuer, settings.audience, keys, ask, leeway=settings.leeway)
    return Validator(profile, settings.issuer, settings.audience, keys, leeway=settings.leeway)
