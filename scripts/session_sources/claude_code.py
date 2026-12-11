"""The Claude Code adapter (ADR-0095, spec 468 research R1).

Reads `<CLAUDE_CONFIG_DIR or ~/.claude>/projects/<encoded cwd>/<session>.jsonl` and the session's
`<session>/subagents/agent-*.jsonl`. Takes from each `user` and `assistant` line only its time, working
directory, branch, sidechain flag, model (with `:fast` for a fast-mode call), usage (with the 5-minute / 1-hour
split of its cache writes) and API message id, and the name of an invoked `speckit-*` or `af-code-review`
skill or command (the latter as the step `review`, ADR-0107); it keeps no text of the session.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path

from .model import STEP_NAME, Event, Repo, Session, Usage, as_int, parse_time, register, step_of

TOOL = "claude-code"
COMMAND = re.compile(rf"<command-name>/?({STEP_NAME})</command-name>")


def default_home() -> Path:
    configured = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(configured) if configured else Path.home() / ".claude"


def encode(path: str) -> str:
    """Claude Code's project directory name for a working directory."""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def _blocks(content: object) -> list[dict]:
    return [block for block in content if isinstance(block, dict)] if isinstance(content, list) else []


def _is_prompt(line: dict) -> bool:
    if line.get("isMeta") or line.get("isSidechain") or "toolUseResult" in line:
        return False
    content = (line.get("message") or {}).get("content")
    if isinstance(content, str):
        return True
    blocks = _blocks(content)
    return bool(blocks) and not any(block.get("type") == "tool_result" for block in blocks)


def _step(line: dict) -> str | None:
    content = (line.get("message") or {}).get("content")
    if line.get("type") == "user" and isinstance(content, str):
        found = COMMAND.search(content)
        return step_of(found.group(1)) if found else None
    for block in _blocks(content):
        if line.get("type") == "user" and block.get("type") == "text":
            found = COMMAND.search(str(block.get("text", "")))
            if found:
                return step_of(found.group(1))
        if block.get("type") == "tool_use" and block.get("name") == "Skill":
            step = step_of((block.get("input") or {}).get("skill"))
            if step:
                return step
    return None


def _split(usage: dict, write: int | None) -> tuple[int | None, int | None]:
    """The cache writes of one call split into the 5-minute and the 1-hour cache (spec 524); unknown without it."""
    if write == 0:
        return 0, 0
    creation = usage.get("cache_creation")
    if not isinstance(creation, dict):
        return None, None
    five, hour = as_int(creation.get("ephemeral_5m_input_tokens")), as_int(creation.get("ephemeral_1h_input_tokens"))
    return (five, hour) if five is not None and hour is not None and five + hour == write else (None, None)


def _usage(message: dict) -> Usage | None:
    usage = message.get("usage")
    if not isinstance(usage, dict):
        return None
    write = as_int(usage.get("cache_creation_input_tokens"))
    five, hour = _split(usage, write)
    return Usage(
        input_tokens=as_int(usage.get("input_tokens")),
        output_tokens=as_int(usage.get("output_tokens")),
        cache_read_tokens=as_int(usage.get("cache_read_input_tokens")),
        cache_write_tokens=write,
        requests=1,
        cache_write_5m_tokens=five,
        cache_write_1h_tokens=hour,
    )


def _model(message: dict, name: str) -> str:
    """The model a call is priced as: fast-mode calls apart under `<id>:fast` (spec 524)."""
    usage = message.get("usage")
    return f"{name}:fast" if isinstance(usage, dict) and usage.get("speed") == "fast" else name


