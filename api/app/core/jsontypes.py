"""Request field types that accept only the JSON forms the canon allows (core T-29, #326; ADR-0050).

Managed by ai-factory-core (stack package `fastapi`): do not edit; a change comes from core with
product sync.

FastAPI validates a body in Pydantic's Python (lax) mode, which accepts values the canon refuses: a
number for a `date-time` or a `date`, a date-time for a `date`, an unhyphenated UUID, `"1"` or `true`
for an integer, `"true"` or `1` for a boolean. `strict=True` is no way out: in Python mode it also
refuses the ISO strings JSON carries.
These types refuse the lax forms and keep the base type's schema, so gate 1 sees the canon's
`format: date-time`, `format: date`, `format: uuid`, `integer` and `boolean`, and gate 3's negative
data is refused:

    from app.core.jsontypes import JsonBool, JsonDate, JsonInt, Moment, Uuid

    class ReportCreate(BaseModel):
        due_ts: Moment = Field(alias="dueTs")
        valid_from_dt: JsonDate = Field(alias="validFromDt")
        category_id: Uuid = Field(alias="categoryId")
        copies: JsonInt = Field(ge=1, le=10)   # constraints on the field keep minimum/maximum
        urgent: JsonBool

Write a constraint on the field (`x: JsonInt = Field(ge=1)`): `Annotated[JsonInt, Field(ge=1)]`
validates the same but exports `ge` instead of `minimum`, which gate 1 reports. A value the
application builds itself (a `datetime`, a `date`, a `UUID`) is accepted as it is.
"""

from __future__ import annotations

import datetime
import re
import uuid
from typing import Annotated

from pydantic import BeforeValidator
from pydantic_core import PydanticCustomError

# RFC 3339 date-time: a date, a time and an offset (`Z` or ±hh:mm), as JSON Schema's `date-time`.
RFC3339 = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?([Zz]|[+-][0-9]{2}:[0-9]{2})"
)
# RFC 3339 full-date, as JSON Schema's `date`; the date parser then refuses a day that does not exist.
FULL_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
HYPHENATED = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def moment(value: object) -> object:
    if isinstance(value, datetime.datetime) or (isinstance(value, str) and RFC3339.fullmatch(value)):
        return value
    raise PydanticCustomError("datetime_type", "Input should be an RFC 3339 date-time string with an offset")


def json_date(value: object) -> object:
    # A datetime is a date too (a subclass), so it is refused by name, as a number and a date-time string are.
    if (isinstance(value, datetime.date) and not isinstance(value, datetime.datetime)) or (
        isinstance(value, str) and FULL_DATE.fullmatch(value)
    ):
        return value
    raise PydanticCustomError("date_type", "Input should be a date string YYYY-MM-DD")


def hyphenated_uuid(value: object) -> object:
    if isinstance(value, uuid.UUID) or (isinstance(value, str) and HYPHENATED.fullmatch(value)):
        return value
    raise PydanticCustomError("uuid_type", "Input should be a UUID string with hyphens")


def json_int(value: object) -> object:
    # JSON Schema counts 1.0 as an integer; a boolean is not one, nor is a string.
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    raise PydanticCustomError("int_type", "Input should be a valid integer")


def json_bool(value: object) -> object:
    if isinstance(value, bool):
        return value
    raise PydanticCustomError("bool_type", "Input should be a valid boolean")


Moment = Annotated[datetime.datetime, BeforeValidator(moment)]
"""A date-time from an RFC 3339 string with an offset; never a number (Unix time) or a naive time."""

JsonDate = Annotated[datetime.date, BeforeValidator(json_date)]
"""A date from its `YYYY-MM-DD` string; never a number, a date-time or a `datetime` (core T-56, #439)."""

Uuid = Annotated[uuid.UUID, BeforeValidator(hyphenated_uuid)]
"""A UUID from its hyphenated string (any case); never 32 bare hex digits or a number."""

JsonInt = Annotated[int, BeforeValidator(json_int)]
"""An integer from a JSON number (1 or 1.0); never a string or a boolean."""

JsonBool = Annotated[bool, BeforeValidator(json_bool)]
"""A boolean from `true` or `false`; never a string or a number."""
