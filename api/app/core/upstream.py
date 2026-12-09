"""Upstream client factory (ADR-0049; GR-AUTH-001, GR-AUTH-002, GR-AUTH-007).

Managed by ai-factory-core (stack package `fastapi`, US-27): do not edit; a change comes from core
with product sync. The product's upstreams are its list `contracts/upstreams.yaml`.

Every call to another system goes through `client(<name>)`, built from that list and from
`Settings`:

- `basic` (`httpx2.BasicAuth`) and `api-key` (`ApiKeyAuth`, a header, or a query parameter with
  a reason in the list) only for upstreams with `in-idp: false`;
- `oidc-client-credentials` (no user) and `oidc-delegated` (`client(name, on_behalf_of=principal)`,
  the caller's token exchanged for one issued to the upstream) for upstreams in the identity
  provider, with the entry's `audience` and `scope` (app.core.oidc_client); a received token is
  never sent on (GR-AUTH-007);
- secrets are read by the names the list gives, held as `SecretStr` and never logged;
- a timeout on every call, `traceparent` from the current request, HTTPS outside
  development hosts.

Clients live in `app/integrations/<upstream>/` (`from app.core import upstream`).
"""

from __future__ import annotations

import logging
import secrets
from collections.abc import Generator
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import httpx2
import yaml
from pydantic import SecretStr

from app.core import oidc_client
from app.core.logging import trace_id_var
from app.core.oidc import OidcConfigError, Principal
from app.core.settings import get_settings, upstream_env

logger = logging.getLogger(__name__)
# httpx2 logs every request with its full URL, so a key in a query parameter would reach the
# log (GR-LOG-003); `upstream_called` below logs the path only.
for _name in ("httpx2", "httpcore2"):
    logging.getLogger(_name).setLevel(logging.WARNING)
LIST = Path(__file__).resolve().parents[3] / "contracts" / "upstreams.yaml"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
OIDC_MODES = {"oidc-delegated", "oidc-client-credentials"}
DEFAULT_TIMEOUT = 10.0


class UpstreamError(Exception):
    """The list or the settings of an upstream do not allow a client."""


@dataclass(frozen=True)
class Upstream:
    name: str
    base_url_env: str
    mode: str
    in_idp: bool
    header: str | None = None
    location: str = "header"
    secrets: dict[str, str] = field(default_factory=dict)
    timeout: float = DEFAULT_TIMEOUT
    audience: str | None = None  # OIDC modes: the audience the upstream's tokens are issued to
    scope: str | None = None


def parse(entries: object) -> dict[str, Upstream]:
    """Upstreams of a loaded list; refuses what GR-AUTH-002 forbids even if CI was bypassed."""
    if not isinstance(entries, dict) or not isinstance(entries.get("upstreams"), list):
        raise UpstreamError("contracts/upstreams.yaml: expected `schema: 1` and a list `upstreams`")
    found: dict[str, Upstream] = {}
    for entry in entries["upstreams"]:
        upstream = Upstream(
            name=str(entry["name"]),
            base_url_env=str(entry["base-url-env"]),
            mode=str(entry["mode"]),
            in_idp=bool(entry["in-idp"]),
            header=entry.get("header"),
            location=str(entry.get("in", "header")),
            secrets={str(k): str(v) for k, v in (entry.get("secrets") or {}).items()},
            timeout=float(entry.get("timeout-seconds", DEFAULT_TIMEOUT)),
            audience=str(entry["audience"]) if entry.get("audience") else None,
            scope=str(entry["scope"]) if entry.get("scope") else None,
        )
        if upstream.mode in {"basic", "api-key"} and upstream.in_idp:
            raise UpstreamError(
                f"{upstream.name}: {upstream.mode} is allowed only with in-idp: false; "
                "an upstream in the identity provider uses an OIDC mode (GR-AUTH-002)"
            )
        if upstream.mode in OIDC_MODES and (not upstream.in_idp or not upstream.audience):
            raise UpstreamError(
                f"{upstream.name}: {upstream.mode} needs in-idp: true and its audience (GR-AUTH-007)"
            )
        found[upstream.name] = upstream
    return found


@lru_cache
def upstreams() -> dict[str, Upstream]:
    configured = get_settings().upstreams_file
    path = Path(configured) if configured else LIST
    if not path.is_file():
        return {}
    return parse(yaml.safe_load(path.read_text(encoding="utf-8")))


