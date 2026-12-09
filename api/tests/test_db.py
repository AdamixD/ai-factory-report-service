from __future__ import annotations

import pytest
from sqlalchemy import Engine, text

from app.core.migrations import NarrowingBlocked, require_fits


@pytest.mark.db
def test_the_database_is_postgresql_16(db_engine: Engine) -> None:
    with db_engine.connect() as connection:
        version = connection.execute(text("SHOW server_version_num")).scalar_one()
    assert str(version).startswith("16"), version


@pytest.mark.db
def test_require_fits_stops_a_narrowing_change_with_rows_that_do_not_fit(db_engine: Engine) -> None:
    with db_engine.begin() as connection:
        connection.execute(text("CREATE TEMP TABLE names (name text)"))
        connection.execute(text("INSERT INTO names VALUES ('short'), ('far too long for ten')"))
        count = "SELECT count(*) FROM names WHERE length(name) > 10"
        with pytest.raises(NarrowingBlocked, match="1 row"):
            require_fits(connection, count)
        assert require_fits(connection, count, conversion="truncate to 10 characters") == 1


@pytest.mark.db
def test_a_nul_character_in_text_is_a_422_problem(db_engine: Engine) -> None:
    """PostgreSQL refuses NUL in text; the request is invalid, not a server error (GR-ERR-003)."""
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import Session

    from app.main import create_app

    app = create_app()

    @app.post("/probe-text")
    def probe_text(body: dict[str, str]) -> dict[str, str]:
        with Session(db_engine) as session:
            session.execute(text("SELECT CAST(:value AS text)"), {"value": body["name"]})
        return body

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post("/probe-text", json={"name": "a\u0000b"})
    assert response.status_code == 422, response.text
    assert response.json()["errors"][0]["code"] == "text_invalid"
