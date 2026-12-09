"""Limits of the requirements that more than one domain applies."""

from __future__ import annotations

REQUEST_BODY_LIMIT = 1024 * 1024
"""NFR-03: a request body over 1 MB is refused with 413 (set on each operation that takes one)."""

REPORT_FILE_LIMIT = 10 * 1024 * 1024
"""BR-13: a report file is at most 10 MB (report.file_size_cnt, checked before it is stored)."""
