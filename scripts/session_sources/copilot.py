"""The GitHub Copilot adapter (ADR-0095; the record format verified by T-73, spec 495).

Reads `${COPILOT_HOME:-~/.copilot}/session-state/<session>/events.jsonl` and `workspace.yaml` of the VS Code
Copilot harness, verified on a real session of Copilot runtime 1.0.122 in VS Code 1.150.0 (2026-12-11; spec 495
`contracts/copilot-session-record.md`). Every line has `type`, `data` and `timestamp`; a subagent's lines also
`agentId`. Taken: the working directory and branch of `session.start` `data.context` (else `workspace.yaml`); a
`user.message` of the lead as the human's prompt; one API call per `session.usage_record` (`data.usage`, counted
once by its `accounting.usageId`); the step of a `skill.invoked` (`data.name`, by slash command or by the model);
totals of `session.shutdown` only for a session without per-call usage. Whatever the records do not hold is
reported unknown with a reason, never zero. The adapter keeps no text of a session.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from .model import Event, Repo, Session, Usage, as_int, parse_time, register, step_of

TOOL = "copilot"
USAGE = "session.usage_record"
SHUTDOWN = "session.shutdown"
NO_USAGE_REASON = "the Copilot session holds no usage event"


def default_home() -> Path:
    configured = os.environ.get("COPILOT_HOME")
    return Path(configured) if configured else Path.home() / ".copilot"


def _workspace(path: Path) -> dict[str, str]:
    """`key: value` lines of `workspace.yaml` (flat; no YAML library needed)."""
    found: dict[str, str] = {}
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            key, sep, value = line.partition(":")
            if sep and key and not key.startswith((" ", "#")):
                found[key.strip()] = value.strip().strip("'\"")
    except OSError:
        pass
    return found


def _data(row: dict) -> dict:
    return row["data"] if isinstance(row.get("data"), dict) else {}


def _usage(values: dict, requests: int | None) -> Usage | None:
    """One call's or one model's usage; a count the record does not hold is None, never 0."""
    total = as_int(values.get("inputTokens"))
    output = as_int(values.get("outputTokens"))
    if total is None and output is None:
        return None
    read = as_int(values.get("cacheReadTokens"))
    write = as_int(values.get("cacheWriteTokens"))
    # inputTokens includes both cache buckets (verified: inputTokens = fresh + cacheRead + cacheWrite on every call),
    # so fresh input is known only with both. The records give no 5-minute / 1-hour split of the cache writes, so
    # it stays unknown (spec 524).
    fresh = None if None in (total, read, write) else max(total - read - write, 0)
    return Usage(input_tokens=fresh, output_tokens=output, cache_read_tokens=read, cache_write_tokens=write,
                 requests=requests)


def _call(data: dict) -> tuple[str | None, Usage, str | None]:
    """The model, the usage and the usage id of one `session.usage_record`."""
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    model = usage.get("model")
    accounting = usage.get("accounting") if isinstance(usage.get("accounting"), dict) else {}
    ident = accounting.get("usageId")
    return ((model if isinstance(model, str) else None), _usage(usage, 1) or Usage(None, None, None, None, 1),
            (ident if isinstance(ident, str) and ident else None))


def _activity(kind: str) -> bool:
    """An event type that marks the human's, the agent's or a subagent's activity (spec 495 research R7)."""
    return kind in ("user.message", USAGE, "skill.invoked") or kind.startswith(("assistant.", "tool.", "subagent."))


def _shutdown(data: dict) -> list[tuple[str, Usage]]:
    found = []
    metrics = data.get("modelMetrics")
    for model, values in (metrics.items() if isinstance(metrics, dict) else []):
        if not isinstance(values, dict):
            continue
        requests = values.get("requests")
        count = as_int(requests.get("count")) if isinstance(requests, dict) else None
        usage = _usage(values.get("usage") if isinstance(values.get("usage"), dict) else {}, count)
        if usage is not None:
            found.append((str(model), usage))
    return found


