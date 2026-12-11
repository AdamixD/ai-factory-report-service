"""Types of the session sources: one adapter per agent tool behind one interface (ADR-0095, spec 468).

An adapter reads one tool's local session records into `Session`s of normalised `Event`s. It never returns
text of a session: no prompt, answer, tool input or output (FR-008).
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field, fields
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Protocol

KINDS = ("human", "agent", "subagent")
STEP_NAME = r"speckit-[a-z][a-z0-9-]*|af-code-review"  # a skill or command that marks a step
STEP_SKILL = re.compile(rf"^({STEP_NAME})$")
REVIEW_SKILL, REVIEW_STEP = "af-code-review", "review"  # the review step of the execution record (ADR-0107)
# The fields a session may not know; each unknown one becomes `null` in the summary and a gap.
UNKNOWN_FIELDS = ("tokens", "requests", "time", "steps", "subagents", "skipped", "records")


def _add(a: int | None, b: int | None) -> int | None:
    return None if a is None or b is None else a + b


@dataclass(frozen=True)
class Usage:
    """Tokens and requests of API calls; `None` is unknown, never zero. The cache writes' split into the 5-minute
    and the 1-hour cache (spec 524) is additive: unknown unless an adapter reads it."""

    input_tokens: int | None = 0
    output_tokens: int | None = 0
    cache_read_tokens: int | None = 0
    cache_write_tokens: int | None = 0
    requests: int | None = 0
    cache_write_5m_tokens: int | None = None
    cache_write_1h_tokens: int | None = None

    def __add__(self, other: Usage) -> Usage:
        return Usage(*(_add(getattr(self, f.name), getattr(other, f.name)) for f in fields(Usage)))

    def without(self, names: tuple[str, ...]) -> Usage:
        """The same usage with the named fields unknown."""
        return Usage(**{f.name: (None if f.name in names else getattr(self, f.name)) for f in fields(Usage)})

    def as_dict(self) -> dict[str, int | None]:
        return {f.name: getattr(self, f.name) for f in fields(Usage)}


TOKEN_FIELDS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")
SPLIT_FIELDS = ("cache_write_5m_tokens", "cache_write_1h_tokens")  # spec 524: additive, summary version 1


@dataclass(frozen=True)
class Event:
    time: datetime  # aware, UTC
    kind: str  # one of KINDS
    branch: str | None = None  # the branch the record names, None when it names none
    cwd: str | None = None
    model: str | None = None
    usage: Usage | None = None  # one API call is on exactly one event
    step: str | None = None  # Spec Kit step without the `speckit-` prefix


@dataclass
class Session:
    tool: str
    id: str
    cwd: str | None = None
    events: list[Event] = field(default_factory=list)
    unknown: dict[str, str] = field(default_factory=dict)  # field of UNKNOWN_FIELDS -> reason


@dataclass(frozen=True)
class Gap:
    tool: str
    field: str
    reason: str

    def as_dict(self) -> dict[str, str]:
        return {"tool": self.tool, "field": self.field, "reason": self.reason}


@dataclass(frozen=True)
class Repo:
    """The repository measured: its main worktree, every worktree with its branch, and the fork point."""

    root: str
    worktrees: dict[str, str | None]
    fork_time: datetime | None = None

    def paths(self) -> list[str]:
        return sorted({self.root, *self.worktrees}, key=len, reverse=True)

    def holds(self, cwd: str | None) -> bool:
        """Whether a working directory is the repository, one of its worktrees, or inside one."""
        return cwd is not None and any(_inside(cwd, p) for p in self.paths())

    def in_linked_worktree(self, cwd: str | None) -> bool:
        """Whether `cwd` lies in a worktree other than the main one (whose checkout changes over time)."""
        if cwd is None:
            return False
        holder = next((p for p in sorted(self.worktrees, key=len, reverse=True) if _inside(cwd, p)), None)
        return holder is not None and os.path.normpath(holder) != os.path.normpath(self.root)

    def branch_of(self, cwd: str | None) -> str | None:
        """The branch checked out in the worktree that holds `cwd` (the longest matching path)."""
        if cwd is None:
            return None
        for path in sorted(self.worktrees, key=len, reverse=True):
            if _inside(cwd, path):
                return self.worktrees[path]
        return None


def _inside(cwd: str, path: str) -> bool:
    cwd, path = os.path.normpath(cwd), os.path.normpath(path)
    return cwd == path or cwd.startswith(path.rstrip(os.sep) + os.sep)


class SessionSource(Protocol):
    tool: str

    def available(self) -> bool:
        """Whether the tool's record store exists on this machine."""

    def sessions(self, repo: Repo) -> list[Session]:
        """The sessions with events whose working directory is in `repo`, events in time order."""


Factory = Callable[[Path | None], SessionSource]
_REGISTRY: dict[str, Factory] = {}


def register(tool: str, factory: Factory) -> None:
    """Register an adapter factory; it takes the tool's home directory, or None for its default."""
    _REGISTRY[tool] = factory


def unregister(tool: str) -> None:
    _REGISTRY.pop(tool, None)


def adapters() -> dict[str, Factory]:
    return dict(_REGISTRY)


def parse_time(value: object) -> datetime | None:
    """An ISO 8601 timestamp or epoch milliseconds as an aware UTC datetime; None when unreadable."""
    try:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return datetime.fromtimestamp(value / 1000, tz=timezone.utc)
        if isinstance(value, str) and value:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed.astimezone(timezone.utc) if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None
    return None


def step_of(skill: object) -> str | None:
    """The step an invoked skill or command marks, one rule for every adapter: `speckit-<step>` gives `<step>`,
    `af-code-review` gives `review` (ADR-0107), any other name none."""
    if not isinstance(skill, str) or not STEP_SKILL.match(skill):
        return None
    return REVIEW_STEP if skill == REVIEW_SKILL else skill.removeprefix("speckit-")


def as_int(value: object) -> int | None:
    """A non-negative integer count, or None when the value is not one."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        return None
    return int(value)
