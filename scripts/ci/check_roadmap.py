#!/usr/bin/env python3
"""Check the roadmap `docs/roadmap.md` of a product or of core (CI `Roadmap`, FR-31, ADR-0025, ADR-0040, ADR-0044, ADR-0047).

The format is owned by the `af-roadmap` skill (`references/roadmap-format.md`):
a `## Stage` list (`- Current: <stage>`, `- Stages: <stage>, …`, `- Gate: …`,
`- Done when: …`), then `## Now`, `## Next` and `## Later`, each one table
  | ID | Item | FR | After | State | Issue | Notes |
and, once an epic is finished, an optional `## Done` with the same table.

Errors:
1. the Stage list is missing an item, `Stages` differs from the repository's list
   (a product by what its stacks provide, from `.factory/capabilities.json` written
   by factory sync – with `ui`, or when the file is missing: P0a, P0b, P1, P2, P3,
   P4, P5; without `ui`: P0a, P0b, P3, P4, P5; core, `kind: core`: KM2, KM3, KM3b,
   KM4, KM5, ADR-0044) or `Current` is not one of them;
2. a horizon section or its table header is missing, or a row is malformed (ID
   `E<n>`, `US-<nn>` or `T-<nn>`, unique; a known state; Issue `#<n>` or `–`);
3. `After` names an unknown ID or the `after` links form a cycle;
4. a `ready` item has an `after` item that is not `done`;
5. `needs-clarification` has no `decide-at: <stage>` of the list in Notes;
   `deferred` and `dropped` have empty Notes;
6. an FR ID is not in `docs/requirements/requirements.md` or is deprecated;
7. an FR row of the register that is not deprecated appears in no item;
8. Now holds user stories or tasks but not exactly one epic row (the current
   epic, ADR-0040);
9. Now's epic state disagrees with its items: `done` while an item is not done,
   or not `in-progress` while some item has started (`in-progress` or `done`) and
   not all are done; `dropped` and `deferred` items do not count; a `dropped` epic
   (withdrawn, ADR-0082) keeps its `done` items and has no other item left unfinished;
10. a row of `## Done` is neither `done` nor `dropped`;
11. a `ready` item without an issue cites no context in the repository: no FR,
    no `ADR-NNNN` with a file `docs/adr/ADR-NNNN*.md` (in a product `core ADR-NNNN`
    does not count) and no existing path under `docs/` or `specs/` in Item or
    Notes; a vault trace or URL is not context (ADR-0044);
12. a pull request of a work branch whose description closes an issue (`Closes`, `Fixes` or
    `Resolves #<issue>`, GitHub's closing keywords, anywhere in it) leaves that issue's row not
    `done` – the branch's own issue or another item's (`--head-branch` and the description in
    PR_BODY; `Refs #<issue>` marks partial work; core FR-47, ADR-0076);
13. a requirement is still `accepted` while every item that cites it is `done` or `dropped` and
    at least one is `done`: it is `implemented` now (core FR-47, ADR-0076; a `proposed` one waits for
    the maintainer, and `scripts/ci/check_consistency.py` reports it).

Without `docs/roadmap.md` the check passes (a product makes its plan at the P0 → P1
gate). Core's roadmap follows the same format and rules with core's stages.
Usage: check_roadmap.py [root] [--head-branch NAME] [--only-closing]   (PR_BODY: the description)
  --only-closing checks rule 12 alone: the review workflow runs it again when the description is
  edited, which CI `Roadmap` does not see.
Exit code 0 = ok, 1 = errors. Standard library only; products run it with plain
python3.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_doc_ids as doc_ids  # noqa: E402  (the register's row parser, #338; managed beside this file)
import process_rules  # noqa: E402  (the work branch name, core ADR-0065; managed beside this file)

ROADMAP = Path("docs/roadmap.md")
REGISTER = Path("docs/requirements/requirements.md")
PROFILE = Path(".factory/factory.yaml")
CAPABILITIES = Path(".factory/capabilities.json")  # written by factory sync (ADR-0047)
HORIZONS = ("Now", "Next", "Later")
OPTIONAL_HORIZONS = ("Done",)
COLUMNS = ("ID", "Item", "FR", "After", "State", "Issue", "Notes")
STAGES = {
    "ui": ("P0a", "P0b", "P1", "P2", "P3", "P4", "P5"),  # a UI: the prototype stages P1 and P2
    "no-ui": ("P0a", "P0b", "P3", "P4", "P5"),  # no UI: P3 derives the contract from the sources
    "core": ("KM2", "KM3", "KM3b", "KM4", "KM5"),  # core's milestones (ADR-0044)
}
STAGE_KEYS = ("Current", "Stages", "Gate", "Done when")
STATES = ("planned", "ready", "in-progress", "done", "needs-clarification", "deferred", "dropped")
ITEM_ID = re.compile(r"E[1-9]\d*|US-\d{2,}|T-\d{2,}")
EPIC_ID = re.compile(r"E[1-9]\d*")
FR_ID = re.compile(r"FR-\d{2,}")
ISSUE = re.compile(r"#[1-9]\d*")
ADR_REF = re.compile(r"(core\s+)?\bADR-(\d{4})\b")
REPO_PATH = re.compile(r"(?<![\w/.:-])((?:docs|specs)/[^\s`)]*)")
DECIDE_AT = re.compile(r"decide-at:\s*([A-Za-z0-9]+)")
# GitHub's keywords that close an issue from a pull request description (core FR-47, ADR-0076)
CLOSING = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s*:?\s+#([1-9]\d*)\b", re.IGNORECASE)
BODY_VARIABLE = "PR_BODY"
ENDED = ("done", "dropped")
NONE = ("–", "-", "")


@dataclass(frozen=True)
class Item:
    line: int
    id: str
    fr: tuple[str, ...]
    after: tuple[str, ...]
    state: str
    notes: str
    issue: int | None = None
    horizon: str = ""
    text: str = ""


def cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def id_list(value: str) -> list[str]:
    return [] if value in NONE else [part.strip() for part in value.split(",")]


def profile_provides(root: Path) -> list[str] | None:
    """What the repository's stacks provide (`.factory/capabilities.json`); None when it cannot be read."""
    path = root / CAPABILITIES
    try:
        provides = json.loads(path.read_text(encoding="utf-8")).get("provides")
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(provides, list) or not all(isinstance(cap, str) for cap in provides):
        return None
    return provides


