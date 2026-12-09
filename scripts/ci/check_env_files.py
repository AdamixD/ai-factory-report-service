#!/usr/bin/env python3
"""Only .env.example is committed (CI `Secrets`, GR-SEC-002, ADR-0057).

Errors:
1. a tracked file is named `.env` or `.env.<anything>` other than `.env.example`, in any
   directory;
2. `.env` in the repository root is not ignored by git;
3. a tracked `.env.example` gives a non-empty value that is not a `<placeholder>` to a
   variable whose name looks like a secret: it contains `password`, `passwd`, `secret`,
   `token`, `api_key`, `apikey`, `authorization`, `cookie`, `credential` or `dsn`
   (case-insensitive), or has `key` as a part between `_`, `-` or `.`.

Messages name the file, the line and the variable, never the value.
Exit code 0 = ok, 1 = errors. Standard library only; products run it with plain python3.
Usage: python3 scripts/ci/check_env_files.py [root]
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

RULE = "GR-SEC-002"
EXAMPLE = ".env.example"
SECRET_WORDS = ("password", "passwd", "secret", "token", "api_key", "apikey", "authorization", "cookie", "credential", "dsn")
PARTS = re.compile(r"[_.\-]")
PLACEHOLDER = re.compile(r"<[^<>]+>")


def git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)


def is_env_file(name: str) -> bool:
    return name == ".env" or name.startswith(".env.")


def looks_secret(name: str) -> bool:
    lower = name.lower()
    return any(word in lower for word in SECRET_WORDS) or "key" in PARTS.split(lower)


def value_of(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith("#"):
        return ""  # `NAME=   # comment` has no value
    if raw[:1] in ("'", '"'):
        end = raw.find(raw[0], 1)
        return raw[1:end] if end > 0 else raw[1:]
    return re.split(r"\s#", raw, maxsplit=1)[0].strip()


def example_errors(path: str, text: str) -> list[str]:
    errors: list[str] = []
    for number, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        name, raw = line.split("=", 1)
        name = name.strip()
        value = value_of(raw)
        if looks_secret(name) and value and not PLACEHOLDER.fullmatch(value):
            errors.append(f"{path}:{number}: {RULE} – {name} needs an empty value or a <placeholder> in {EXAMPLE}")
    return errors


def check(root: Path) -> list[str]:
    listed = git(root, "ls-files", "-z")
    if listed.returncode != 0:
        return [f"{root}: not a git work tree ({listed.stderr.strip()})"]
    errors: list[str] = []
    for path in sorted(p for p in listed.stdout.split("\0") if p):
        name = PurePosixPath(path).name
        if not is_env_file(name):
            continue
        if name != EXAMPLE:
            errors.append(f"{path}: {RULE} – only {EXAMPLE} may be committed; untrack it (git rm --cached) and keep it ignored")
            continue
        file = root / path
        if file.is_file():
            errors += example_errors(path, file.read_text(encoding="utf-8", errors="replace"))
    if git(root, "check-ignore", "-q", "--no-index", ".env").returncode != 0:
        errors.append(f'.gitignore: {RULE} – .env is not ignored; add ".env", ".env.*" and "!{EXAMPLE}"')
    return errors


def main(argv: list[str]) -> int:
    root = Path(argv[1]) if len(argv) > 1 else Path(".")
    errors = check(root)
    print(f"[{'FAIL' if errors else 'ok'}] Env files")
    for error in errors:
        print(f"  - {error}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
