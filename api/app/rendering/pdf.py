"""PDF rendering with WeasyPrint from versioned Jinja2 HTML/CSS templates (ADR-0001, proposed).

Templates live in `app/templates/<report type>/v<n>/`: `<document>.html` and `<document>.css`.
The current version of a report type is its highest `v<n>`; a report records the version it was
rendered with (FR-16), so a later version never changes an existing report. Rendering fetches
nothing: every URL in a document is refused, so the input can never make the service call out.
WeasyPrint is imported on the first rendering: it loads Pango and HarfBuzz from the system
(`api/system-packages.txt`), which the application's start and its other tests do not need.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from app.rendering import formats

if TYPE_CHECKING:
    from weasyprint.urls import URLFetcher

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"
VERSION_DIRECTORY = re.compile(r"v([1-9][0-9]*)")

# WeasyPrint's own warnings may quote the document; only errors reach the log (NFR-05).
logging.getLogger("weasyprint").setLevel(logging.ERROR)
logging.getLogger("fontTools").setLevel(logging.ERROR)


class TemplateNotFound(LookupError):
    """A report type without a template version."""


@dataclass(frozen=True)
class RenderedPdf:
    content: bytes
    page_cnt: int
    template_version: int


def current_version(report_type: str) -> int:
    """The highest template version of `report_type` (`app/templates/<report_type>/v<n>/`)."""
    directory = TEMPLATES / report_type
    versions = [
        int(match.group(1))
        for entry in (directory.iterdir() if directory.is_dir() else ())
        if entry.is_dir() and (match := VERSION_DIRECTORY.fullmatch(entry.name))
    ]
    if not versions:
        raise TemplateNotFound(f"no template version of {report_type}")
    return max(versions)


@lru_cache
def environment() -> Environment:
    env = Environment(
        loader=FileSystemLoader(TEMPLATES),
        autoescape=select_autoescape(["html"]),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["decimal_pl"] = formats.decimal_pl
    env.filters["quantity_pl"] = formats.quantity_pl
    env.filters["date_pl"] = formats.date_pl
    env.filters["moment_pl"] = formats.moment_pl
    return env


def no_fetching() -> URLFetcher:
    """A fetcher that refuses every protocol: a document never loads anything from outside."""
    from weasyprint.urls import URLFetcher

    return URLFetcher(allowed_protocols=frozenset())


def render(report_type: str, document: str, context: Mapping[str, object]) -> RenderedPdf:
    """Render `<document>.html` of the current version of `report_type` with `context` to PDF."""
    from weasyprint import CSS, HTML

    version = current_version(report_type)
    folder = f"{report_type}/v{version}"
    html = environment().get_template(f"{folder}/{document}.html").render(**context, template_version=version)
    css = (TEMPLATES / folder / f"{document}.css").read_text(encoding="utf-8")
    fetcher = no_fetching()
    rendered = HTML(string=html, url_fetcher=fetcher).render(
        stylesheets=[CSS(string=css, url_fetcher=fetcher)]
    )
    content = rendered.write_pdf()
    if not isinstance(content, bytes):
        raise TypeError("WeasyPrint wrote no PDF bytes")
    return RenderedPdf(content=content, page_cnt=len(rendered.pages), template_version=version)
