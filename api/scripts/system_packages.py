"""The product's system packages: `api/system-packages.txt` (core US-26, #323).

Managed by ai-factory-core (stack package `fastapi`): do not edit. One Debian package per line,
with its licence and the reason it is needed: `<package>  # <licence> - <reason>` (an en dash
may stand for the hyphen); blank lines and lines starting with `#` are comments. A missing file
lists nothing.

The image build (`api/Dockerfile`) installs the names it prints, and the CI jobs on the runner
install them through `install`, the one place that runs `apt-get` (core #371 R3-2). It needs the
standard library only and runs on the runner's `python3` (3.12 or later):

  python3 scripts/system_packages.py names [FILE]     # validate, then print one name per line
  python3 scripts/system_packages.py check [FILE]     # validate only
  python3 scripts/system_packages.py install [FILE]   # validate, then `sudo apt-get install` them

A problem prints `<file>:<line>: <what>` and exits 1.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

FILE = "system-packages.txt"
FORMAT = "`<package>  # <licence> \N{EN DASH} <reason>`"
# A Debian package name (Debian policy 5.6.1): lower case, digits, + - . and at least two characters.
NAME = re.compile(r"^[a-z0-9][a-z0-9+.-]+$")
# The licence, then a hyphen or an en dash between spaces, then the reason.
NOTE = re.compile(r"^(?P<licence>\S.*?)\s+[\u2013-]\s+(?P<reason>\S.*)$")


@dataclass(frozen=True)
class Package:
    name: str
    licence: str
    reason: str
    line: int


class SystemPackagesError(Exception):
    """The file has lines that are not packages with a licence and a reason."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


def parse(text: str, source: str = FILE) -> list[Package]:
    """The packages of `text`; raises `SystemPackagesError` naming every bad line."""
    packages: list[Package] = []
    problems: list[str] = []
    seen: dict[str, int] = {}
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        where = f"{source}:{number}"
        name, hash_sign, note = (part.strip() for part in line.partition("#"))
        if not NAME.match(name):
            problems.append(f"{where}: {name!r} is not one Debian package name without a version")
            continue
        if not hash_sign:
            problems.append(f"{where}: {name} has no licence and reason; write {FORMAT}")
            continue
        match = NOTE.match(note)
        if match is None:
            problems.append(f"{where}: {name} needs a licence and a reason; write {FORMAT}")
            continue
        if name in seen:
            problems.append(f"{where}: {name} is listed already on line {seen[name]}")
            continue
        seen[name] = number
        packages.append(Package(name, match.group("licence"), match.group("reason").strip(), number))
    if problems:
        raise SystemPackagesError(problems)
    return packages


def read(path: Path) -> list[Package]:
    """The packages of the file at `path`; a missing file has none."""
    if not path.is_file():
        return []
    return parse(path.read_text(encoding="utf-8"), str(path))


def install(names: Sequence[str], run: Callable[[list[str]], int] | None = None) -> int:
    """Install `names` on the CI runner with `sudo apt-get`; nothing runs for an empty list."""
    if not names:
        return 0
    runner = run or (lambda command: subprocess.run(command, check=False).returncode)
    for command in (
        ["sudo", "apt-get", "update", "-q"],
        ["sudo", "apt-get", "install", "-y", "--no-install-recommends", *names],
    ):
        code = runner(command)
        if code != 0:
            print(f"`{' '.join(command)}` exited {code}", file=sys.stderr)
            return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate and list the system packages of the API image.")
    parser.add_argument("command", choices=["names", "check", "install"])
    parser.add_argument("file", nargs="?", default=FILE, help=f"default: {FILE}")
    args = parser.parse_args(argv)
    try:
        packages = read(Path(args.file))
    except SystemPackagesError as exc:
        for problem in exc.problems:
            print(problem, file=sys.stderr)
        return 1
    if args.command == "names":
        for package in packages:
            print(package.name)
    if args.command == "install":
        return install([package.name for package in packages])
    return 0


if __name__ == "__main__":
    sys.exit(main())
