"""In-process OIDC issuer for tests: keys, discovery, JWKS, tokens and introspection without a network.

Managed by ai-factory-core (stack package `fastapi`, US-15, US-27): do not edit.

    issuer = Issuer()
    app.dependency_overrides[get_validator] = issuer.validator
    client.get("/v1/items", headers=issuer.bearer(roles=["Item.Reader"]))

Outbound (US-27): `issuer.client("service")` registers a client with a fresh key and gives its
identity; `issuer.token_source(identity)` obtains tokens from this issuer's token endpoint, which
verifies the client assertion (`private_key_jwt`: signature, `iss`/`sub`, `aud`, `exp`, `jti` not
replayed) and serves client credentials, on-behalf-of and token exchange (RFC 8693).
`issuer.reference(**claims)` issues an opaque reference token that `/introspect` answers (RFC 7662).
"""

from __future__ import annotations

import base64
import json
import secrets
import time
from typing import Any
from urllib.parse import parse_qsl

import httpx2
from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import Key, KeySet, RSAKey

from app.core.oidc import PROFILES, Discovery, Introspector, KeySetCache, Validator
from app.core.oidc_client import ClientIdentity, TokenCache, TokenSource, introspection

ISSUER = "https://issuer.test/local-entra"
AUDIENCE = "api://test-api"
ASSERTION_TYPE = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"
TOKEN_EXCHANGE = "urn:ietf:params:oauth:grant-type:token-exchange"
JWT_BEARER = "urn:ietf:params:oauth:grant-type:jwt-bearer"
ACCESS_TOKEN_TYPE = "urn:ietf:params:oauth:token-type:access_token"


def segment(value: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()


def unverified(token: str, part: int = 1) -> dict[str, Any]:
    """A segment of a JWT without verifying it: the claims (1) or the header (0)."""
    try:
        segment = token.split(".")[part]
        value = json.loads(base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4)))
    except IndexError, ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def error(status: int, code: str) -> httpx2.Response:
    return httpx2.Response(status, json={"error": code})


