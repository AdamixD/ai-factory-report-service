"""The production server never refuses a body the application accepts (core US-26, T-30).

Managed by ai-factory-core (stack package `fastapi`): do not edit. It starts the image's command,
`python -m scripts.serve`, with `tests.serve_probe:app` in a subprocess and sends raw requests
(`scripts.http_probe`): a body over the application's limit (`MAX_BODY_SIZE`, 10 MiB by default),
declared or chunked, is the application's 413 problem; a body of exactly the limit reaches the
application; every log line of the server is a JSON entry of the log schema (GR-LOG-001).
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import jsonschema
import pytest

from app.core.problems import MEDIA_TYPE
from app.core.settings import get_settings
from scripts.http_probe import Response, free_port, request

API = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((API / "tests" / "rules" / "log-entry.schema.json").read_text(encoding="utf-8"))
HOST = "127.0.0.1"
LIMIT = get_settings().max_body_size
START_TIMEOUT = 30.0


@dataclass(frozen=True)
class Server:
    port: int
    log: Path


def wait_until_healthy(process: subprocess.Popen[bytes], port: int, log: Path) -> None:
    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline:
        if process.poll() is not None:
            pytest.fail(f"the server exited with {process.returncode}:\n{log.read_text(encoding='utf-8')}")
        try:
            if request(HOST, port, "GET", "/health", timeout=2.0).status == 200:
                return
        except OSError:
            pass
        time.sleep(0.2)
    pytest.fail(f"the server did not answer /health in {START_TIMEOUT} s:\n{log.read_text(encoding='utf-8')}")


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Server]:
    port = free_port()
    log = tmp_path_factory.mktemp("serve") / "server.log"
    command = [sys.executable, "-m", "scripts.serve", "--app", "tests.serve_probe:app", "--port", str(port)]
    with log.open("wb") as stderr:
        process = subprocess.Popen(command, cwd=API, stdout=subprocess.DEVNULL, stderr=stderr)
    try:
        wait_until_healthy(process, port, log)
        yield Server(port, log)
    finally:
        process.terminate()
        try:
            process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def assert_413_problem(response: Response) -> None:
    assert response.status == 413, response
    assert response.media_type == MEDIA_TYPE
    body = response.json()
    assert isinstance(body, dict)
    assert {key: body.get(key) for key in ("type", "title", "status")} == {
        "type": "about:blank",
        "title": "Content Too Large",
        "status": 413,
    }


def test_a_declared_body_over_the_limit_is_the_applications_413_problem(server: Server) -> None:
    assert_413_problem(request(HOST, server.port, "POST", "/_probe", size=LIMIT + 1))


def test_a_chunked_body_over_the_limit_is_the_applications_413_problem(server: Server) -> None:
    assert_413_problem(request(HOST, server.port, "POST", "/_probe", size=LIMIT + 1, chunked=True))


def test_a_body_of_exactly_the_limit_reaches_the_application(server: Server) -> None:
    response = request(HOST, server.port, "POST", "/_probe", size=LIMIT)
    assert response.status == 200, response
    assert response.json() == {"bytes": LIMIT}
    chunked = request(HOST, server.port, "POST", "/_probe", size=LIMIT, chunked=True)
    assert chunked.json() == {"bytes": LIMIT}


def test_the_server_sends_no_server_header(server: Server) -> None:
    assert "server" not in request(HOST, server.port, "GET", "/health").headers


def test_every_log_line_of_the_server_is_a_json_entry(server: Server) -> None:
    request(HOST, server.port, "GET", "/health")
    lines = server.log.read_text(encoding="utf-8").splitlines()
    assert lines, "the server logged nothing"
    for line in lines:
        entry = json.loads(line)
        jsonschema.validate(entry, SCHEMA, format_checker=jsonschema.FormatChecker())
    events = {json.loads(line)["event"] for line in lines}
    assert "server_starting" in events


def test_a_refused_configuration_fails_the_start_with_a_json_entry() -> None:
    """The variable beats `.env`; the rest of the environment is not needed to fail."""
    result = subprocess.run(
        [sys.executable, "-m", "scripts.serve", "--port", str(free_port())],
        cwd=API,
        env={"OIDC_PROFILE": "no-such-profile"},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 1, result.stderr
    entries = [json.loads(line) for line in result.stderr.splitlines()]
    for entry in entries:
        jsonschema.validate(entry, SCHEMA, format_checker=jsonschema.FormatChecker())
    assert entries[-1]["event"] == "server_failed"
    assert "OIDC_PROFILE" in entries[-1]["error"]


def test_the_server_settings_reach_uvicorn(monkeypatch: pytest.MonkeyPatch) -> None:
    """`PORT`, `WEB_CONCURRENCY`, `FORWARDED_ALLOW_IPS` and `GRACEFUL_SHUTDOWN_TIMEOUT` (FR-005)."""
    from scripts import serve

    calls: list[tuple[str, dict[str, object]]] = []
    monkeypatch.setattr(serve, "configure_logging", lambda *_args: None)  # keep pytest's log handlers
    monkeypatch.setattr("uvicorn.run", lambda app, **options: calls.append((app, options)))
    for name, value in {
        "PORT": "8123",
        "WEB_CONCURRENCY": "3",
        "FORWARDED_ALLOW_IPS": "10.0.0.0/8",
        "GRACEFUL_SHUTDOWN_TIMEOUT": "7",
    }.items():
        monkeypatch.setenv(name, value)
    serve.main(["--host", "192.0.2.1"])  # a documentation address; nothing binds it
    assert calls == [
        (
            "app.main:app",
            {
                "host": "192.0.2.1",
                "port": 8123,
                "workers": 3,
                "proxy_headers": True,
                "forwarded_allow_ips": "10.0.0.0/8",
                "timeout_graceful_shutdown": 7,
                "log_config": None,
                "server_header": False,
            },
        )
    ]


def test_every_worker_logs_json(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """`WEB_CONCURRENCY` above 1: each worker process configures the JSON logs."""
    monkeypatch.setenv("WEB_CONCURRENCY", "2")  # the subprocess inherits the environment
    port = free_port()
    log = tmp_path / "server.log"
    command = [sys.executable, "-m", "scripts.serve", "--app", "tests.serve_probe:app", "--port", str(port)]
    with log.open("wb") as stderr:
        process = subprocess.Popen(command, cwd=API, stdout=subprocess.DEVNULL, stderr=stderr)
    try:
        wait_until_healthy(process, port, log)
    finally:
        process.terminate()
        try:
            process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
    entries = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    for entry in entries:
        jsonschema.validate(entry, SCHEMA, format_checker=jsonschema.FormatChecker())
    messages = [str(entry.get("message", "")) for entry in entries]
    assert any(message.startswith("Started parent process") for message in messages), messages
    assert sum(message.startswith("Started server process") for message in messages) == 2, messages