class ApiKeyAuth(httpx2.Auth):
    """An API key in a header (or, with a reason in the list, a query parameter)."""

    def __init__(self, name: str, key: SecretStr, *, location: str = "header") -> None:
        self.name = name
        self.key = key
        self.location = location

    def auth_flow(self, request: httpx2.Request) -> Generator[httpx2.Request, httpx2.Response]:
        if self.location == "query":
            request.url = request.url.copy_merge_params({self.name: self.key.get_secret_value()})
        else:
            request.headers[self.name] = self.key.get_secret_value()
        yield request


def secret(upstream: Upstream, role: str) -> SecretStr:
    name = upstream.secrets.get(role)
    value = upstream_env(name) if name else None
    if not value:
        raise UpstreamError(
            f"{upstream.name}: the variable for its {role} ({name or 'not named'}) is not set"
        )
    return SecretStr(value)


def auth(upstream: Upstream, on_behalf_of: Principal | None = None) -> httpx2.Auth:
    if on_behalf_of is not None and upstream.mode != "oidc-delegated":
        raise UpstreamError(f"{upstream.name}: on_behalf_of is only for an oidc-delegated upstream")
    if upstream.mode == "basic":
        return httpx2.BasicAuth(
            secret(upstream, "username").get_secret_value(), secret(upstream, "password").get_secret_value()
        )
    if upstream.mode == "api-key":
        if not upstream.header:
            raise UpstreamError(f"{upstream.name}: api-key needs the header (or parameter) name")
        return ApiKeyAuth(upstream.header, secret(upstream, "api-key"), location=upstream.location)
    if upstream.mode in OIDC_MODES:
        return oidc_auth(upstream, on_behalf_of)
    raise UpstreamError(f"{upstream.name}: unknown mode {upstream.mode!r}")


def oidc_auth(upstream: Upstream, on_behalf_of: Principal | None) -> httpx2.Auth:
    """A bearer token issued to the upstream's audience, never the caller's own (GR-AUTH-007)."""
    audience = upstream.audience
    if audience is None:
        raise UpstreamError(f"{upstream.name}: {upstream.mode} needs its audience")
    try:
        source = oidc_client.token_source()
    except OidcConfigError as exc:
        raise UpstreamError(f"{upstream.name}: {exc}") from exc
    if upstream.mode == "oidc-client-credentials":
        return oidc_client.BearerAuth(
            lambda: source.client_credentials(upstream.name, audience, upstream.scope)
        )
    if on_behalf_of is None or not on_behalf_of.inbound_token:
        raise UpstreamError(
            f"{upstream.name}: oidc-delegated needs on_behalf_of=<the caller's principal> (GR-AUTH-007)"
        )
    principal = on_behalf_of
    return oidc_client.BearerAuth(
        lambda: source.delegated(upstream.name, principal, audience, upstream.scope)
    )


def base_url(upstream: Upstream) -> str:
    url = upstream_env(upstream.base_url_env)
    if not url:
        raise UpstreamError(f"{upstream.name}: {upstream.base_url_env} is not set")
    parsed = httpx2.URL(url)
    local = parsed.host in LOCAL_HOSTS or parsed.host.endswith(".localhost")
    if parsed.scheme != "https" and not (local and get_settings().environment != "production"):
        raise UpstreamError(
            f"{upstream.name}: {upstream.base_url_env} must use https outside development hosts"
        )
    return url


def _traceparent(request: httpx2.Request) -> None:
    trace_id = trace_id_var.get() or secrets.token_hex(16)
    request.headers["traceparent"] = f"00-{trace_id}-{secrets.token_hex(8)}-01"


def client(
    name: str,
    *,
    on_behalf_of: Principal | None = None,
    transport: httpx2.BaseTransport | None = None,
) -> httpx2.Client:
    """An httpx2 client for the upstream `name` of `contracts/upstreams.yaml`.

    `on_behalf_of`: the caller's principal, required by (and only for) an `oidc-delegated` upstream.
    """
    try:
        upstream = upstreams()[name]
    except KeyError as exc:
        raise UpstreamError(f"{name}: not in contracts/upstreams.yaml (GR-AUTH-001)") from exc

    def log_response(response: httpx2.Response) -> None:
        logger.info(
            "upstream_called",
            extra={
                "upstream": name,
                "method": response.request.method,
                "path": response.request.url.path,
                "status": response.status_code,
            },
        )

    return httpx2.Client(
        base_url=base_url(upstream),
        auth=auth(upstream, on_behalf_of),
        timeout=httpx2.Timeout(upstream.timeout),
        event_hooks={"request": [_traceparent], "response": [log_response]},
        transport=transport,
    )
