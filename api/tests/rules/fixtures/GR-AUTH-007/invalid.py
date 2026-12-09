from typing import Annotated

from fastapi import Header, Request

from app.core.auth import Principal


def forward(principal: Principal) -> dict[str, str]:
    return {"Authorization": f"Bearer {principal.inbound_token}"}


def relay(request: Request) -> str | None:
    return request.headers.get("Authorization")


def raw(authorization: Annotated[str, Header()]) -> str:
    return authorization


__all__ = ["forward", "raw", "relay"]