class Copilot:
    tool = TOOL

    def __init__(self, home: Path | None = None) -> None:
        self.home = home if home is not None else default_home()

    def available(self) -> bool:
        return (self.home / "session-state").is_dir()

    def sessions(self, repo: Repo) -> list[Session]:
        if not self.available():
            return []
        found = []
        seen: set[str] = set()  # usage ids already counted: a forked session repeats its source's calls
        for record in sorted((self.home / "session-state").glob("*/events.jsonl")):
            session = self._read(record, repo, seen)
            if session is not None:
                found.append(session)
        return found

    def _read(self, record: Path, repo: Repo, seen: set[str]) -> Session | None:
        workspace = _workspace(record.parent / "workspace.yaml")
        cwd, branch = workspace.get("cwd") or None, workspace.get("branch") or None
        rows, skipped = [], 0
        try:
            with record.open(encoding="utf-8", errors="replace") as handle:
                for raw in handle:
                    try:
                        row = json.loads(raw)
                    except ValueError:
                        skipped += 1
                        continue
                    if isinstance(row, dict) and isinstance(row.get("type"), str):
                        rows.append(row)
        except OSError as error:
            if not repo.holds(cwd):
                return None
            return Session(tool=TOOL, id=record.parent.name, cwd=cwd,
                           unknown={"records": f"the record file cannot be read ({type(error).__name__})"})
        for row in rows:
            if row["type"] == "session.start":
                context = _data(row).get("context") if isinstance(_data(row).get("context"), dict) else {}
                cwd = context.get("cwd") or cwd
                branch = context.get("branch") or branch
        if not repo.holds(cwd):
            return None
        session = Session(tool=TOOL, id=record.parent.name, cwd=cwd)
        per_call = any(row["type"] == USAGE for row in rows)
        totals: list[tuple[datetime | None, str, Usage]] = []
        untimed = untimed_usage = calls = 0
        for row in rows:
            time = parse_time(row.get("timestamp"))
            if row["type"] == SHUTDOWN:  # totals, not activity: closing VS Code appends one to older sessions too
                if not per_call:
                    totals.extend((time, model, usage) for model, usage in _shutdown(_data(row)))
                continue
            if not _activity(row["type"]):
                continue
            if time is None:
                untimed += 1
                untimed_usage += row["type"] == USAGE
                continue
            calls += row["type"] == USAGE
            session.events.append(self._event(row, time, cwd, branch, seen))
        # Totals at shutdown carry tokens, not activity: they take the time of the last activity.
        last = max((e.time for e in session.events), default=None)
        for time, model, usage in totals:
            if last:
                session.events.append(Event(time=last, kind="agent", branch=branch, cwd=cwd, model=model,
                                            usage=usage))
        session.events.sort(key=lambda e: e.time)
        if not session.events:
            if untimed:
                session.unknown["records"] = f"{untimed} Copilot event(s) of the session, none with a readable `timestamp`"
            elif skipped:
                session.unknown["records"] = f"{skipped} unreadable Copilot record line(s), no event"
            else:
                return None  # no activity at all: an empty chat, or a session VS Code only closed
            return session
        usages = [e.usage for e in session.events if e.usage is not None]
        if untimed_usage:
            session.unknown["tokens"] = session.unknown["requests"] = (
                f"{untimed_usage} Copilot usage event(s) without a readable `timestamp`")
        elif not usages and not calls:  # calls all counted in another session (a fork) are known, not missing
            session.unknown["tokens"] = session.unknown["requests"] = NO_USAGE_REASON
        else:
            if any(None in (u.input_tokens, u.output_tokens, u.cache_read_tokens, u.cache_write_tokens)
                   for u in usages):
                session.unknown["tokens"] = "a Copilot usage event lacks some token counts"
            if any(u.requests is None for u in usages):
                session.unknown["requests"] = "the Copilot totals at shutdown hold no request count"
        if skipped or untimed:
            session.unknown["skipped"] = f"{skipped} unreadable and {untimed} untimed record line(s) skipped"
        return session

    @staticmethod
    def _event(row: dict, time: datetime, cwd: str | None, branch: str | None, seen: set[str]) -> Event:
        kind, data = row["type"], _data(row)
        subagent = isinstance(row.get("agentId"), str) and bool(row["agentId"])
        who = "subagent" if subagent else ("human" if kind == "user.message" else "agent")
        if kind == USAGE:
            model, usage, ident = _call(data)
            if ident is not None and ident in seen:
                return Event(time=time, kind=who, branch=branch, cwd=cwd)  # a call already counted
            if ident is not None:
                seen.add(ident)
            return Event(time=time, kind=who, branch=branch, cwd=cwd, model=model, usage=usage)
        step = step_of(data.get("name")) if kind == "skill.invoked" else None
        return Event(time=time, kind=who, branch=branch, cwd=cwd, step=step)


register(TOOL, Copilot)
