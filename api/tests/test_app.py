from __future__ import annotations

from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient


def test_health_is_up_and_outside_the_schema(client: TestClient, app: FastAPI) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert "/health" not in app.openapi()["paths"]


def test_v1_needs_a_principal_until_oidc_is_configured(client: TestClient, app: FastAPI) -> None:
    from app.core.auth import current_principal

    probe = APIRouter(prefix="/v1", dependencies=[Depends(current_principal)])

    @probe.get("/probe")
    def get_probe() -> dict[str, str]:
        return {"ok": "yes"}

    app.include_router(probe)
    response = client.get("/v1/probe")
    assert response.status_code == 401
    assert response.headers["content-type"] == "application/problem+json"
    assert response.headers["www-authenticate"] == "Bearer"


def test_trace_id_comes_from_traceparent(client: TestClient, app: FastAPI) -> None:
    from app.core.logging import trace_id_var

    seen: list[str | None] = []

    @app.get("/probe-trace")
    def probe_trace() -> dict[str, str]:
        seen.append(trace_id_var.get())
        return {}

    trace = "4bf92f3577b34da6a3ce929d0e0e4736"
    client.get("/probe-trace", headers={"traceparent": f"00-{trace}-00f067aa0ba902b7-01"})
    client.get("/probe-trace", headers={"traceparent": "garbage"})
    assert seen[0] == trace
    assert seen[1] is not None
    assert len(seen[1]) == 32
    assert seen[1] != trace
