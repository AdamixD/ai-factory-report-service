"""Gate 3 (ADR-0050): Schemathesis loads the canon file and calls the application in process.

Managed by ai-factory-core (stack package `fastapi`, T-29): do not edit. The product's own
overrides for gate 3 (a fake of each upstream, never a real URL or secret) live in
`tests/contract/overrides.py`, a function `apply(app: FastAPI) -> None` this fixture calls when the
module exists.

A request limit of the product's own (core T-56): gate 3 sends every case with one token, so the
product raises its limit in `overrides.py`. That lifts it only for gate 3's client, the application
this fixture builds; a test of the product's own must still prove the limit and its 429, or the
limit has no test at all.

An invariant refusal (core #403): a cross-field business rule (`x-invariants` of the canon, FR-29)
is not in the request's JSON Schema, so Schemathesis sends schema-valid bodies that break it, and
the application refuses them with 422 as the canon says. `invariant_refusal` tells that 422 apart
from any other: the operation's request body declares `x-invariants` (also through a `$ref`), and
every `errors[].code` of the problem is an `errorCode` of those invariants' vector files
(`tests/vectors/<invariant>.json`). Only then does `test_canon.py` leave out the positive data
check (ST202) for that response; every other check still runs.

A state rule's conflict (core #447): a rule over stored state is named in `x-invariants` on the
operation itself and refused with 409, the vector's `errorCode` being the problem's `code`.
`conflict_failure` binds that 409 to the vectors: on such an operation, a 409 with any other
code fails gate 3. A state precondition that no vector can express (the version is not a draft,
a referenced row is unknown or inactive) is listed by its code in `x-preconditions` on the
operation itself (core #486); gate 3 accepts those codes too, and an operation that declares only
`x-preconditions` is bound the same way. A 409 on an operation that declares neither is a conflict
with stored state the canon does not name, and Schemathesis accepts it as before.

No NUL in generated text (core #447): PostgreSQL refuses `\\x00` in text and `app/core/problems.py`
answers it with 422 `text_invalid`, which no canon can declare for every string; so
`contract_schema` turns that character off in Schemathesis's generation.
"""

from __future__ import annotations

import importlib
import json
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Annotated, Any

import pytest
import schemathesis
from fastapi import FastAPI, Header, HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.auth import Principal, current_principal, declared_roles
from app.core.db import database_url, get_session
from app.core.settings import get_settings

TOKEN = "contract-test"
OVERRIDES = "tests.contract.overrides"  # the product's, optional
VECTORS = Path(__file__).resolve().parents[3] / "tests" / "vectors"
INVARIANTS = "x-invariants"
PRECONDITIONS = "x-preconditions"
UNPROCESSABLE = 422
CONFLICT = 409


def bearer_principal(roles: frozenset[str]) -> Callable[..., Principal]:
    """Stands in for token validation (tested in tests/test_oidc.py): only the test token is a
    principal, holding every role the API declares, so gate 3 reaches each operation; anything
    else is a 401."""

    def principal(authorization: Annotated[str | None, Header()] = None) -> Principal:
        if authorization != f"Bearer {TOKEN}":
            raise HTTPException(
                status_code=401, detail="A bearer token is required.", headers={"WWW-Authenticate": "Bearer"}
            )
        return Principal(subject="contract-test", roles=roles)

    return principal


def apply_overrides(application: FastAPI) -> None:
    """Call the product's `tests/contract/overrides.py` `apply(app)` when the module exists."""
    try:
        overrides = importlib.import_module(OVERRIDES)
    except ModuleNotFoundError as exc:
        if exc.name != OVERRIDES:
            raise
        return
    overrides.apply(application)


def resolve(document: Mapping[str, Any], ref: str) -> object:
    """The node a local `$ref` (`#/components/...`) names; None for any other reference."""
    if not ref.startswith("#/"):
        return None
    node: object = document
    for part in ref[2:].split("/"):
        key = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(node, Mapping) or key not in node:
            return None
        node = node[key]
    return node


def declared_invariants(
    node: object, document: Mapping[str, Any], seen: frozenset[str] = frozenset()
) -> set[str]:
    """Every `x-invariants` name under `node`, following local `$ref`s once each."""
    found: set[str] = set()
    if isinstance(node, Mapping):
        ref = node.get("$ref")
        if isinstance(ref, str) and ref not in seen:
            found |= declared_invariants(resolve(document, ref), document, seen | {ref})
        names = node.get(INVARIANTS)
        if isinstance(names, list):
            found |= {name for name in names if isinstance(name, str)}
        for key, value in node.items():
            if key not in ("$ref", INVARIANTS):
                found |= declared_invariants(value, document, seen)
    elif isinstance(node, list):
        for value in node:
            found |= declared_invariants(value, document, seen)
    return found


