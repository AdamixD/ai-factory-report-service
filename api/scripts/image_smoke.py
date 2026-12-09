"""Image smoke (ai-factory-core US-26, ADR-0075): the built image runs as the platform will run it.

Managed by ai-factory-core (stack package `fastapi`): do not edit; a change comes from core with
product sync.

Runs the image of `--image` through the services `migrate` and `app` of `compose.yaml` (profile
`app`) against a throwaway database on the compose `db`, and checks, in order:

1. every line of `system-packages.txt` names a package, its licence and a reason (#323);
2. the server starts and `/health` answers 200;
3. `/ready` answers 503 as a problem document while migrations are behind (only when the code has a
   migration; without one the connection alone decides);
4. the migration step (`python -m scripts.migrate`) exits 0, and `/ready` then answers 200;
5. a declared body over `MAX_BODY_SIZE` gets the application's 413 problem document through the
   production server, and a declared body of exactly the limit reaches the application (core T-30);
6. the process is not root, and every listed system package is installed;
7. the image holds no `.env` file and reads `contracts/upstreams.yaml` where the code looks for it;
8. every line the container logged is a JSON log entry (GR-LOG-001);
9. `--profile app up app` runs the migration step first and starts the server after it.

The compose `db` is started from the product's own values and never recreated (#382): on a fresh
volume PostgreSQL creates the product's database at initialisation, never the throwaway one, and a
running `db` is used as it is. The container and the throwaway database are removed afterwards,
whatever the result; `db` keeps running.

Usage (in `api/`): uv run python -m scripts.image_smoke --image <tag>
Exit code 0 = every check passed, 1 = a check failed (named, with the container's log).
"""

from __future__ import annotations

import argparse
import json
import secrets
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path

import jsonschema

from app.core.settings import get_settings
from scripts import http_probe

API = Path(__file__).resolve().parents[1]
LOG_SCHEMA = API / "tests" / "rules" / "log-entry.schema.json"
PROBLEM = "application/problem+json"
START_TIMEOUT = 60.0


class SmokeFailed(Exception):
    pass


