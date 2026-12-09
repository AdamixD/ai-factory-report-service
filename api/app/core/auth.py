"""Authentication and roles of the API (ADR-0045; the backend contract's extension point, ADR-0047).

Managed by ai-factory-core (stack package `fastapi`, US-15): do not edit; a change comes from
core with product sync. Per-object rules are the product's, in `app/authz.py`.

- `current_principal` validates the bearer token (app.core.oidc) and gives the caller; a
  missing or invalid token answers 401 with `WWW-Authenticate: Bearer`.
- The schema declares the security scheme `oauth2` (client credentials) and, on each operation,
  the role `require_role` guards it with as its scope: `security: [{oauth2: [Item.Reader]}]`, as
  the canon does (GR-AUTH-004, core T-29), so contract gate 1 checks every operation's role. The
  token URL here is a placeholder; the canon names the identity provider's.
- `require_role("<Object>.<Role>")` guards an operation: deny by default (GR-AUTH-004). A role
  comes only from the token's roles claim, for users and applications alike; scopes never
  grant a role. Role names are nouns: `Report.Reader`, `Report.Writer`, `Item.Author`.
- There is no switch that turns authentication off; tests override `get_validator` with the
  in-process issuer of `tests/oidc_issuer.py`, development uses the local issuer
  (`python -m scripts.dev_token <persona>`). Inbound Basic and API keys are refused (GR-AUTH-003).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Security, params, status
from fastapi.openapi.models import OAuthFlowClientCredentials, OAuthFlows
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.security import OAuth2
from fastapi.security.utils import get_authorization_scheme_param

from app.core import oidc
from app.core.oidc import Principal

__all__ = ["Principal", "configure", "current_principal", "declared_roles", "get_validator", "require_role"]

logger = logging.getLogger(__name__)

ROLE = re.compile(r"[A-Z][A-Za-z0-9]*\.[A-Z][A-Za-z0-9]*")
API_PREFIX = "/v1"

SCHEME = "oauth2"
PROVIDER = "https://identity-provider.invalid"  # a placeholder: gate 1 takes the canon's token URL

# Declares the `oauth2` scheme; `require_role` adds each operation's role as its scope.
oauth2 = OAuth2(
    flows=OAuthFlows(clientCredentials=OAuthFlowClientCredentials(tokenUrl=f"{PROVIDER}/token", scopes={})),
    scheme_name=SCHEME,
    auto_error=False,
)


@lru_cache
def get_validator() -> oidc.Validator:
    """The validator of the configured profile; OidcConfigError when it is not allowed."""
    return oidc.from_settings(oidc.OidcSettings())


def configure(app: FastAPI) -> None:
    """Refuse to start on a missing or forbidden OIDC configuration (GR-AUTH-005)."""
    if get_validator not in app.dependency_overrides:
        get_validator()


def unauthorized(error: str | None = None) -> HTTPException:
    challenge = "Bearer" if error is None else f'Bearer error="{error}"'
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="A valid bearer token is required.",
        headers={"WWW-Authenticate": challenge},
    )


async def current_principal(
    authorization: Annotated[str | None, Depends(oauth2)],
    validator: Annotated[oidc.Validator, Depends(get_validator)],
) -> Principal:
    scheme, token = get_authorization_scheme_param(authorization)
    if scheme.lower() != "bearer" or not token:
        raise unauthorized()
    try:
        return await validator.validate(token)
    except oidc.InvalidToken as exc:
        logger.info("token_refused: %s", exc.reason)  # never the token itself
        raise unauthorized("invalid_token") from exc


@dataclass(frozen=True)
class RequireRole:
    role: str

    def __call__(self, principal: Annotated[Principal, Depends(current_principal)]) -> Principal:
        if self.role not in principal.roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail=f"The role {self.role} is required."
            )
        return principal


def require_role(role: str) -> params.Depends:
    """`dependencies=[require_role("Item.Reader")]`, or `principal: Annotated[Principal, require_role(...)]`.

    The role is also the operation's `oauth2` scope in the schema (GR-AUTH-004)."""
    if not ROLE.fullmatch(role):
        raise ValueError(f"GR-AUTH-004: role {role!r} is not <Object>.<Role> (for example Report.Reader)")
    marker: params.Depends = Security(RequireRole(role), scopes=[role])
    return marker


def required_roles(route: APIRoute) -> set[str]:
    """The roles a route requires through `require_role` (its whole dependency tree)."""
    found: set[str] = set()
    pending = [route.dependant]
    while pending:
        dependant = pending.pop()
        if isinstance(dependant.call, RequireRole):
            found.add(dependant.call.role)
        pending.extend(dependant.dependencies)
    return found


def declared_roles(app: FastAPI) -> dict[str, set[str]]:
    """`"<METHOD> <path>"` -> roles, for every `/v1` operation, also of included routers (GR-AUTH-004)."""
    return {
        f"{','.join(sorted(context.methods or ()))} {context.path}": required_roles(context.route)
        for context in iter_route_contexts(app.routes)
        if isinstance(context.route, APIRoute) and (context.path or "").startswith(API_PREFIX)
    }
