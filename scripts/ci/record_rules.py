#!/usr/bin/env python3
"""The execution record's own rules (FR-38, FR-64, ADR-0096, ADR-0107; spec 238, spec 525).

One definition for the writer (`scripts/execution_record.py`), the gate of CI `Review record`
(`check_review_record.py`, which CI runs from a copy with this module beside it) and the dashboard:

- the schema name, the versions and their step lists: version 1 lists specify, clarify, plan, tasks,
  analyze and implement; version 2 adds review (ADR-0107);
- `problems(record)`: why a file is not a record of a known version (a reader shows "no data");
- `step_states(record)`: for each Spec Kit step, `invoked` when a measured tool's sessions show its own skill
  or command (the tool object's `steps` holds it), `unverified` when not and a measured tool cannot show
  steps (its `steps` is null), else `not invoked` (spec 525 data-model.md "Invocation evidence");
- the two parts of the review record `review.md` the execution record reads: the round heading (`ROUND`, also
  the review check's) and the maintainer's overrides of steps not invoked (`## Spec Kit steps`,
  `step_overrides`);
- `step_report(record, overrides, review)`: the one wording of the step gate's failures, warnings and notes,
  for CI `Review record` and for `execution_record.py write` (spec 525 contracts/step-gate.md).

Standard library only.
"""

from __future__ import annotations

import re

SCHEMA = "af-execution-record"
STEPS_V1 = ("specify", "clarify", "plan", "tasks", "analyze", "implement")
STEPS_V2 = STEPS_V1 + ("review",)
STEPS_BY_VERSION = {1: STEPS_V1, 2: STEPS_V2}
VERSION = max(STEPS_BY_VERSION)  # the version the writer writes
SPEC_KIT_STEPS = STEPS_V1  # the steps the gate requires to be invoked (FR-64)
INVOKED, UNVERIFIED, NOT_INVOKED = "invoked", "unverified", "not invoked"
MEASURED = "measured"
SHA = re.compile(r"^[0-9a-f]{40}$")
UTC = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")  # a timestamp of the record (spec 238 data-model.md)
ROUND = re.compile(r"^## Round (\d+) [–-] (\d{4}-\d{2}-\d{2}) [–-] `([0-9a-f]{7,40})`\s*$")  # number, date, sha
STEPS_HEADING = "## Spec Kit steps"  # the maintainer's overrides of steps not invoked (FR-64, ADR-0107)
STEP_OVERRIDE = re.compile(r"^- ([a-z][a-z0-9-]*): overridden:(.*)$")
KEYS = ("schema", "version", "feature", "branch", "base", "head", "measured_at", "away_minutes",
        "summary_version", "tools", "steps", "gaps")


def problems(record: object) -> list[str]:
    """Why `record` is not an execution record of a known version; [] when it is one."""
    if not isinstance(record, dict):
        return ["not a JSON object"]
    found = [f"missing {key}" for key in KEYS if key not in record]
    if found:
        return found
    version = record["version"]
    if record["schema"] != SCHEMA or isinstance(version, bool) or version not in STEPS_BY_VERSION:
        known = " or ".join(str(v) for v in STEPS_BY_VERSION)
        return [f"schema {record['schema']!r} version {version!r}, expected {SCHEMA!r} version {known}"]
    for key in ("feature", "branch", "base"):
        if not isinstance(record[key], str) or not record[key]:
            found.append(f"{key} is not a non-empty string")
    if not isinstance(record["measured_at"], str) or not UTC.match(record["measured_at"]):
        found.append("measured_at is not a UTC time ending in Z")
    if not isinstance(record["head"], str) or not SHA.match(record["head"]):
        found.append("head is not a full SHA")
    for key in ("away_minutes", "summary_version"):
        if not isinstance(record[key], int) or isinstance(record[key], bool):
            found.append(f"{key} is not an integer")
    if not isinstance(record["tools"], list) or not all(isinstance(t, dict) and "tool" in t and "status" in t for t in record["tools"]):
        found.append("tools is not a list of tool objects")
    steps, expected = record["steps"], STEPS_BY_VERSION[version]
    if not isinstance(steps, list) or [s.get("step") if isinstance(s, dict) else None for s in steps] != list(expected):
        found.append(f"steps does not list {', '.join(expected)} in order")
    else:
        for s in steps:
            at, source = s.get("at"), s.get("source")
            if at is not None and not (isinstance(at, str) and UTC.match(at)):
                found.append(f"step {s['step']}: at is not a UTC time ending in Z")
            if source is not None and not (isinstance(source, str) and source):
                found.append(f"step {s['step']}: source is not a non-empty string")
            if (at is None) != (source is None):
                found.append(f"step {s['step']}: at and source must both be set or both null")
    if not isinstance(record["gaps"], list) or not all(isinstance(g, dict) and {"tool", "field", "reason"} <= g.keys() for g in record["gaps"]):
        found.append("gaps is not a list of {tool, field, reason}")
    return found