def is_core(root: Path) -> bool:
    path = root / PROFILE
    return path.is_file() and bool(re.search(r"^kind:\s*core\b", path.read_text(encoding="utf-8"), re.MULTILINE))


def stages_for(kind: str, provides: list[str] | None) -> tuple[str, tuple[str, ...]]:
    """(what decides the list, the stages): `kind: core` for core, else what the stacks provide
    (`ui` gives the prototype stages; unknown keeps the full list)."""
    if kind == "core":
        return "kind: core", STAGES["core"]
    if provides is None:
        return f"provides: unknown (no valid {CAPABILITIES}; run factory sync)", STAGES["ui"]
    return f"provides: [{', '.join(provides)}]", STAGES["ui" if "ui" in provides else "no-ui"]


def stage_list(root: Path) -> tuple[str, tuple[str, ...]]:
    """The stage list of the repository at `root`, from its profile."""
    return stages_for("core" if is_core(root) else "product", profile_provides(root))


def sections(lines: list[str]) -> dict[str, list[tuple[int, str]]]:
    """Lines of each `## ` section by heading, with 1-based line numbers."""
    found: dict[str, list[tuple[int, str]]] = {}
    current: str | None = None
    for number, line in enumerate(lines, 1):
        if line.startswith("## "):
            current = line[3:].strip()
            found[current] = []
        elif current is not None:
            found[current].append((number, line))
    return found


def check_stage(body: list[tuple[int, str]] | None, expected: tuple[str, ...], basis: str) -> tuple[list[str], tuple[str, ...]]:
    if body is None:
        return [f"{ROADMAP}: missing section '## Stage'"], expected
    values: dict[str, tuple[int, str]] = {}
    for number, line in body:
        match = re.match(r"^- ([A-Za-z ]+):\s*(.*)$", line)
        if match and match.group(1) in STAGE_KEYS:
            values[match.group(1)] = (number, match.group(2).strip())
    errors = [f"{ROADMAP}: Stage has no '- {key}: …' item" for key in STAGE_KEYS if not values.get(key, (0, ""))[1]]
    if "Stages" in values:
        number, text = values["Stages"]
        stages = tuple(part.strip() for part in text.split(","))
        if stages != expected:
            errors.append(f"{ROADMAP}:{number}: Stages must be {', '.join(expected)} for {basis}")
    if "Current" in values:
        number, text = values["Current"]
        if text not in expected:
            errors.append(f"{ROADMAP}:{number}: Current {text!r} is not one of {', '.join(expected)}")
    return errors, expected


