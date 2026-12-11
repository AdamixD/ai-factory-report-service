"""The branch summary from the sessions of every adapter (ADR-0095, spec 468, data-model.md).

Attribution: an event counts for the branch when its record names the branch, or, when it names none, when
its working directory is a worktree checked out on the branch. Events of a session before its first event on
the branch are unattributed. A session with no recorded branch and none of its events on the branch is
unattributed when it overlaps the branch's lifetime, and not counted otherwise.

Time: on the main thread, a gap up to the away threshold that ends at a human prompt is waiting, any other
such gap is active; longer gaps are away. Subagent events add tokens, not time.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from datetime import datetime, timedelta, timezone

from .model import SPLIT_FIELDS, TOKEN_FIELDS, Event, Gap, Repo, Session, SessionSource, Usage

VERSION = 1
AWAY = timedelta(minutes=15)
PARTS = ("attributed", "unattributed")
ZERO = Usage(**{f.name: 0 for f in fields(Usage)})  # the start of a sum: every count known, the split included
UNKNOWN = Usage(**{f.name: None for f in fields(Usage)})


@dataclass
class _Part:
    sessions: set[str] = field(default_factory=set)
    models: dict[str, dict[str, Usage]] = field(default_factory=dict)
    active: float = 0.0
    waiting: float = 0.0
    unknown: dict[str, list[str]] = field(default_factory=dict)  # field -> reasons, one per session

    def add_usage(self, model: str, kind: str, usage: Usage) -> None:
        slot = self.models.setdefault(model, {"main": ZERO, "subagent": ZERO})
        key = "subagent" if kind == "subagent" else "main"
        slot[key] = slot[key] + usage

    def summary(self) -> dict:
        blank = _unknown_names(self.unknown)
        models = {
            name: {key: _mask(usage, blank, key).as_dict() for key, usage in slot.items()}
            for name, slot in sorted(self.models.items())
        }
        main = sum((slot["main"] for slot in self.models.values()), ZERO)
        sub = sum((slot["subagent"] for slot in self.models.values()), ZERO)
        totals = {"main": _mask(main, blank, "main"), "subagent": _mask(sub, blank, "subagent")}
        # Where the tool does not tell subagent calls apart, `main` already holds every call.
        totals["all"] = totals["main"] + (ZERO if "subagents" in blank else totals["subagent"])
        timed = "time" not in self.unknown
        return {
            "sessions": len(self.sessions),
            "models": models,
            "totals": {key: usage.as_dict() for key, usage in totals.items()},
            "active_seconds": round(self.active) if timed else None,
            "waiting_seconds": round(self.waiting) if timed else None,
        }


def _unknown_names(unknown: dict[str, list[str]]) -> tuple[str, ...]:
    names: tuple[str, ...] = ()
    if "tokens" in unknown:
        names += TOKEN_FIELDS + SPLIT_FIELDS
    if "requests" in unknown:
        names += ("requests",)
    if "subagents" in unknown:
        names += ("subagents",)
    return names


def _mask(usage: Usage, names: tuple[str, ...], key: str) -> Usage:
    if key == "subagent" and "subagents" in names:
        return UNKNOWN
    return usage.without(tuple(n for n in names if n != "subagents"))


def _labels(session: Session, repo: Repo, branch: str, now: datetime) -> list[str | None]:
    events = session.events
    effective = [e.branch if e.branch is not None else repo.branch_of(e.cwd or session.cwd) for e in events]
    on_branch = [e.time for e, b in zip(events, effective) if b == branch]
    if on_branch:
        first = min(on_branch)
        return ["attributed" if b == branch else ("unattributed" if e.time < first else None)
                for e, b in zip(events, effective)]
    if _unbranched(session) and repo.fork_time is not None and not repo.in_linked_worktree(session.cwd):
        # No branch recorded and not in a worktree of another branch: unattributed within the branch's life.
        start, end = min(e.time for e in events), max(e.time for e in events)
        if end >= repo.fork_time and start <= now:
            return ["unattributed"] * len(events)
    return [None] * len(events)


def _unbranched(session: Session) -> bool:
    """A session with events, none of which records a branch."""
    return bool(session.events) and all(e.branch is None for e in session.events)


def _times(events: list[Event], labels: list[str | None], parts: dict[str, _Part], away: timedelta) -> None:
    main = sorted(((e, label) for e, label in zip(events, labels) if e.kind != "subagent"),
                  key=lambda pair: pair[0].time)
    for (before, _), (after, label) in zip(main, main[1:]):
        gap = after.time - before.time
        if label is None or gap > away:
            continue
        if after.kind == "human":
            parts[label].waiting += gap.total_seconds()
        else:
            parts[label].active += gap.total_seconds()


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _empty_part() -> dict:
    return {"sessions": 0, "models": None, "totals": None, "active_seconds": None, "waiting_seconds": None}


def measure_tool(source: SessionSource, repo: Repo, branch: str, now: datetime,
                 away: timedelta = AWAY) -> tuple[dict, list[Gap]]:
    """The summary of one tool for a branch, and its gaps."""
    tool = source.tool
    if not source.available():
        result = {"tool": tool, "status": "unavailable", "steps": None,
                  "attributed": _empty_part(), "unattributed": _empty_part()}
        return result, [Gap(tool, "records", "no session record store of this tool on this machine")]
    parts = {name: _Part() for name in PARTS}
    steps: dict[str, datetime] = {}
    steps_unknown: list[str] = []
    gaps: list[Gap] = []
    orphans = 0
    unread: list[str] = []
    for session in source.sessions(repo):
        if not session.events:
            unread.append(session.unknown.get("records", "the session's records hold no readable event"))
            continue
        labels = _labels(session, repo, branch, now)
        if not any(labels):
            if repo.fork_time is None and _unbranched(session) and not repo.in_linked_worktree(session.cwd):
                orphans += 1
            continue
        for event, label in zip(session.events, labels):
            if label is None:
                continue
            parts[label].sessions.add(session.id)
            if event.usage is not None:
                parts[label].add_usage(event.model or "unknown", event.kind, event.usage)
            if event.step and (event.step not in steps or event.time < steps[event.step]):
                steps[event.step] = event.time
        for label in set(filter(None, labels)):
            for name, reason in session.unknown.items():
                if name == "steps":  # steps are per tool, not per part
                    continue
                parts[label].unknown.setdefault(name, []).append(reason)
        if "steps" in session.unknown:
            steps_unknown.append(session.unknown["steps"])
        _times(session.events, labels, parts, away)
    attributed = bool(parts["attributed"].sessions)
    result = {"tool": tool, "status": "measured" if attributed else "none"}
    if not any(part.sessions for part in parts.values()) or steps_unknown:
        result["steps"] = None
    else:
        result["steps"] = {k: _iso(v) for k, v in sorted(steps.items(), key=lambda kv: kv[1])}
    for name, part in parts.items():
        result[name] = part.summary() if part.sessions else _empty_part()
        for unknown, reasons in sorted(part.unknown.items()):
            gaps.append(Gap(tool, f"{name}.{unknown}", f"{reasons[0]} ({len(reasons)} session(s))"))
    if not attributed:
        gaps.append(Gap(tool, "sessions", f"no session of this tool attributed to branch {branch}"))
    if steps_unknown:
        gaps.append(Gap(tool, "steps", f"{steps_unknown[0]} ({len(steps_unknown)} session(s))"))
    if unread:
        gaps.append(Gap(tool, "records", f"{unread[0]} ({len(unread)} session(s) of the repository not read)"))
    if orphans:
        gaps.append(Gap(tool, "unattributed",
                        f"{orphans} session(s) record no branch and the branch's fork point is unknown"))
    return result, gaps


def measure(sources: list[SessionSource], repo: Repo, branch: str, now: datetime | None = None,
            away: timedelta = AWAY) -> dict:
    """The tool-neutral branch summary of data-model.md: the input of US-20's execution record."""
    now = now or datetime.now(timezone.utc)
    tools, gaps = [], []
    for source in sources:
        result, found = measure_tool(source, repo, branch, now, away)
        tools.append(result)
        gaps.extend(found)
    return {
        "version": VERSION,
        "branch": branch,
        "measured_at": _iso(now),
        "away_minutes": round(away.total_seconds() / 60),
        "tools": tools,
        "gaps": [gap.as_dict() for gap in gaps],
    }