def measured_tools(record: dict) -> list[dict]:
    """The tool objects with sessions on the branch (status `measured`); a tool without them shows nothing."""
    return [tool for tool in record.get("tools") or [] if isinstance(tool, dict) and tool.get("status") == MEASURED]


def blind_tools(record: dict) -> list[str]:
    """The measured tools whose records cannot show steps (`steps: null`; none since T-73, spec 495)."""
    return [str(tool.get("tool")) for tool in measured_tools(record) if tool.get("steps") is None]


def step_states(record: dict) -> dict[str, str]:
    """`invoked`, `unverified` or `not invoked` for each Spec Kit step of a valid record (versions 1 and 2)."""
    shown = {step for tool in measured_tools(record) if isinstance(tool.get("steps"), dict) for step in tool["steps"]}
    blind = bool(blind_tools(record))
    return {step: INVOKED if step in shown else UNVERIFIED if blind else NOT_INVOKED for step in SPEC_KIT_STEPS}


def step_source(record: dict, step: str) -> str:
    """How the record times a step, for a message: its source, or `not timed`."""
    entry = next((s for s in record.get("steps") or [] if isinstance(s, dict) and s.get("step") == step), None)
    source = entry.get("source") if entry else None
    return f"timed from {source}" if source else "not timed"


def step_overrides(path: str, text: str) -> tuple[dict[str, str], list[str]]:
    """The `## Spec Kit steps` section of the review record at `path`: {step: reason} and the problems of its lines."""
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if line.rstrip() == STEPS_HEADING]
    if not starts:
        return {}, []
    where = f"{path} {STEPS_HEADING}"
    problems = [f"{path}: '{STEPS_HEADING}' appears {len(starts)} times"] if len(starts) > 1 else []
    end = next((i for i in range(starts[0] + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    overrides: dict[str, str] = {}
    for line in (line.strip() for line in lines[starts[0] + 1 : end]):
        if not line:
            continue
        found = STEP_OVERRIDE.match(line)
        if not found:
            problems.append(f"{where}: line {line!r} is not '- <step>: overridden: <reason>'")
            continue
        step, reason = found.group(1), found.group(2).strip()
        if step not in SPEC_KIT_STEPS:
            problems.append(f"{where}: {step} is not a Spec Kit step ({', '.join(SPEC_KIT_STEPS)})")
        elif not reason:
            problems.append(f"{where}: {step}: override without a reason")
        elif step in overrides:
            problems.append(f"{where}: {step} is overridden twice")
        else:
            overrides[step] = reason
    return overrides, problems


def step_report(record: dict, overrides: dict[str, str], review: str) -> tuple[list[str], list[str], list[str]]:
    """(failures, warnings, notes) of the Spec Kit steps of a valid record given the review record's overrides:
    a step not invoked and not overridden fails; an unverified step warns; an override is noted."""
    failures: list[str] = []
    warnings: list[str] = []
    notes: list[str] = []
    blind = ", ".join(blind_tools(record))
    for step, state in step_states(record).items():
        if state == NOT_INVOKED and step in overrides:
            notes.append(f"step {step} overridden: {overrides[step]}")
        elif state == NOT_INVOKED:
            failures.append(f"step {step} was not invoked ({step_source(record, step)}); invoke /speckit-{step} and write "
                            f"the record again, or record the maintainer's override in {review}: '{STEPS_HEADING}' "
                            f"with '- {step}: overridden: <reason>' (FR-64, ADR-0107)")
        else:
            if state == UNVERIFIED:
                warnings.append(f"step {step} is unverified: the records of {blind} show no Spec Kit invocations")
            if step in overrides:
                notes.append(f"step {step} is overridden but {state}; the line is not needed")
    return failures, warnings, notes


def first_round_sha(text: str) -> str | None:
    """The commit that round 1 of a review record names, or None."""
    for line in text.splitlines():
        found = ROUND.match(line)
        if found and found.group(1) == "1":
            return found.group(3)
    return None