def parse_items(found: dict[str, list[tuple[int, str]]]) -> tuple[list[Item], list[str]]:
    items: list[Item] = []
    errors: list[str] = []
    for horizon in HORIZONS + OPTIONAL_HORIZONS:
        body = found.get(horizon)
        if body is None:
            if horizon not in OPTIONAL_HORIZONS:
                errors.append(f"{ROADMAP}: missing section '## {horizon}'")
            continue
        rows = [(number, line) for number, line in body if line.startswith("|")]
        if not rows or tuple(cells(rows[0][1])) != COLUMNS:
            errors.append(f"{ROADMAP}: '## {horizon}' must start with the table | {' | '.join(COLUMNS)} |")
            continue
        for number, line in rows[2:]:
            where = f"{ROADMAP}:{number}"
            row = cells(line)
            if len(row) != len(COLUMNS):
                errors.append(f"{where}: expected {len(COLUMNS)} columns, found {len(row)}")
                continue
            item_id, text, fr, after, state, issue, notes = row
            if not ITEM_ID.fullmatch(item_id):
                errors.append(f"{where}: ID {item_id!r} must be E<n>, US-<nn> or T-<nn>")
            frs = id_list(fr)
            for value in frs:
                if not FR_ID.fullmatch(value):
                    errors.append(f"{where}: FR {value!r} must be FR-NN (comma-separated, or –)")
            if state not in STATES:
                errors.append(f"{where}: state {state!r} must be one of {', '.join(STATES)}")
            if issue not in NONE and not ISSUE.fullmatch(issue):
                errors.append(f"{where}: Issue {issue!r} must be #<number> or –")
            number_of_issue = int(issue[1:]) if ISSUE.fullmatch(issue) else None
            items.append(Item(number, item_id, tuple(frs), tuple(id_list(after)), state, "" if notes in NONE else notes,
                              number_of_issue, horizon, "" if text in NONE else text))
    return items, errors


def find_cycle(items: dict[str, Item]) -> list[str] | None:
    state: dict[str, int] = {}  # 1 = visiting, 2 = done

    def visit(node: str, path: list[str]) -> list[str] | None:
        state[node] = 1
        for nxt in items[node].after:
            if nxt not in items:
                continue
            if state.get(nxt) == 1:
                return path[path.index(nxt):] + [nxt] if nxt in path else [node, nxt]
            if state.get(nxt) is None:
                found = visit(nxt, path + [nxt])
                if found:
                    return found
        state[node] = 2
        return None

    for node in items:
        if state.get(node) is None:
            found = visit(node, [node])
            if found:
                return found
    return None


def check_items(items: list[Item], stages: tuple[str, ...]) -> list[str]:
    errors: list[str] = []
    by_id: dict[str, Item] = {}
    for item in items:
        if item.id in by_id:
            errors.append(f"{ROADMAP}:{item.line}: ID {item.id} repeats (first on line {by_id[item.id].line})")
        else:
            by_id[item.id] = item
    for item in items:
        where = f"{ROADMAP}:{item.line}"
        for dep in item.after:
            if dep not in by_id:
                errors.append(f"{where}: After names unknown ID {dep!r}")
            elif item.state == "ready" and by_id[dep].state != "done":
                errors.append(f"{where}: {item.id} is ready but {dep} is {by_id[dep].state}, not done")
        if item.state == "needs-clarification":
            match = DECIDE_AT.search(item.notes)
            if not match or match.group(1) not in stages:
                errors.append(f"{where}: needs-clarification needs 'decide-at: <stage>' ({', '.join(stages)}) in Notes")
        if item.horizon == "Done" and item.state not in ("done", "dropped"):
            errors.append(f"{where}: Done holds only done or dropped items; {item.id} is {item.state}")
        if item.state in ("deferred", "dropped") and not item.notes:
            reason = "the return condition" if item.state == "deferred" else "the reason and the change request"
            errors.append(f"{where}: {item.state} needs {reason} in Notes")
    cycle = find_cycle(by_id)
    if cycle:
        errors.append(f"{ROADMAP}: After links form a cycle: {' -> '.join(cycle)}")
    return errors


