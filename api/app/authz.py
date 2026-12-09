"""Per-object authorisation: the product's one `authorize()` (ADR-0045, OWASP API1).

`require_role("<Object>.<Role>")` (app.core.auth) decides per operation; this function decides
per object: ownership, state, four-eyes approval. It refuses by default - add a rule per
action and resource type, each with unit tests in tests/test_authz.py. A service calls it
before it returns or changes an object, and a refusal answers 403 (`Forbidden`) - except where
the refusal must not reveal that the object exists: a report the caller does not own answers 404
like an unknown one (FR-12), so the reports service calls `authorize()` itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from http import HTTPStatus

from app.core.auth import Principal
from app.core.problems import DomainError


class Forbidden(DomainError):
    def __init__(self, action: str) -> None:
        super().__init__(
            "forbidden", f"The action {action} is not allowed on this object.", HTTPStatus.FORBIDDEN
        )


READ_REPORT = "report.read"


@dataclass(frozen=True)
class ReportAccess:
    """What the rules need of a report: the token subject of the consumer that created it."""

    owner_subject: str


def authorize(principal: Principal, action: str, resource: object) -> bool:
    """True when `principal` may do `action` on `resource`; deny by default."""
    if action == READ_REPORT and isinstance(resource, ReportAccess):
        # FR-12: a consumer reads only the reports it created.
        return resource.owner_subject == principal.subject
    return False


def ensure(principal: Principal, action: str, resource: object) -> None:
    if not authorize(principal, action, resource):
        raise Forbidden(action)
