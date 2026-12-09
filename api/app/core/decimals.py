"""Fixed-precision decimals as strings with a pattern (GR-API-001, ADR-0051).

The canon declares such a value as `type: string` with a `pattern`; the backend uses a named
type per kind of value, which accepts only strings, holds a `Decimal`, serialises back to a
string and forces its JSON Schema to the canon's (ADR-0050). Input from JSON must be a string;
a `Decimal` from the application's own models is accepted. `Percent3` is the named type of a
percent from 0 to 100 with at most three decimals; another precision declares its own type the
same way:

    from app.core.decimals import Percent3

    class Item(BaseModel):
        share: Percent3

    Amount = Annotated[Decimal, DecimalString(r"^[0-9]{1,10}(\\.[0-9]{1,2})?$")]
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any

from pydantic import GetCoreSchemaHandler, GetJsonSchemaHandler
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import CoreSchema, PydanticCustomError, core_schema


@dataclass(frozen=True)
class DecimalString:
    """Pydantic metadata for `Annotated[Decimal, DecimalString(pattern)]`."""

    pattern: str
    compiled: re.Pattern[str] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "compiled", re.compile(self.pattern))

    def parse(self, value: object) -> Decimal:
        # A Decimal comes only from our own code (a model read from the database); a JSON number
        # arrives as int or float and is refused. The database keeps the scale of its column
        # (numeric(38,18) for every decimal domain, core ADR-0068), so trailing zeros are dropped
        # before the pattern: 12.345000000000000000 is 12.345.
        if isinstance(value, Decimal):
            value = format(value.normalize() if value.is_finite() else value, "f")
        if not isinstance(value, str):
            raise PydanticCustomError(
                "decimal_string_type", "must be a string matching {pattern}", {"pattern": self.pattern}
            )
        if not self.compiled.fullmatch(value):
            raise PydanticCustomError(
                "decimal_string_pattern", "must match {pattern}", {"pattern": self.pattern}
            )
        try:
            return Decimal(value)
        except InvalidOperation as exc:
            raise PydanticCustomError("decimal_string_pattern", "is not a decimal") from exc

    def __get_pydantic_core_schema__(self, source: type[Any], handler: GetCoreSchemaHandler) -> CoreSchema:
        return core_schema.no_info_plain_validator_function(
            self.parse,
            serialization=core_schema.plain_serializer_function_ser_schema(
                lambda value: format(value, "f"), return_schema=core_schema.str_schema()
            ),
        )

    def __get_pydantic_json_schema__(
        self, schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        return {"type": "string", "pattern": self.pattern, "format": "decimal"}


PERCENT3_PATTERN = r"^(100(\.0{1,3})?|[0-9]{1,2}(\.[0-9]{1,3})?)$"
"""A percent from 0 to 100 with at most three decimals, as a string ("12.345", "100")."""

Percent3 = Annotated[Decimal, DecimalString(PERCENT3_PATTERN)]
"""`Percent3` in a schema; its canon is `type: string` with `PERCENT3_PATTERN` (ADR-0051)."""