def is_epic(item: Item) -> bool:
    return bool(EPIC_ID.fullmatch(item.id))


def current_epic(items: list[Item]) -> Item | None:
    """Now's epic row (the current epic, ADR-0040), or None when Now has none or several."""
    epics = [item for item in items if item.horizon == "Now" and is_epic(item)]
    return epics[0] if len(epics) == 1 else None


def check_epic(items: list[Item]) -> list[str]:
    now = [item for item in items if item.horizon == "Now"]
    epics = [item for item in now if is_epic(item)]
    work = [item for item in now if not is_epic(item)]
    if not work:
        return []
    if len(epics) != 1:
        found = ", ".join(epic.id for epic in epics) or "none"
        return [f"{ROADMAP}: Now holds user stories or tasks, so it needs exactly one epic row "
                f"(the current epic, ADR-0040); found {found}"]
    epic = epics[0]
    counted = [item for item in work if item.state not in ("dropped", "deferred")]
    started = [item for item in counted if item.state in ("in-progress", "done")]
    unfinished = [item for item in counted if item.state != "done"]
    where = f"{ROADMAP}:{epic.line}"
    if epic.state == "dropped":  # withdrawn (ADR-0082): finished items stay done, the unfinished ones drop with it
        if unfinished:
            return [f"{where}: epic {epic.id} is dropped but {unfinished[0].id} is {unfinished[0].state}; "
                    "drop it too or finish it (ADR-0082)"]
        return []
    if epic.state == "done" and unfinished:
        return [f"{where}: epic {epic.id} is done but {unfinished[0].id} is {unfinished[0].state}"]
    if counted and not unfinished and epic.state != "done":
        return [f"{where}: epic {epic.id} is {epic.state} but every item is done; make it done"]
    if started and unfinished and epic.state != "in-progress":
        return [f"{where}: epic {epic.id} is {epic.state} but {started[0].id} is {started[0].state}; "
                "make it in-progress"]
    return []


def requirement_rows(root: Path) -> dict[str, str]:
    """FR and NFR ID -> status (the last cell) of `docs/requirements/requirements.md`, in register order.

    Read by `check_doc_ids.register_rows`, the one parser of the register's rows (core #338): CI
    `Document IDs`, CI `Roadmap` and the router (`scripts/factory_status.py`) cannot drift apart.
    """
    return {ident: status for _, ident, status in doc_ids.register_rows(root)}


def register(root: Path) -> dict[str, str]:
    """FR ID -> status of `docs/requirements/requirements.md` (the FR rows of `requirement_rows`)."""
    return {ident: status for ident, status in requirement_rows(root).items() if ident.startswith("FR-")}


def check_requirements(items: list[Item], rows: dict[str, str]) -> list[str]:
    errors: list[str] = []
    cited: set[str] = set()
    for item in items:
        for fr in item.fr:
            cited.add(fr)
            if fr not in rows:
                errors.append(f"{ROADMAP}:{item.line}: {fr} is not in {REGISTER}")
            elif rows[fr].startswith("deprecated"):
                errors.append(f"{ROADMAP}:{item.line}: {fr} is {rows[fr]}; cite its replacement")
    for fr, status in rows.items():
        if not status.startswith("deprecated") and fr not in cited:
            errors.append(f"{ROADMAP}: {fr} is in no roadmap item (add it to an item, deferred if it waits)")
    return errors


def has_context(item: Item, root: Path, core: bool) -> bool:
    """Whether the item cites context in the repository: an FR, an existing ADR, or a path under docs/ or specs/."""
    if item.fr:
        return True
    text = f"{item.text} {item.notes}"
    for match in ADR_REF.finditer(text):
        if match.group(1) and not core:
            continue  # `core ADR-NNNN` in a product lives in core's repository
        if any((root / "docs/adr").glob(f"ADR-{match.group(2)}*.md")):
            return True
    for match in REPO_PATH.finditer(text):
        path = match.group(1).split("#", 1)[0].rstrip(".,;:!?'\"")
        parts = Path(path).parts
        if len(parts) > 1 and ".." not in parts and (root / path).exists():
            return True
    return False


