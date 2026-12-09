#!/usr/bin/env python3
"""Convert an e-mail (.eml) to Markdown for content.md (skill af-intake).

  python3 <skill>/scripts/eml_to_md.py <original.eml> > content.md

Keeps the headers that matter as evidence (From, To, Cc, Date, Subject), the plain
text body (or the HTML body reduced to text), and a list of attachments with their
names, types and sizes. The text stays in its original language. Attachments are not
converted: archive each one as its own source when it matters. Standard library only.
"""

from __future__ import annotations

import html
import re
import sys
from email import policy
from email.parser import BytesParser
from pathlib import Path

HEADERS = ("From", "To", "Cc", "Date", "Subject")


def html_to_text(markup: str) -> str:
    markup = re.sub(r"(?is)<(script|style).*?</\1>", "", markup)
    markup = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</tr>", "\n", markup)
    text = html.unescape(re.sub(r"<[^>]+>", "", markup))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def convert(data: bytes) -> str:
    message = BytesParser(policy=policy.default).parsebytes(data)
    lines = [f"# {message.get('Subject', '(no subject)')}", ""]
    for name in HEADERS:
        if message.get(name):
            lines.append(f"- **{name}**: {message.get(name)}")
    body = message.get_body(preferencelist=("plain", "html"))
    text = ""
    if body is not None:
        content = body.get_content()
        text = html_to_text(content) if body.get_content_type() == "text/html" else content.strip()
    lines += ["", "## Body", "", text or "(empty)"]
    attachments = [
        f"- {part.get_filename() or '(unnamed)'} ({part.get_content_type()}, {len(part.get_payload(decode=True) or b'')} bytes)"
        for part in message.iter_attachments()
    ]
    if attachments:
        lines += ["", "## Attachments", "", *attachments]
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 64
    sys.stdout.write(convert(Path(argv[0]).read_bytes()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