class ClaudeCode:
    tool = TOOL

    def __init__(self, home: Path | None = None) -> None:
        self.home = home if home is not None else default_home()

    def available(self) -> bool:
        return (self.home / "projects").is_dir()

    def _directories(self, repo: Repo) -> list[Path]:
        prefixes = {encode(path) for path in repo.paths()}
        projects = self.home / "projects"
        return sorted(d for d in projects.iterdir()
                      if d.is_dir() and any(d.name.startswith(prefix) for prefix in prefixes))

    def sessions(self, repo: Repo) -> list[Session]:
        if not self.available():
            return []
        exact = {encode(path) for path in repo.paths()}
        found: list[Session] = []
        for directory in self._directories(repo):
            for record in sorted(directory.glob("*.jsonl")):
                session = Session(tool=TOOL, id=record.stem)
                tally = _Tally()
                self._read(record, repo, session, tally, sidechain=False)
                for sub in sorted((directory / record.stem / "subagents").glob("agent-*.jsonl")):
                    self._read(sub, repo, session, tally, sidechain=True)
                tally.note(session)
                if session.events:
                    session.events.sort(key=lambda e: e.time)
                    session.cwd = session.events[0].cwd
                    found.append(session)
                elif tally.untimed:  # lines of the repository, none with a readable time
                    session.unknown["records"] = (f"{tally.untimed} record line(s) of the repository, none with "
                                                  "a readable timestamp")
                    found.append(session)
                elif (tally.files or tally.unreadable) and directory.name in exact:
                    # nothing readable, but the directory is the repository's own
                    session.unknown.setdefault("records", f"{tally.unreadable} unreadable record line(s), no event")
                    found.append(session)
        return found

    def _read(self, path: Path, repo: Repo, session: Session, tally: _Tally, sidechain: bool) -> None:
        try:
            handle = path.open(encoding="utf-8", errors="replace")
        except OSError as error:
            tally.files.append(f"{path.name} ({type(error).__name__})")
            return
        with handle:
            for raw in handle:
                try:
                    line = json.loads(raw)
                except ValueError:
                    tally.unreadable += 1
                    continue
                if not isinstance(line, dict) or line.get("type") not in ("user", "assistant"):
                    continue
                cwd = line.get("cwd") if isinstance(line.get("cwd"), str) else None
                if not repo.holds(cwd):
                    continue
                time = parse_time(line.get("timestamp"))
                if time is None:
                    tally.untimed += 1
                    if line["type"] == "assistant" and "usage" in (line.get("message") or {}):
                        tally.untimed_usage += 1
                    continue
                session.events.append(self._event(line, time, cwd, tally.seen, sidechain))

    def _event(self, line: dict, time: datetime, cwd: str, seen: set[str], sidechain: bool) -> Event:
        side = sidechain or bool(line.get("isSidechain"))
        branch = line.get("gitBranch") if isinstance(line.get("gitBranch"), str) and line.get("gitBranch") else None
        message = line.get("message") if isinstance(line.get("message"), dict) else {}
        kind = "subagent" if side else ("human" if line["type"] == "user" and _is_prompt(line) else "agent")
        model = usage = None
        if line["type"] == "assistant":
            name = message.get("model")
            key = message.get("id") or line.get("requestId")
            if isinstance(name, str) and not name.startswith("<"):
                model = _model(message, name)
                if key is None or key not in seen:
                    usage = _usage(message)
                    if key is not None and usage is not None:
                        seen.add(key)
        return Event(time=time, kind=kind, branch=branch, cwd=cwd, model=model, usage=usage,
                     step=_step(line))


class _Tally:
    """What a session's record files could not give: unreadable files and lines, lines without a time."""

    def __init__(self) -> None:
        self.seen: set[str] = set()  # API message ids already counted
        self.files: list[str] = []
        self.unreadable = 0
        self.untimed = 0
        self.untimed_usage = 0

    def note(self, session: Session) -> None:
        if self.files:
            session.unknown["records"] = f"record file(s) cannot be read: {', '.join(self.files)}"
        if self.unreadable or self.untimed:
            session.unknown["skipped"] = (f"{self.unreadable} unreadable and {self.untimed} untimed "
                                          "record line(s) skipped")
        if self.untimed_usage:
            session.unknown["tokens"] = session.unknown["requests"] = (
                f"{self.untimed_usage} API message line(s) without a readable timestamp")


register(TOOL, ClaudeCode)
