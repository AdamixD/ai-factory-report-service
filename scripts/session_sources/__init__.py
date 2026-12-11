"""Session sources: the measurement source of the execution record (FR-38, ADR-0095, spec 468).

One adapter per agent tool reads its local session records into normalised sessions; `measure` turns the
sessions of a branch into the tool-neutral branch summary that US-20's execution record is built from.
Standard library only. Adding a tool: write an adapter (`SessionSource`) and `register` it.
"""

from __future__ import annotations

from . import claude_code, copilot  # noqa: F401  (register the built-in adapters)
from .aggregate import AWAY, VERSION, measure, measure_tool
from .model import Event, Gap, Repo, Session, SessionSource, Usage, adapters, register, unregister

__all__ = [
    "AWAY", "VERSION", "Event", "Gap", "Repo", "Session", "SessionSource", "Usage",
    "adapters", "measure", "measure_tool", "register", "unregister",
]