def invariant_codes(names: set[str], vectors: Path = VECTORS) -> set[str]:
    """The `errorCode`s of the invalid cases of each invariant's vector file; a missing or broken
    file gives none (`scripts/ci/check_vectors.py` and the vector runner report it)."""
    codes: set[str] = set()
    for name in names:
        try:
            data = json.loads((vectors / f"{name}.json").read_text(encoding="utf-8"))
        except OSError, ValueError:
            continue
        cases = data.get("cases") if isinstance(data, dict) else None
        for case in cases if isinstance(cases, list) else []:
            if (
                isinstance(case, dict)
                and case.get("valid") is False
                and isinstance(case.get("errorCode"), str)
            ):
                codes.add(case["errorCode"])
    return codes


def invariant_refusal(
    operation: Mapping[str, Any],
    document: Mapping[str, Any],
    status: int,
    body: object,
    vectors: Path = VECTORS,
) -> bool:
    """Whether a response is the canon's refusal of a body that breaks one of the operation's
    invariants: a 422 problem whose `errors[]` is not empty and whose every `code` is an
    `errorCode` of an invariant the request body declares (core #403)."""
    if status != UNPROCESSABLE or not isinstance(body, Mapping):
        return False
    errors = body.get("errors")
    if not isinstance(errors, list) or not errors:
        return False
    codes = invariant_codes(declared_invariants(operation.get("requestBody"), document), vectors)
    return all(isinstance(error, Mapping) and error.get("code") in codes for error in errors)


def operation_strings(operation: Mapping[str, Any], key: str) -> set[str]:
    """The strings of the list the operation object itself holds under `key`; anything that is not
    a list gives none."""
    values = operation.get(key)
    return {value for value in values if isinstance(value, str)} if isinstance(values, list) else set()


def operation_invariants(operation: Mapping[str, Any]) -> set[str]:
    """The names the operation object itself declares in `x-invariants` (rules over stored
    state); its request body's names are the 422 path's (`declared_invariants`)."""
    return operation_strings(operation, INVARIANTS)


def operation_preconditions(operation: Mapping[str, Any]) -> set[str]:
    """The codes the operation object itself lists in `x-preconditions`: its refusals over stored
    state that no vector describes (core #486)."""
    return operation_strings(operation, PRECONDITIONS)


def conflict_failure(
    operation: Mapping[str, Any], status: int, body: object, vectors: Path = VECTORS
) -> str | None:
    """Why a 409 breaks the canon, or None: on an operation that declares `x-invariants` or
    `x-preconditions` itself, the problem's `code` must be an `errorCode` of those invariants'
    vector files (core #447) or one of the listed preconditions (core #486). Any other status, and
    a 409 of an operation that declares neither, gives None."""
    names = operation_invariants(operation)
    preconditions = operation_preconditions(operation)
    if status != CONFLICT or not (names or preconditions):
        return None
    codes = invariant_codes(names, vectors) | preconditions
    code = body.get("code") if isinstance(body, Mapping) else None
    if isinstance(code, str) and code in codes:
        return None
    declarations = ((INVARIANTS, names), (PRECONDITIONS, preconditions))
    declared = " and ".join(f"{key} {sorted(found)}" for key, found in declarations if found)
    if not preconditions:
        allowed = "one of their vectors' errorCodes"
    elif not names:
        allowed = "one of the listed preconditions"
    else:
        allowed = "one of the invariants' vector errorCodes or a listed precondition"
    unbacked = sorted(name for name in names if not invariant_codes({name}, vectors))
    expected = ", ".join(sorted(codes)) or "none"
    if unbacked:
        expected += f"; no vector file of {', '.join(unbacked)} names one"
    received = f'code "{code}"' if isinstance(code, str) else "no code"
    return (
        f"409 with {received}; the operation declares {declared}, so a 409 must carry {allowed} "
        f"as the problem's code (expected: {expected})"
    )


def body_of(response: Any) -> object:
    """The response's JSON body, or None when it has none."""
    try:
        return response.json()
    except ValueError:
        return None


def unbound_conflict(case: Any, response: Any, vectors: Path = VECTORS) -> str | None:
    """`conflict_failure` for a Schemathesis case and its response: only a positive case is
    bound (negative data may meet any conflict), and the body is read only for a 409."""
    positive = case.meta is not None and case.meta.generation.mode.is_positive
    if not positive or response.status_code != CONFLICT:
        return None
    return conflict_failure(case.operation.definition.raw, response.status_code, body_of(response), vectors)


def contract_schema(path: Path, application: FastAPI) -> schemathesis.BaseSchema:
    """The canon file as gate 3 loads it: sent to the application in process, and no `\\x00` in
    generated strings (core's 422 `text_invalid`, core #447)."""
    schema = schemathesis.openapi.from_path(str(path))
    schema.app = application
    schema.config.generation.update(allow_x00=False)
    return schema


@pytest.fixture(scope="session")
def contract_app(database: str) -> Iterator[FastAPI]:
    from app.main import create_app

    engine = create_engine(database_url(get_settings(), database))
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    def session() -> Iterator[Session]:
        with factory() as value:
            yield value

    application = create_app()
    application.dependency_overrides[get_session] = session
    roles = frozenset(role for found in declared_roles(application).values() for role in found)
    application.dependency_overrides[current_principal] = bearer_principal(roles)
    apply_overrides(application)
    yield application
    engine.dispose()
