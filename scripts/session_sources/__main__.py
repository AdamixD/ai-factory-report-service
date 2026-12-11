"""Run as `python3 scripts/session_sources` (or `python3 -m session_sources` from `scripts/`)."""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ in (None, ""):  # run as a directory: make the package importable by its name
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from session_sources.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
