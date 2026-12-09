"""The application with one operation that takes a raw body (`tests/test_serve.py`, core US-26).

Managed by ai-factory-core (stack package `fastapi`): do not edit. The template has no operation
that reads a body, so the serve test adds this one outside the schema: it answers how many bytes
reached the application. The body is a parameter, so FastAPI reads it as for every operation of
the product (a JSON model, a form or bytes).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Body

from app.main import create_app

app = create_app()


@app.post("/_probe", include_in_schema=False)
def probe(body: Annotated[bytes, Body(media_type="application/octet-stream")]) -> dict[str, int]:
    return {"bytes": len(body)}
