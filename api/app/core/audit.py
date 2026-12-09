"""Audit columns filled from the authenticated principal (core US-32, ADR-0068; GR-DATA-006).

Managed by ai-factory-core (stack package `fastapi`): do not edit; a change comes from core with
product sync. The audit prefix and the user table are the product's: `AUDIT_PREFIX` and
`USER_TABLE` in `app/core/db.py` (defaults `audit` and `app_user`); tests/test_audit.py fails when
they differ from docs/generated/data-model/model.json.

The data model generates the audit columns of each table kind (`<prefix>_create_ts`,
`<prefix>_create_by_<user>_key`, `<prefix>_update_ts`, `<prefix>_update_by_<user>_key`). The
timestamps default to now() in the database; this module writes the rest:

- A service takes `AuditedSession` instead of a plain session: the request's principal is bound to
  it. A token whose subject is `system` is refused with 403: that subject is the system user's.
- On every flush, a new row with audit columns gets its create and update user; a changed row gets
  its update user and `<prefix>_update_ts = now()`. Rows without audit columns are left alone.
- The user key is resolved once per session: the row of the user table whose `subject_id` is the
  principal's subject, inserted on its first write (created by the system user, which the baseline
  migration seeds as key 1). Every other column of the user table must be nullable or have a default.
- A job binds the system user with `system_session(session)`. An audited flush with neither bound
  fails with `AuditError`: a row is never attributed to nobody, nor to the wrong caller.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, HTTPException, status
from sqlalchemy import String, TableClause, column, event, func, inspect, literal, select, table
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Mapper, Session, UOWTransaction

from app.core import db
from app.core.auth import Principal, current_principal
from app.core.db import get_session

__all__ = [
    "SYSTEM_SUBJECT",
    "AuditError",
    "AuditedSession",
    "audited_session",
    "bind",
    "configuration",
    "system_session",
    "user_key",
]

logger = logging.getLogger(__name__)

SYSTEM_SUBJECT = "system"
SUBJECT_COLUMN = "subject_id"
_BOUND = "ai_factory.audit.bound"
_KEY = "ai_factory.audit.user_key"


class _System:
    """The system user, bound by `system_session` (jobs, data fixes)."""


_SYSTEM = _System()


class AuditError(RuntimeError):
    """A write that cannot be attributed to a user."""


@dataclass(frozen=True)
class Configuration:
    prefix: str
    user_table: str

    @property
    def user_key(self) -> str:
        return f"{self.user_table}_key"

    @property
    def create_by(self) -> str:
        return f"{self.prefix}_create_by_{self.user_key}"

    @property
    def update_by(self) -> str:
        return f"{self.prefix}_update_by_{self.user_key}"

    @property
    def update_ts(self) -> str:
        return f"{self.prefix}_update_ts"


def configuration() -> Configuration:
    """The product's prefix and user table (`app/core/db.py`), or the defaults of core."""
    return Configuration(
        prefix=str(getattr(db, "AUDIT_PREFIX", "audit")),
        user_table=str(getattr(db, "USER_TABLE", "app_user")),
    )


def bind(session: Session, principal: Principal) -> Session:
    """Attribute the session's audited writes to `principal` (outside a request: tests, scripts)."""
    if principal.subject == SYSTEM_SUBJECT:
        raise AuditError(f"the subject {SYSTEM_SUBJECT!r} is reserved for the system user")
    if session.info.get(_BOUND) is not principal:
        session.info[_BOUND] = principal
        session.info.pop(_KEY, None)
    return session


def system_session(session: Session) -> Session:
    """Attribute the session's audited writes to the system user (jobs, data fixes)."""
    if session.info.get(_BOUND) is not _SYSTEM:
        session.info[_BOUND] = _SYSTEM
        session.info.pop(_KEY, None)
    return session


def audited_session(
    session: Annotated[Session, Depends(get_session)],
    principal: Annotated[Principal, Depends(current_principal)],
) -> Session:
    """FastAPI dependency: the request's session, its audited writes attributed to the caller."""
    if principal.subject == SYSTEM_SUBJECT:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"The subject {SYSTEM_SUBJECT} is reserved for the system user.",
        )
    return bind(session, principal)


AuditedSession = Annotated[Session, Depends(audited_session)]
"""A service's session: `def __init__(self, session: AuditedSession) -> None`."""