class Issuer:
    def __init__(self, issuer: str = ISSUER, audience: str = AUDIENCE, profile: str = "local-entra") -> None:
        self.issuer = issuer
        self.audience = audience
        self.profile = PROFILES[profile]
        self.key = RSAKey.generate_key(2048, parameters={"kid": "key-1"})
        self.published: list[Key] = [self.key]
        self.fetches = 0
        self.online = True
        self.clients: dict[str, Key] = {}  # client id -> public key (private_key_jwt)
        self.client_roles: dict[str, list[str]] = {}
        self.seen: set[str] = set()  # assertion ids already used
        self.references: dict[str, dict[str, Any]] = {}
        self.token_requests = 0
        self.introspections = 0
        self.lifetime = 300
        self.refusals: list[str] = []  # why the token endpoint refused, for assertions in tests
        self.grants: list[str] = []  # the grant types the token endpoint served
        self.assertion_headers: list[dict[str, Any]] = []  # the JOSE headers of the client assertions

    @property
    def token_endpoint(self) -> str:
        return f"{self.issuer}/token"

    def rotate(self) -> None:
        """A new signing key, published next to the old one (as providers do)."""
        self.key = RSAKey.generate_key(2048, parameters={"kid": f"key-{len(self.published) + 1}"})
        self.published.append(self.key)

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        if not self.online:
            return httpx2.Response(503)
        path = request.url.path
        if path.endswith("/.well-known/openid-configuration"):
            return httpx2.Response(
                200,
                json={
                    "issuer": self.issuer,
                    "jwks_uri": f"{self.issuer}/jwks",
                    "token_endpoint": self.token_endpoint,
                    "introspection_endpoint": f"{self.issuer}/introspect",
                },
            )
        if path.endswith("/jwks"):
            self.fetches += 1
            return httpx2.Response(200, json=KeySet(self.published).as_dict(private=False))
        if path.endswith("/token") and request.method == "POST":
            self.token_requests += 1
            return self.token_answer(dict(parse_qsl(request.content.decode())))
        if path.endswith("/introspect") and request.method == "POST":
            self.introspections += 1
            return self.introspect(dict(parse_qsl(request.content.decode())))
        return httpx2.Response(404)

    # --- clients and their assertions (private_key_jwt, RFC 7523)

    def client(self, client_id: str = "service", roles: list[str] | None = None) -> ClientIdentity:
        """Register a client with a fresh key; its identity signs the assertions."""
        key = RSAKey.generate_key(2048, parameters={"kid": f"{client_id}-key"})
        self.clients[client_id] = RSAKey.import_key(key.as_dict(private=False))
        self.client_roles[client_id] = roles or []
        return ClientIdentity(client_id, key, f"{client_id}-key")

    def authenticate(self, form: dict[str, str]) -> str | None:
        """The client of a valid assertion, or None (the reason is appended to `refusals`)."""
        if form.get("client_assertion_type") != ASSERTION_TYPE or "client_assertion" not in form:
            self.refusals.append("no assertion")
            return None
        assertion = form["client_assertion"]
        self.assertion_headers.append(unverified(assertion, part=0))
        client = unverified(assertion).get("iss")
        key = self.clients.get(client) if isinstance(client, str) else None
        if key is None:
            self.refusals.append("unknown client")
            return None
        try:
            claims = jwt.decode(assertion, key, algorithms=["RS256", "ES256"]).claims
        except JoseError, ValueError:
            self.refusals.append("signature")
            return None
        now = time.time()
        audience = claims.get("aud")
        if claims.get("sub") != client:
            self.refusals.append("sub")
        elif audience != self.token_endpoint and not (
            isinstance(audience, list) and self.token_endpoint in audience
        ):
            self.refusals.append("aud")
        elif not isinstance(claims.get("exp"), int) or not now < claims["exp"] <= now + 300:
            self.refusals.append("exp")
        elif not isinstance(claims.get("jti"), str) or claims["jti"] in self.seen:
            self.refusals.append("jti")
        else:
            self.seen.add(claims["jti"])
            return str(client)
        return None

    # --- the token endpoint

    def requested_audience(self, form: dict[str, str]) -> str | None:
        if form.get("audience"):
            return form["audience"]
        for scope in form.get("scope", "").split():  # Entra ID: `<audience>/.default` or `<audience>/<scope>`
            if "/" in scope:
                return scope.rsplit("/", 1)[0]
        return None

    def subject(self, token: str) -> dict[str, Any] | None:
        """The claims of a token this issuer issued to `self.audience`, still valid; else None."""
        try:
            claims = jwt.decode(token, KeySet(self.published), algorithms=["RS256"]).claims
        except JoseError, ValueError:
            return None
        if claims.get("iss") != self.issuer or claims.get("aud") != self.audience:
            return None
        if not isinstance(claims.get("exp"), int) or claims["exp"] <= time.time():
            return None
        return claims

    def token_answer(self, form: dict[str, str]) -> httpx2.Response:
        client = self.authenticate(form)
        if client is None:
            return error(401, "invalid_client")
        audience = self.requested_audience(form)
        if audience is None:
            return error(400, "invalid_scope")
        p = self.profile
        grant = form.get("grant_type")
        if grant == "client_credentials":
            claims = self.claims(
                aud=audience, **{p.subject: client, p.client: client, p.roles: self.client_roles[client]}
            )
        elif grant in {JWT_BEARER, TOKEN_EXCHANGE}:
            if grant == JWT_BEARER:
                inbound = (
                    form.get("assertion", "") if form.get("requested_token_use") == "on_behalf_of" else ""
                )
            else:
                inbound = (
                    form.get("subject_token", "")
                    if form.get("subject_token_type") == ACCESS_TOKEN_TYPE
                    else ""
                )
            subject = self.subject(inbound)
            if subject is None:
                return error(400, "invalid_grant")
            claims = self.claims(
                aud=audience,
                **{
                    p.subject: subject.get(p.subject),
                    p.client: client,
                    p.roles: subject.get(p.roles, []),
                    p.scopes: form.get("scope"),
                },
            )
        else:
            return error(400, "unsupported_grant_type")
        self.grants.append(str(grant))
        token = jwt.encode({"alg": "RS256", "kid": self.key.kid}, claims, self.key)
        answer: dict[str, Any] = {"access_token": token, "token_type": "Bearer", "expires_in": self.lifetime}
        if grant == TOKEN_EXCHANGE:
            answer["issued_token_type"] = ACCESS_TOKEN_TYPE
        return httpx2.Response(200, json=answer)

    # --- reference tokens and introspection (RFC 7662)

    def reference(self, **claims: object) -> str:
        """An opaque token whose claims only `/introspect` reveals."""
        token = secrets.token_urlsafe(32)
        self.references[token] = self.claims(**claims)
        return token

    def revoke(self, token: str) -> None:
        self.references.pop(token, None)

    def introspect(self, form: dict[str, str]) -> httpx2.Response:
        if self.authenticate(form) is None:
            return error(401, "invalid_client")
        claims = self.references.get(form.get("token", ""))
        if claims is None:
            return httpx2.Response(200, json={"active": False})
        return httpx2.Response(200, json={"active": True, **claims})

    # --- helpers for tests

    def transport(self) -> httpx2.MockTransport:
        return httpx2.MockTransport(self.handle)

    def validator(self) -> Validator:  # no parameters: it serves as a FastAPI dependency override
        return self.validator_for(self.audience)

    def validator_for(self, audience: str) -> Validator:
        """A validator of an upstream with `audience` (what a called service runs)."""
        keys = KeySetCache(self.issuer, transport=self.transport(), interval=0.0)
        return Validator(self.profile, self.issuer, audience, keys)

    def token_source(self, client: ClientIdentity, cache: TokenCache | None = None) -> TokenSource:
        return TokenSource(self.profile, self.issuer, client, cache, transport=self.transport())

    def introspector(self, client: ClientIdentity) -> Introspector:
        keys = KeySetCache(self.issuer, transport=self.transport(), interval=0.0)
        ask = introspection(
            client, self.profile, Discovery(self.issuer, transport=self.transport()), self.transport()
        )
        return Introspector(self.profile, self.issuer, self.audience, keys, ask)

    def claims(self, **overrides: object) -> dict[str, Any]:
        """Valid claims of the profile; an override of None removes the claim (roles: `roles=[...]`)."""
        now = int(time.time())
        p = self.profile
        found: dict[str, Any] = {
            "iss": self.issuer,
            "aud": self.audience,
            "iat": now,
            "nbf": now,
            "exp": now + self.lifetime,
            p.subject: "subject-1",
            p.client: "client-1",
            p.roles: [],
        }
        found.update(overrides)
        return {name: value for name, value in found.items() if value is not None}

    def token(self, **claims: object) -> str:
        return jwt.encode({"alg": "RS256", "kid": self.key.kid}, self.claims(**claims), self.key)

    def unsigned(self, **claims: object) -> str:
        return f"{segment({'alg': 'none'})}.{segment(self.claims(**claims))}."

    def bearer(self, **claims: object) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token(**claims)}"}
