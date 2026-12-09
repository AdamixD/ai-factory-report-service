#!/usr/bin/env python3
"""Squash commit body from a pull request description (FR-46, ADR-0030; spec 057 FR-011).

Reads the description on stdin and prints it without complete HTML comments
(`<!-- … -->`, the template's guidance), with runs of blank lines collapsed and
surrounding blank lines removed. Code (fenced blocks and inline code spans) is
kept verbatim, so a literal `<!--` there survives; an unclosed `<!--` is kept.
With `--trailers-from FILE` (the branch commits' messages), every distinct
`Co-Authored-By:` trailer found there is appended after a blank line, so the
attribution that GitHub's default squash message would carry survives (ADR-0018).
The merge train (`scripts/merge-pr.sh`) passes the result to `gh pr merge
--body-file` for squash merges, so the record of a lean change (ADR-0019) reaches
git history.

Usage: gh pr view <pr> --json body --jq .body | python3 scripts/squash_body.py [--trailers-from FILE]
Exit code 0. Standard library only.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# Leftmost wins: a complete HTML comment (removed, code inside it included), a fenced
# code block (``` or ~~~ at line start, up to the matching fence) or an inline code
# span within one paragraph (both kept verbatim, so a `<!--` inside code is not taken
# for a comment).
TOKEN = re.compile(
    r"(?P<comment><!--.*?-->)"
    r"|(?P<fence>^(?P<mark>```|~~~)[^\n]*\n.*?^(?P=mark)[^\n]*$)"
    r"|(?P<span>(?P<ticks>`+)(?!`)(?:(?!\n[ \t]*\n).)+?(?<!`)(?P=ticks)(?!`))",
    re.DOTALL | re.MULTILINE,
)
TRAILER = re.compile(r"^co-authored-by:\s*\S.*$", re.IGNORECASE)
BLANK_RUN = re.compile(r"\n[ \t]*(\n[ \t]*)+\n")


def tidy(text: str) -> str:
    """Strip trailing spaces and collapse runs of blank lines (prose only)."""
    lines = text.split("\n")
    # the last piece continues on the line of the code that follows it: keep its spaces
    text = "\n".join([line.rstrip() for line in lines[:-1]] + lines[-1:])
    return BLANK_RUN.sub("\n\n", text)


def squash_body(text: str) -> str:
    text = text.replace("\r\n", "\n")
    parts: list[str] = []
    prose, last = "", 0
    for match in TOKEN.finditer(text):
        prose += text[last : match.start()]
        last = match.end()
        if not match.group("comment"):
            parts += [tidy(prose), match.group(0)]
            prose = ""
    parts.append(tidy(prose + text[last:]))
    return "".join(parts).strip("\n")


def trailers(messages: str) -> list[str]:
    """Distinct Co-Authored-By lines of the commit messages, in first-seen order."""
    found: list[str] = []
    for line in messages.replace("\r\n", "\n").split("\n"):
        line = line.strip()
        if TRAILER.match(line) and line.lower() not in (f.lower() for f in found):
            found.append(line)
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--trailers-from", type=Path, help="file with the branch commits' messages")
    args = parser.parse_args(argv)
    body = squash_body(sys.stdin.read())
    if args.trailers_from:
        extra = [t for t in trailers(args.trailers_from.read_text(encoding="utf-8")) if t.lower() not in body.lower()]
        if extra:
            body = (body + "\n\n" if body else "") + "\n".join(extra)
    if body:
        print(body)
    return 0


if __name__ == "__main__":
    sys.exit(main())