def check_ready_context(items: list[Item], root: Path, core: bool) -> list[str]:
    return [f"{ROADMAP}:{item.line}: {item.id} is ready without an issue and cites no context in the repository "
            "(an FR, an existing ADR, or a path under docs/ or specs/); a vault trace or URL is not context – "
            "open an issue that carries it or set the item to planned (ADR-0044)"
            for item in items
            if item.state == "ready" and item.issue is None and not has_context(item, root, core)]


def closing_issues(body: str) -> set[int]:
    """The issue numbers a pull request description closes with GitHub's keywords (`Closes #12`)."""
    return {int(number) for number in CLOSING.findall(body or "")}


def check_pull_request(items: list[Item], head_branch: str | None, body: str | None) -> list[str]:
    """Rule 12: every roadmap item whose issue the pull request closes is `done` in it.

    The branch's own issue, and any other an item names: GitHub closes an issue on `fix #N` anywhere in
    the description (#381 closed #246 with "fix #246's type"), so a closed item never stays behind."""
    parsed = process_rules.parse_branch(head_branch)
    if parsed is None or body is None:
        return []
    own = parsed[1]
    closed = closing_issues(body)
    errors: list[str] = []
    for item in items:
        if item.issue not in closed or item.state == "done":
            continue
        if item.issue == own:
            errors.append(f"{ROADMAP}:{item.line}: {item.id} is {item.state}, but the pull request closes #{own}: set it "
                          f"done in this pull request (Refs #{own} marks partial work; core ADR-0076)")
        else:
            errors.append(f"{ROADMAP}:{item.line}: {item.id} is {item.state}, but the description closes its issue "
                          f"#{item.issue}: set it done, or reword – GitHub closes an issue on 'close', 'fix' or "
                          f"'resolve' followed by #{item.issue} anywhere in the description (core ADR-0076)")
    return errors


def check_statuses(items: list[Item], rows: dict[str, str]) -> list[str]:
    """Rule 13: an accepted requirement whose items have all ended, one of them done, is implemented."""
    citing: dict[str, list[Item]] = {}
    for item in items:
        for fr in item.fr:
            citing.setdefault(fr, []).append(item)
    errors: list[str] = []
    for fr, cited in citing.items():
        status = rows.get(fr)
        if status != "accepted":
            continue
        if all(item.state in ENDED for item in cited) and any(item.state == "done" for item in cited):
            names = ", ".join(f"{item.id} {item.state}" for item in cited)
            errors.append(f"{ROADMAP}: {fr} is {status}, but every item that cites it has ended ({names}): "
                          f"set it implemented with af-requirements (core ADR-0076)")
    return errors


def check(root: Path, head_branch: str | None = None, body: str | None = None) -> list[str] | None:
    """Errors, or None when the repository has no roadmap yet."""
    path = root / ROADMAP
    if not path.is_file():
        return None
    basis, expected = stage_list(root)
    found = sections(path.read_text(encoding="utf-8").splitlines())
    errors, stages = check_stage(found.get("Stage"), expected, basis)
    items, found_errors = parse_items(found)
    errors += found_errors
    errors += check_items(items, stages)
    errors += check_epic(items)
    rows = register(root)
    errors += check_requirements(items, rows)
    errors += check_ready_context(items, root, is_core(root))
    errors += check_pull_request(items, head_branch, body)
    errors += check_statuses(items, rows)
    return errors


def check_closing(root: Path, head_branch: str | None, body: str | None) -> list[str] | None:
    """Rule 12 alone, for the review workflow, which runs again when the description is edited."""
    path = root / ROADMAP
    if not path.is_file():
        return None
    items, _ = parse_items(sections(path.read_text(encoding="utf-8").splitlines()))
    return check_pull_request(items, head_branch, body)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", nargs="?", type=Path, default=Path("."), help="repository root (default: .)")
    parser.add_argument("--head-branch", help=f"the pull request's head branch (rule 12; the description in ${BODY_VARIABLE})")
    parser.add_argument("--only-closing", action="store_true",
                        help="check rule 12 only (the review workflow re-runs it when the description is edited)")
    args = parser.parse_args(argv)
    body = os.environ.get(BODY_VARIABLE) if args.head_branch else None
    errors = (check_closing if args.only_closing else check)(args.root, args.head_branch, body)
    if errors is None:
        print("[ok] Roadmap: no roadmap")
        return 0
    print(f"[{'FAIL' if errors else 'ok'}] Roadmap")
    for error in errors:
        print(f"  - {error}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