def compose(env: Sequence[str], *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    """`docker compose` with the profile `app`; `env` are `--env-file` arguments (later ones win)."""
    command = ["docker", "compose", "-f", "compose.yaml", *env, "--profile", "app", *args]
    result = subprocess.run(command, cwd=API, capture_output=True, text=True, check=False)
    if check and result.returncode != 0:
        raise SmokeFailed(f"`{' '.join(command[2:])}` exited {result.returncode}: {result.stderr.strip()}")
    return result


def expect(condition: bool, what: str) -> None:
    if not condition:
        raise SmokeFailed(what)
    print(f"ok: {what}")


def expect_problem(response: http_probe.Response, status: int, what: str) -> None:
    body = response.json() if response.media_type == PROBLEM else None
    expect(
        response.status == status and isinstance(body, dict) and body.get("status") == status,
        f"{what}: {status} {PROBLEM} (got {response.status} {response.media_type or 'no content type'})",
    )


def wait_for_health(port: int) -> None:
    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline:
        try:
            if http_probe.request("127.0.0.1", port, "GET", "/health", timeout=2.0).status == 200:
                print("ok: the server started and /health answers 200")
                return
        except OSError, http_probe.ProbeError:
            pass  # not listening yet, or the port proxy closed the connection while the server starts
        time.sleep(1.0)
    raise SmokeFailed(f"/health did not answer 200 within {START_TIMEOUT:.0f} s")


def system_packages() -> list[str]:
    """The names of `system-packages.txt`; `names` refuses a line without a licence or a reason."""
    command = [sys.executable, "scripts/system_packages.py", "names"]
    names = subprocess.run(command, cwd=API, capture_output=True, text=True, check=False)
    if names.returncode != 0:
        raise SmokeFailed(f"system-packages.txt: {(names.stdout + names.stderr).strip()}")
    print("ok: every line of system-packages.txt names a package, its licence and a reason")
    return names.stdout.split()


def has_migrations() -> bool:
    return any((API / "migrations" / "versions").glob("*.py"))


def check_logs(env: Sequence[str]) -> None:
    schema = json.loads(LOG_SCHEMA.read_text(encoding="utf-8"))
    lines = [
        line for line in compose(env, "logs", "--no-log-prefix", "app").stdout.splitlines() if line.strip()
    ]
    for line in lines:
        try:
            jsonschema.validate(json.loads(line), schema, format_checker=jsonschema.FormatChecker())
        except (ValueError, jsonschema.ValidationError) as exc:
            raise SmokeFailed(
                f"a log line of the container is not a JSON log entry: {line!r} ({exc})"
            ) from exc
    expect(bool(lines), f"the container logged {len(lines)} JSON log entries (GR-LOG-001)")


def run_checks(env: Sequence[str], port: int, limit: int, packages: list[str], image: str) -> None:
    compose(env, "up", "-d", "--no-deps", "--no-build", "--pull", "never", "app")
    wait_for_health(port)
    ready = http_probe.request("127.0.0.1", port, "GET", "/ready", timeout=10.0)
    if has_migrations():
        expect_problem(ready, 503, "/ready before the migration step")
    else:
        expect(
            ready.status == 200,
            f"/ready before the migration step: 200 without a migration (got {ready.status})",
        )
    migrate = compose(env, "run", "--rm", "--no-deps", "--pull", "never", "migrate", check=False)
    failed = f" (got {migrate.returncode}: {migrate.stderr.strip()})" if migrate.returncode else ""
    expect(migrate.returncode == 0, f"the migration step exits 0{failed}")
    ready = http_probe.request("127.0.0.1", port, "GET", "/ready", timeout=10.0)
    expect(ready.status == 200, f"/ready after the migration step: 200 (got {ready.status})")
    oversize = http_probe.request("127.0.0.1", port, "POST", "/health", size=limit + 1)
    expect_problem(oversize, 413, f"a declared body of {limit + 1} bytes through the production server")
    at_limit = http_probe.request("127.0.0.1", port, "POST", "/health", size=limit)
    expect(
        at_limit.status != 413,
        f"a declared body of exactly {limit} bytes reaches the application (got {at_limit.status})",
    )
    uid = compose(env, "exec", "-T", "app", "id", "-u").stdout.strip()
    expect(uid not in {"", "0"}, f"the server runs as a non-root user (uid {uid})")
    if packages:
        installed = compose(env, "exec", "-T", "app", "dpkg-query", "-W", *packages, check=False)
        expect(installed.returncode == 0, f"the system packages are installed: {' '.join(packages)}")
    in_image(env)
    check_logs(env)
    compose_order(env, port, image)


def in_image(env: Sequence[str]) -> None:
    """No `.env` file in the image, and the upstream list where `app/core/upstream.py` reads it."""
    found = compose(env, "exec", "-T", "app", "find", "/srv", "-name", ".env", "-o", "-name", ".env.*")
    expect(not found.stdout.strip(), f"no .env file in the image (found: {found.stdout.split() or 'none'})")
    script = "from app.core.upstream import LIST; print(LIST, LIST.is_file())"
    where = compose(env, "exec", "-T", "app", "python", "-c", script).stdout.split()
    present = (API.parent / "contracts" / "upstreams.yaml").is_file()
    expect(
        where == ["/srv/contracts/upstreams.yaml", str(present)],
        f"the image reads contracts/upstreams.yaml at /srv/contracts/ (present: {present}; got {where})",
    )


def compose_order(env: Sequence[str], port: int, image: str) -> None:
    """`app` waits for `migrate` to complete, and `migrate` for a healthy `db` (FR-010)."""
    config = json.loads(compose(env, "config", "--format", "json").stdout)["services"]
    expect(
        config["app"]["depends_on"]["migrate"]["condition"] == "service_completed_successfully"
        and config["migrate"]["depends_on"]["db"]["condition"] == "service_healthy",
        "compose.yaml: app depends on migrate completing, migrate on a healthy db",
    )
    # `migrate` and `app` are created afresh with the smoke's values, never an earlier run's
    # container; `db`, whose configuration differs only by the smoke's DB_NAME, is not recreated (#382).
    compose(env, "rm", "--stop", "--force", "app", "migrate")
    compose(env, "up", "-d", "--wait", "--no-recreate", "--no-build", "--pull", "never", "app")
    states = [json.loads(line) for line in compose(env, "ps", "-a", "--format", "json").stdout.splitlines()]
    migrate = [state for state in states if state.get("Service") == "migrate"]
    expect(
        bool(migrate)
        and all(state.get("ExitCode") == 0 and state.get("Image") == image for state in migrate),
        f"`--profile app up app` ran the migration step of {image} first, and it exited 0",
    )
    ready = http_probe.request("127.0.0.1", port, "GET", "/ready", timeout=10.0)
    expect(ready.status == 200, f"/ready of the app started by compose: 200 (got {ready.status})")


def env_files(overrides: Path | None = None) -> list[str]:
    """The product's `.env` (when present) and then the smoke's own values, as `--env-file` arguments.

    Compose reads `.env` only when no `--env-file` is given, so it is named first; a variable set
    in the caller's shell still wins over both, as for every compose call. Without `overrides`,
    the product's values alone: the ones its compose `db` is started with.
    """
    files = [API / ".env"] if (API / ".env").is_file() else []
    files += [overrides] if overrides is not None else []
    return [argument for path in files for argument in ("--env-file", str(path))]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--image", required=True, help="the image to check, built from the repository root")
    args = parser.parse_args(argv)
    settings = get_settings()
    database = f"image_smoke_{secrets.token_hex(4)}"
    port = http_probe.free_port()
    psql = [
        "exec",
        "-T",
        "db",
        "psql",
        "-v",
        "ON_ERROR_STOP=1",
        "-U",
        settings.db_user,
        "-d",
        "postgres",
        "-c",
    ]
    with tempfile.TemporaryDirectory() as scratch:
        overrides = Path(scratch) / "image-smoke.env"
        overrides.write_text(
            f"API_IMAGE={args.image}\nAPP_PORT={port}\nDB_NAME={database}\n", encoding="utf-8"
        )
        env = env_files(overrides)
        try:
            packages = system_packages()
            # Not with the smoke's DB_NAME, which `compose.yaml` passes as POSTGRES_DB (#382).
            compose(env_files(), "up", "-d", "--wait", "--no-recreate", "db")
            compose(env, *psql, f'CREATE DATABASE "{database}"')
            run_checks(env, port, settings.max_body_size, packages, args.image)
        except (
            SmokeFailed,
            OSError,
            ValueError,
            KeyError,
            http_probe.ProbeError,
            subprocess.CalledProcessError,
        ) as exc:
            print(f"image smoke failed: {exc}", file=sys.stderr)
            print(compose(env, "logs", "--no-log-prefix", "app", check=False).stdout, file=sys.stderr)
            return 1
        finally:
            compose(env, "rm", "--stop", "--force", "app", "migrate", check=False)
            compose(env, *psql, f'DROP DATABASE IF EXISTS "{database}" WITH (FORCE)', check=False)
    print("image smoke passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