def user_key(session: Session) -> int:
    """The key of the bound caller's user row; inserted on first sight, cached for the session."""
    cached = session.info.get(_KEY)
    if isinstance(cached, int):
        return cached
    bound = session.info.get(_BOUND)
    if bound is None:
        raise AuditError(
            "an audited write needs a caller: take AuditedSession in the service (a request) "
            "or call system_session(session) (a job)"
        )
    if isinstance(bound, _System):
        key = _find(session, SYSTEM_SUBJECT)
    else:
        assert isinstance(bound, Principal)
        key = _find(session, bound.subject)
        if key is None:
            key = _insert(session, bound.subject)
    if key is None:
        cfg = configuration()
        raise AuditError(
            f"{cfg.user_table} has no system user (subject_id {SYSTEM_SUBJECT!r}); the baseline "
            "migration seeds it (scripts/baseline_migration.py), and a database migrated before "
            "gets it from a later migration that inserts the same row (af-fastapi, Audit columns)"
        )
    session.info[_KEY] = key
    return key


def _users() -> TableClause:
    cfg = configuration()
    return table(
        cfg.user_table,
        column(cfg.user_key),
        column(SUBJECT_COLUMN, String),
        column(cfg.create_by),
        column(cfg.update_by),
    )


def _find(session: Session, subject: str) -> int | None:
    users = _users()
    found = session.connection().execute(
        select(users.c[configuration().user_key]).where(users.c[SUBJECT_COLUMN] == subject)
    )
    value = found.scalar()
    return int(value) if value is not None else None


def _insert(session: Session, subject: str) -> int | None:
    """Insert the caller's user row, created by the system user; a concurrent insert wins quietly."""
    cfg = configuration()
    users = _users()
    system = users.alias("creator")
    source = select(literal(subject, String), system.c[cfg.user_key], system.c[cfg.user_key]).where(
        system.c[SUBJECT_COLUMN] == SYSTEM_SUBJECT
    )
    statement = (
        insert(users)
        .from_select([SUBJECT_COLUMN, cfg.create_by, cfg.update_by], source)
        .on_conflict_do_nothing(index_elements=[SUBJECT_COLUMN])
    )
    try:
        inserted = session.connection().execute(statement).rowcount
    except DBAPIError as exc:  # pg8000 raises a NOT NULL violation as ProgrammingError
        details = exc.orig.args[0] if exc.orig is not None and exc.orig.args else None
        if isinstance(details, dict) and details.get("C") == "23502":
            raise AuditError(
                f"{cfg.user_table}.{details.get('c', '?')} is NOT NULL without a default; the audit "
                f"helper knows only the subject, so every other column of {cfg.user_table} must be "
                "nullable or have a default (core US-32)"
            ) from exc
        raise
    key = _find(session, subject)
    if inserted and key is not None:
        logger.info("audit_user_created", extra={"user_key": key})
    return key


_ATTRIBUTES: dict[tuple[Mapper[Any], str], str | None] = {}


def _attribute(mapper: Mapper[Any], name: str) -> str | None:
    """The mapped attribute of column `name`, or None when the row's tables have no such column."""
    cached = (mapper, name)
    if cached not in _ATTRIBUTES:
        _ATTRIBUTES[cached] = next(
            (prop.key for prop in mapper.column_attrs if any(c.name == name for c in prop.columns)),
            None,
        )
    return _ATTRIBUTES[cached]


@event.listens_for(Session, "before_flush")
def _stamp(session: Session, flush_context: UOWTransaction, instances: Sequence[Any] | None) -> None:
    cfg = configuration()
    created: list[tuple[object, Mapper[Any]]] = []
    changed: list[tuple[object, Mapper[Any]]] = []
    for row in session.new:
        mapper = inspect(row).mapper
        if _attribute(mapper, cfg.create_by) or _attribute(mapper, cfg.update_by):
            created.append((row, mapper))
    for row in session.dirty:
        mapper = inspect(row).mapper
        if _attribute(mapper, cfg.update_by) and session.is_modified(row, include_collections=False):
            changed.append((row, mapper))
    if not created and not changed:
        return
    key = user_key(session)
    for row, mapper in created:
        for name in (cfg.create_by, cfg.update_by):
            if attribute := _attribute(mapper, name):
                setattr(row, attribute, key)
    for row, mapper in changed:
        if attribute := _attribute(mapper, cfg.update_by):
            setattr(row, attribute, key)
        if attribute := _attribute(mapper, cfg.update_ts):
            setattr(row, attribute, func.now())
