#!/usr/bin/env python3
"""factory dashboard – the dashboard contract `dashboard.json` (FR-33, FR-34, ADR-0062).

Usage: python3 scripts/factory_dashboard.py [--json | --output FILE] [--offline] [--root DIR]
                                            [--mode local|snapshot] [--port N] [--app DIR] [--prices FILE]

Without --json or --output it is `factory dashboard`, the local mode (US-21): a standard-library
server on 127.0.0.1 serves the built application (dashboard/dist, `npm run build` in dashboard/)
and builds `dashboard.json` on every request – the page asks every 5 s while it is visible –
with GitHub read at most once a minute (GitHubCache). It refuses to start when the application
is not built and prints the build command.

Builds one versioned document (schema 2, described by dashboard/dashboard.schema.json) from
what the repository holds and, through `gh`, from GitHub:
- `status`: the state document of scripts/factory_status.py of the same run (FR-60);
- the stage, the roadmap items with their horizons and pull requests, the registers (FR and
  NFR, ADR, CR), the spec directories with their artefacts, tasks and review rounds;
- the merged changes of the integration branch (squash subjects of the merge train) and the
  latest release tag with the changes since it;
- with GitHub: the open pull requests (CI state, review verdict from the `af-review` comment,
  files, Spec Kit artefacts), the open deferred-findings issues and bugs, the repository's URL
  and visibility; without it `github.available` is false with the reason (FR-60);
- the collisions of open pull requests (`conflict`, `union`, `same-item`);
- the knowledge graph: typed nodes and the edges computed from the IDs the documents cite
  (FR-34);
- the delivery metrics (FR-37, ADR-0097; spec 237): a fact record per open or merged pull request
  (times, size, review, tasks, failed CI runs, the usage of its execution record or `Usage:` line)
  and the aggregates of three windows, from git, the files and GitHub (GraphQL, every issue, failed
  runs; the local mode reads these at most every 10 minutes).

Never writes in the repository (`--output` writes the named file only). Deterministic apart from
`generated.at` (`SOURCE_DATE_EPOCH` fixes it). Exit code 0 when the state was read, 2 when DIR is
not a git repository with a profile. Standard library only. `build()` takes a `GitHubCache` so a
caller that rebuilds every few seconds (the local mode of US-21) calls `gh` at most once a
minute.
"""

from __future__ import annotations

import argparse
import fnmatch
import functools
import threading
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "ci"))

import check_doc_ids as doc_rules  # noqa: E402  (the register rows' one splitter and status forms, #574)
import check_review_record as review_rules  # noqa: E402
import check_roadmap as roadmap_rules  # noqa: E402
import check_spec_artifacts as path_rules  # noqa: E402
import execution_record  # noqa: E402  (read-only: the record's own rules, ADR-0096)
import factory_status as status_rules  # noqa: E402
import process_rules  # noqa: E402  (paths from git: core.quotepath=off, #203 E-3)
import review_summary  # noqa: E402

SCHEMA = 2
MODES = ("local", "snapshot")
INTEGRATION = "develop"
ADR_DIR = Path("docs/adr")
CHANGES = Path("docs/requirements/changes.md")
SPECS = Path("specs")
GITATTRIBUTES = Path(".gitattributes")
# release.since: every change since the latest tag up to the data table's client-mode limit
# (UX-TABLE-05), the newest 100 without a tag; release.since_total counts them all (spec 575)
SINCE_LIMIT = 1000
SINCE_LIMIT_UNTAGGED = 100
# The open lists are read one record past their limit: a list is cut only when that record arrives (spec 601)
PR_LIMIT = 100
ISSUE_LIMIT = 200
FILES_LIMIT = 100  # gh pr list gives at most 100 files of a pull request; a larger one is read in full
GITHUB_TTL = 60.0  # seconds (ADR-0062: GitHub data at most every 60 s)
DELIVERY_TTL = 600.0  # the delivery's GitHub reads change slowly (ADR-0097)
GH_TIMEOUT = status_rules.GH_TIMEOUT
# IDs a document can cite; `vault:ADR-…` names the maintainer's design vault, not this repository.
CITED = re.compile(r"(?<![\w:-])(FR-\d{2,}|NFR-\d{2,}|ADR-\d{4}|CR-\d{3,}|E[1-9]\d*|US-\d{2,}|T-\d{2,})(?![\w-])")
# Roadmap item IDs are local and short: ADRs and specs also use them for other things (the
# aesthetic rules E1–E10, a pilot product's US-05), so only the plan's own documents cite items.
ITEM_ID = re.compile(r"^(E[1-9]\d*|US-\d{2,}|T-\d{2,})$")
SUBJECT = re.compile(r"^(?P<type>[a-z]+)(?:\([^)]*\))?!?: #(?P<issue>[1-9]\d*)\b.*?(?: \(#(?P<pr>[1-9]\d*)\))?$")
MERGED_PR = re.compile(r" \(#([1-9]\d*)\)$")
SPEC_DIR = re.compile(r"^specs/([^/]+)/")
SPEC_NUMBER = re.compile(r"^(\d{3,})-")
VERDICT = re.compile(r"verdict \*\*([^*]+)\*\*")
GATE = re.compile(r"\*\*gate ([^*]+)\*\*")
REVIEW_ROUND = re.compile(r"round (\d+) at")
SEVERITIES = ("P0", "P1", "P2", "P3")
ITEM_KINDS = {"E": "epic", "US": "story", "T": "task"}


class GitHubCache:
    """Answers of `gh` kept for `ttl` seconds, by key (the local mode rebuilds every few seconds)."""

    def __init__(self, ttl: float = GITHUB_TTL, clock: Callable[[], float] = time.monotonic) -> None:
        self.ttl, self.clock = ttl, clock
        self.entries: dict[Any, tuple[float, Any]] = {}

    def get(self, key: Any, read: Callable[[], Any], ttl: float | None = None) -> Any:
        now = self.clock()
        found = self.entries.get(key)
        if found and now - found[0] < (self.ttl if ttl is None else ttl):
            return found[1]
        value = read()
        self.entries[key] = (now, value)
        return value


# --- helpers ---------------------------------------------------------------


def git(*args: str) -> str:
    return status_rules.git(*args)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def cited(text: str, items: bool = True) -> set[str]:
    """IDs named in `text`; without roadmap item IDs when `items` is false (ADRs and specs)."""
    return {ident for ident in CITED.findall(text) if items or not ITEM_ID.match(ident)}


def union_patterns() -> list[str]:
    patterns = []
    for line in read(GITATTRIBUTES).splitlines():
        parts = line.split()
        # merge=union and the register driver (core ADR-0073) both merge parallel rows.
        if parts and not parts[0].startswith("#") and {"merge=union", "merge=register"} & set(parts[1:]):
            patterns.append(parts[0])
    return patterns


def is_union(path: str, patterns: list[str]) -> bool:
    for pattern in patterns:
        if "/" in pattern.rstrip("/"):
            if fnmatch.fnmatchcase(path, pattern.lstrip("/")):
                return True
        elif fnmatch.fnmatchcase(path.rsplit("/", 1)[-1], pattern):
            return True
    return False


def remote_url() -> str | None:
    """The web URL of `origin` on GitHub, read without `gh` (links stay usable offline)."""
    found = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True)
    match = re.match(r"^(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([\w.-]+/[\w.-]+?)(?:\.git)?/?$",
                     found.stdout.strip())
    return f"https://github.com/{match.group(1)}" if found.returncode == 0 and match else None


def generated_at() -> str:
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    moment = datetime.fromtimestamp(int(epoch), timezone.utc) if epoch and epoch.isdigit() else datetime.now(timezone.utc)
    return moment.replace(microsecond=0).isoformat().replace("+00:00", "Z")


# --- repository ------------------------------------------------------------


def read_items() -> list[dict]:
    path = roadmap_rules.ROADMAP
    if not path.is_file():
        return []
    found = roadmap_rules.sections(path.read_text(encoding="utf-8").splitlines())
    items, _ = roadmap_rules.parse_items(found)
    titles = {}
    for horizon in roadmap_rules.HORIZONS + roadmap_rules.OPTIONAL_HORIZONS:
        for _, line in found.get(horizon, []):
            row = roadmap_rules.cells(line) if line.startswith("|") else []
            if len(row) == len(roadmap_rules.COLUMNS):
                titles[row[0]] = row[1]
    out = []
    for item in items:
        title = titles.get(item.id, "")
        out.append({
            "after": list(item.after),
            "cites": sorted((cited(f"{title} {item.notes}") | set(item.fr)) - {item.id}),
            "fr": list(item.fr),
            "horizon": item.horizon,
            "id": item.id,
            "issue": item.issue,
            "kind": ITEM_KINDS[item.id.split("-")[0] if "-" in item.id else "E"],
            "notes": item.notes,
            "pull_requests": [],
            "state": item.state,
            "title": title,
        })
    return out


REQ_LEAD = 4  # ID, Requirement, MoSCoW, Phase; then the criterion, then Source and Status (data-model.md of spec 576)
CR_TAIL = 6  # Type, Requirements, Origin, Impact, Issue, Status; after the ID and the Change
ISSUE_REF = re.compile(r"(?<![\w/#])#([1-9]\d*)\b")
REPLACES = re.compile(r"\breplaces $")
WITHDRAWN = re.compile(r"\bwithdrawn:")
# The kinds of a relation in the order they are shown; the first kind of a target wins (spec 576 data-model.md).
REQUIREMENT_KINDS = ("replaced-by", "replaces", "change", "adr", "requirement", "item", "issue", "withdrawn")
ADR_FIELDS = ("supersedes", "superseded-by", "refines")  # frontmatter fields, each a relation kind of its own name


def register_lines(text: str, prefix: str) -> list[list[str]]:
    """The cells of every register row starting `| <prefix>`, split by `check_doc_ids.cells` (unescaped
    `|` only, #574) and unescaped for display."""
    return [[doc_rules.unescape(cell) for cell in doc_rules.cells(line)]
            for line in text.splitlines() if line.startswith(f"| {prefix}")]


def split_row(row: list[str], lead: int, tail: int) -> tuple[list[str], list[str], list[str]]:
    """The leading fields, the middle and the trailing fields of a row (#574): the trailing fields are
    the last cells and the leading ones the first, so a row with a wrong cell count is never shifted;
    a field the row does not reach is empty."""
    tail_cells = row[-tail:] if len(row) > tail else row[1:]
    tail_cells = [""] * (tail - len(tail_cells)) + tail_cells
    room = max(len(row) - tail, 1)
    lead_cells = row[:min(lead, room)]
    return lead_cells + [""] * (lead - len(lead_cells)), row[lead:len(row) - tail], tail_cells


def requirement_status(cell: str) -> tuple[str, str | None]:
    """The status word and the replacing requirement of a Status cell (`check_doc_ids.REQ_STATUS`); a
    cell of no allowed form stays as written (CI `Document IDs` fails it; spec 576 Q7)."""
    match = doc_rules.REQ_STATUS.match(cell)
    return (cell.split(" ", 1)[0], match.group(1)) if match else (cell, None)


def read_requirements() -> list[dict]:
    text = read(roadmap_rules.REGISTER)
    out = []
    for prefix, kind in (("FR-", "FR"), ("NFR-", "NFR")):
        for row in register_lines(text, prefix):
            if len(row) < 2:
                continue
            (ident, title, priority, phase), middle, (source, cell) = split_row(row, REQ_LEAD, 2)
            status, replaced_by = requirement_status(cell)
            out.append({"cites": sorted(cited(" ".join([*middle, source, cell])) - {ident}), "id": ident, "kind": kind,
                        "phase": phase, "priority": priority, "relations": [], "replaced_by": replaced_by,
                        "source": source, "status": status, "title": title})
    return sorted(out, key=lambda r: (r["kind"], r["id"]))


def frontmatter(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    if text.startswith("---\n"):
        for line in text[4:].split("\n---", 1)[0].splitlines():
            key, _, value = line.partition(":")
            values[key.strip()] = value.strip()
    return values


def read_adrs() -> list[dict]:
    out = []
    links: dict[str, dict[str, list[str]]] = {}
    for path in sorted(ADR_DIR.glob("ADR-[0-9][0-9][0-9][0-9]-*.md")):
        text = path.read_text(encoding="utf-8")
        ident = path.name[:8]
        meta = frontmatter(text)
        heading = next((line[2:].strip() for line in text.splitlines() if line.startswith("# ")), ident)
        title = heading[len(ident):].strip() if heading.startswith(ident) else heading
        links[ident] = {field: [f"ADR-{n}" for n in doc_rules.adr_refs(meta.get(field, ""))[0]]
                        for field in ADR_FIELDS}
        out.append({"cites": sorted(cited(text, items=False) - {ident}), "date": meta.get("date") or None, "id": ident,
                    "path": path.as_posix(), "relations": [], "status": meta.get("status") or None, "title": title})
    refined_by: dict[str, set[str]] = {ident: set() for ident in links}
    for ident, fields in links.items():
        for target in fields["refines"]:
            if target in refined_by and target != ident:
                refined_by[target].add(ident)
    for row in out:
        relations = [(field, target) for field in ADR_FIELDS for target in sorted(set(links[row["id"]][field]))]
        relations += [("refined-by", target) for target in sorted(refined_by[row["id"]])]
        row["relations"] = [{"kind": kind, "target": target} for kind, target in relations
                            if target in links and target != row["id"]]
    return out


def read_changes() -> list[dict]:
    out = []
    for row in register_lines(read(CHANGES), "CR-"):
        if len(row) < 2:
            continue
        # The Change is the free text between the ID and the last six cells (#574).
        (ident,), middle, (kind, requirements, origin, impact, issue, status) = split_row(row, 1, CR_TAIL)
        change = "|".join(middle)
        match = re.search(r"#([1-9]\d*)", issue)
        out.append({"cites": sorted(cited(" ".join([change, kind, requirements, origin, impact, issue])) - {ident}), "id": ident,
                    "issue": int(match.group(1)) if match else None, "relations": [],
                    "requirements": sorted(set(re.findall(r"N?FR-\d{2,}", requirements))), "status": status,
                    "title": change, "type": kind})
    return out


def link_registers(doc: dict) -> None:
    """The relations of the requirements and the change requests (spec 576 data-model.md): from a
    requirement's status and Source, only to targets that exist (a requirement or CR row, an ADR file, a
    roadmap item), one per target, in the order of REQUIREMENT_KINDS; a change request's requirements
    and issue. The ADRs' own relations come from `read_adrs`."""
    requirements = {row["id"] for row in doc["requirements"]}
    changes = {row["id"] for row in doc["changes"]}
    adrs = {row["id"] for row in doc["adrs"]}
    items = {item["id"] for item in doc["items"]}

    def kind_of(ident: str) -> str | None:
        if ident in requirements:
            return "requirement"
        if ident in changes:
            return "change"
        if ident in adrs:
            return "adr"
        return "item" if ident in items else None

    for row in doc["requirements"]:
        found: dict[str | None, str] = {}

        def add(kind: str, target: str | None) -> None:
            if target == row["id"]:
                return
            if target not in found or REQUIREMENT_KINDS.index(kind) < REQUIREMENT_KINDS.index(found[target]):
                found[target] = kind

        if row["replaced_by"] in requirements:
            add("replaced-by", row["replaced_by"])
        source = row["source"]
        for match in CITED.finditer(source):
            kind = kind_of(match.group(1))
            if kind:
                add("replaces" if kind == "requirement" and REPLACES.search(source[:match.start()]) else kind,
                    match.group(1))
        for match in ISSUE_REF.finditer(source):
            add("issue", f"#{match.group(1)}")
        if WITHDRAWN.search(source):
            add("withdrawn", None)
        order = {target: index for index, target in enumerate(found)}
        row["relations"] = [{"kind": kind, "target": target} for target, kind in
                            sorted(found.items(), key=lambda pair: (REQUIREMENT_KINDS.index(pair[1]), order[pair[0]]))]
    for row in doc["changes"]:
        row["relations"] = [{"kind": "requirement", "target": ident} for ident in row["requirements"] if ident in requirements]
        if row["issue"]:
            row["relations"].append({"kind": "issue", "target": f"#{row['issue']}"})


def round_line(found: "review_rules.Round", name: str) -> str | None:
    """The text after `<name>:` in a round, verbatim and stripped; None when the line is missing or empty."""
    return found.lines.get(name, "").removeprefix(f"{name}:").strip() or None


def round_kind(found: "review_rules.Round") -> tuple[str | None, str | None]:
    """(kind, reason) of a round by the gate's own rule (ADR-0071): (None, None) for a review round,
    ("ci" | "base merge", <the sentence>) for a technical round, ("technical", None) for a `Kind:` line
    whose form the gate rejects (spec 565)."""
    if not found.technical:
        return None, None
    line = found.lines["Kind"]
    match = review_rules.KIND.match(line)
    if not match:
        return "technical", None
    # KIND checked the form `Kind: technical – <kind>: <sentence>`; the kind has no colon, so the sentence follows the second
    return match.group(1), line.split(":", 2)[2].strip()


def review_rounds(text: str) -> list[dict]:
    dates = [m.group(2) for m in map(review_rules.ROUND.match, text.splitlines()) if m]
    found_rounds = review_rules.rounds(text)
    out = []
    for found, date, (reviews, _) in zip(found_rounds, dates, review_rules.counts(found_rounds)):
        counts = {severity: 0 for severity in SEVERITIES}
        table = review_rules.findings_table(found.body)
        if table and review_rules.columns(table[0]):
            column = review_rules.columns(table[0])[0]
            for cells in table[1]:
                if len(cells) > column and cells[column] in counts:
                    counts[cells[column]] += 1
        kind, reason = round_kind(found)
        # review numbers review rounds apart from technical ones, as the gate and Delivery count (ADR-0071, #564)
        out.append({"axes": sorted(review_rules.axes_of(found.lines.get("Axes"))), "date": date,
                    "escalated": round_line(found, "Escalated"), "findings": counts, "kind": kind, "number": found.number,
                    "reason": reason, "review": None if found.technical else reviews, "scope": round_line(found, "Scope"),
                    "sha": found.sha, "verdict": round_line(found, "Verdict")})
    return out


def read_specs() -> list[dict]:
    out = []
    if not SPECS.is_dir():
        return out
    for directory in sorted(p for p in SPECS.iterdir() if p.is_dir() and not p.name.startswith(".")):
        spec, plan = read(directory / "spec.md"), read(directory / "plan.md")
        heading = next((line[2:].strip() for line in spec.splitlines() if line.startswith("# ")), directory.name)
        marks = [m.group(1) for m in map(status_rules.TASK.match, read(directory / "tasks.md").splitlines()) if m]
        number = SPEC_NUMBER.match(directory.name)
        review = directory / "review.md"
        out.append({
            "artefacts": {name: (directory / f"{name}.md").is_file() for name in ("spec", "plan", "tasks", "review")},
            "cites": sorted(cited(f"{spec}\n{plan}", items=False)),
            "directory": directory.name,
            "issue": int(number.group(1)) if number else None,
            "pull_request": None,
            "review": review_rounds(review.read_text(encoding="utf-8")) if review.is_file() else [],
            "tasks": {"done": sum(1 for mark in marks if mark in "xX"), "total": len(marks)},
            "title": heading.split(":", 1)[1].strip() if heading.startswith("Feature Specification:") else heading,
        })
    return out


def history(ref: str) -> list[dict]:
    """Commits of `ref`, newest first: SHA, date, subject and the paths each added or changed."""
    # not git(): str.strip() treats the separators \x1e and \x1f as whitespace
    # paths as written (core.quotepath=off, UTF-8); a name git still quotes fails closed (#203 E-3)
    log = process_rules.git_text("log", "--no-renames", "--name-status", "--format=%x1e%H%x1f%cI%x1f%s", ref)
    out = []
    for record in log.split("\x1e")[1:]:
        head, _, body = record.partition("\n")
        sha, date, subject = head.split("\x1f", 2)
        changes = [(s, process_rules.plain_path(p))
                   for s, p in (line.split("\t", 1) for line in body.splitlines() if "\t" in line)]
        out.append({"added": [p for s, p in changes if s == "A"], "date": date, "paths": sorted({p for _, p in changes}),
                    "sha": sha, "subject": subject})
    return out


def integration_ref() -> str:
    return status_rules.base_ref(INTEGRATION) or "HEAD"


def read_history() -> tuple[list[dict], dict, dict[str, int]]:
    """(merged changes, release, spec directory → pull request that added it) of the integration branch."""
    ref = integration_ref()
    if not status_rules.git_ok("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"):
        return [], {"latest": None, "since": [], "since_total": 0}, {}
    commits = history(ref)
    # the newest release tag, wherever it is (the release merges develop into main and tags main,
    # ADR-0060); the changes since it are the integration branch's commits the tag does not contain
    tags = [t for t in git("tag", "--sort=-v:refname", "--list", "v*").splitlines() if t]
    latest, released = None, set()
    if tags:
        sha = git("rev-list", "-n", "1", tags[0])
        latest = {"date": git("log", "-1", "--format=%cI", sha), "sha": sha[:7], "tag": tags[0]}
        released = set(git("rev-list", sha).splitlines())
    merged, since, spec_prs, total = [], [], {}, 0
    limit = SINCE_LIMIT if latest else SINCE_LIMIT_UNTAGGED
    for commit in commits:
        match = SUBJECT.match(commit["subject"])
        pr = MERGED_PR.search(commit["subject"])
        entry = {"date": commit["date"], "files": commit["paths"], "issue": int(match.group("issue")) if match else None,
                 "pull_request": int(pr.group(1)) if pr else None, "sha": commit["sha"][:7], "subject": commit["subject"],
                 "type": match.group("type") if match else None}
        if commit["sha"] not in released:
            total += 1
            if len(since) < limit:
                since.append({k: v for k, v in entry.items() if k != "files"})
        if entry["pull_request"] is not None:
            merged.append(entry)
            for path in commit["added"]:
                found = re.match(r"^specs/([^/]+)/spec\.md$", path)
                if found:
                    spec_prs.setdefault(found.group(1), entry["pull_request"])
    return merged, {"latest": latest, "since": since, "since_total": total}, spec_prs


# --- GitHub ----------------------------------------------------------------


def empty_github(reason: str | None) -> dict:
    return {"available": False, "bugs": [], "cut": {"files": [], "issues": False, "pull_requests": False}, "deferred": [],
            "pull_requests": [], "reason": reason, "repository": None, "truncated": False}


def gh(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["gh", *args], capture_output=True, text=True, timeout=GH_TIMEOUT)


def changed_files(pr: dict) -> int | None:
    """GitHub's count of the files a pull request changes, or None when gh gave none."""
    count = pr.get("changedFiles")
    return count if isinstance(count, int) and not isinstance(count, bool) else None


def files_left_out(pr: dict) -> bool:
    """Whether gh pr list gave fewer files than the pull request changes (spec 601)."""
    files = pr.get("files")
    if not isinstance(files, list):
        return False
    count = changed_files(pr)
    return count > len(files) if count is not None else len(files) >= FILES_LIMIT


def read_all_files(name: str, number: int) -> list[dict] | None:
    """Every changed file of a pull request, page by page, or None when GitHub did not give them."""
    try:
        result = gh("api", "--paginate", f"repos/{name}/pulls/{number}/files", "--jq", ".[].filename")
    except subprocess.TimeoutExpired:
        return None
    if result.returncode != 0:
        return None
    return [{"path": line} for line in result.stdout.splitlines() if line]


def read_github(offline: bool) -> dict:
    """Raw GitHub answers (repository, open pull requests, open issues), or the reason they are missing.

    The open lists hold one record past their limit when GitHub has more, so `shape_github` can tell a cut
    list from a full one; a pull request whose files gh left out gets them all, or `filesUnread` (spec 601)."""
    if offline:
        return empty_github("offline")
    try:
        repo = gh("repo", "view", "--json", "url,visibility,nameWithOwner")
        prs = gh("pr", "list", "--state", "open", "--limit", str(PR_LIMIT + 1), "--json",
                 "number,title,url,author,headRefName,isDraft,createdAt,updatedAt,statusCheckRollup,files,changedFiles,"
                 "comments,body")
        issues = gh("issue", "list", "--state", "open", "--limit", str(ISSUE_LIMIT + 1), "--json", "number,title,url,issueType")
        if issues.returncode != 0:  # a gh without issue types
            issues = gh("issue", "list", "--state", "open", "--limit", str(ISSUE_LIMIT + 1), "--json", "number,title,url")
        for result in (repo, prs, issues):
            if result.returncode != 0:
                return empty_github(status_rules.first_line(result.stderr) or f"gh exited with {result.returncode}")
        found = empty_github(None)
        found.update({"available": True, "issues": json.loads(issues.stdout or "[]"),
                      "prs": json.loads(prs.stdout or "[]"), "repository": json.loads(repo.stdout or "{}")})
        name = found["repository"].get("nameWithOwner") if isinstance(found["repository"], dict) else None
        if isinstance(found["prs"], list) and name:
            for pr in found["prs"][:PR_LIMIT]:
                if isinstance(pr, dict) and isinstance(pr.get("number"), int) and files_left_out(pr):
                    files = read_all_files(name, pr["number"])
                    if files is None:
                        pr["filesUnread"] = True
                    else:
                        pr["files"] = files
        return found
    except FileNotFoundError:
        return empty_github("gh (GitHub CLI) is not installed")
    except subprocess.TimeoutExpired:
        return empty_github(f"gh did not answer within {GH_TIMEOUT} s")
    except json.JSONDecodeError as error:
        return empty_github(f"unexpected gh output: {error}")


def review_of(comments: list[dict]) -> dict | None:
    bodies = [c.get("body") or "" for c in comments if (c.get("body") or "").startswith(review_summary.MARKER)]
    if not bodies:
        return None
    body = bodies[-1]
    verdict, gate, number = VERDICT.search(body), GATE.search(body), REVIEW_ROUND.search(body)
    return {"gate": gate.group(1).strip() if gate else None, "round": int(number.group(1)) if number else None,
            "verdict": verdict.group(1).strip() if verdict else None}


def lean(files: list[str]) -> bool:
    return bool(files) and all(f.startswith(path_rules.LEAN_PREFIX) or f in path_rules.LEAN_FILES for f in files)


def malformed(raw: dict) -> str | None:
    """Why the raw gh answers do not have the shape the script reads, or None."""
    if not isinstance(raw.get("repository"), dict):
        return "gh repo view did not return an object"
    for name, call in (("prs", "gh pr list"), ("issues", "gh issue list")):
        values = raw.get(name)
        if not isinstance(values, list) or not all(isinstance(v, dict) and isinstance(v.get("number"), int) for v in values):
            return f"{call} did not return a list of objects with a number"
    for pr in raw["prs"]:
        for key in ("files", "comments", "statusCheckRollup"):
            if not isinstance(pr.get(key) or [], list) or not all(isinstance(v, dict) for v in pr.get(key) or []):
                return f"gh pr list: {key} of #{pr['number']} is not a list of objects"
        if not isinstance(pr.get("author") or {}, dict):
            return f"gh pr list: author of #{pr['number']} is not an object"
        if pr.get("changedFiles") is not None and changed_files(pr) is None:
            return f"gh pr list: changedFiles of #{pr['number']} is not an integer"
    return None


def shape_github(raw: dict, items_by_issue: dict[int, str]) -> dict:
    if not raw["available"]:
        return empty_github(raw["reason"])
    problem = malformed(raw)
    if problem:
        return empty_github(f"unexpected gh output: {problem}")
    out = empty_github(None)
    out["available"] = True
    repo = raw["repository"] or {}
    out["repository"] = {"name": repo.get("nameWithOwner"), "url": repo.get("url"),
                         "visibility": (repo.get("visibility") or "").lower() or None}
    prs = []
    cut = out["cut"]
    # A list is cut only when GitHub gave the record past its limit, never when it just fills it (spec 601).
    cut["pull_requests"] = len(raw["prs"]) > PR_LIMIT
    cut["issues"] = len(raw["issues"]) > ISSUE_LIMIT
    for pr in raw["prs"][:PR_LIMIT]:
        files = sorted({f.get("path") for f in pr.get("files") or [] if f.get("path")})
        match = status_rules.BRANCH.match(pr.get("headRefName") or "")
        issue = int(match.group(2)) if match else None
        specs = sorted({m.group(1) for m in map(SPEC_DIR.match, files) if m})
        spec = specs[0] if specs else None
        count = changed_files(pr)
        if pr.get("filesUnread") or (count is not None and count > len(files)):
            cut["files"].append(pr["number"])
        prs.append({
            "artefacts": ({name: f"specs/{spec}/{name}.md" in files for name in ("spec", "plan", "tasks", "review")}
                          if spec else None),
            "author": (pr.get("author") or {}).get("login"),
            "branch": pr.get("headRefName"),
            "checks": status_rules.checks(pr.get("statusCheckRollup") or []),
            "created_at": pr.get("createdAt"),
            "draft": bool(pr.get("isDraft")),
            "files": files,
            "issue": issue,
            "item": items_by_issue.get(issue) if issue else None,
            "number": pr["number"],
            "path": "lean" if lean(files) else "full",
            "review": review_of(pr.get("comments") or []),
            "spec": spec,
            "specs": specs,
            "title": pr.get("title") or "",
            "updated_at": pr.get("updatedAt"),
            "url": pr.get("url"),
        })
    out["pull_requests"] = sorted(prs, key=lambda p: p["number"])
    cut["files"].sort()
    out["truncated"] = cut["pull_requests"] or cut["issues"] or bool(cut["files"])
    for issue in raw["issues"][:ISSUE_LIMIT]:
        entry = {"number": issue["number"], "title": issue.get("title") or "", "url": issue.get("url")}
        if entry["title"].startswith(status_rules.DEFERRED_PREFIX):
            out["deferred"].append(entry)
        if status_rules.type_name(issue) == "Bug":
            out["bugs"].append(entry)
    out["deferred"].sort(key=lambda e: e["number"])
    out["bugs"].sort(key=lambda e: e["number"])
    return out


# --- collisions --------------------------------------------------------------


def collisions(prs: list[dict], unions: list[str]) -> list[dict]:
    out = []
    for i, first in enumerate(prs):
        for second in prs[i + 1:]:
            shared = set(first["files"]) & set(second["files"])
            union = {path for path in shared if is_union(path, unions)}
            files, specs = shared - union, set(first["specs"]) & set(second["specs"])
            same = first["issue"] if first["issue"] and first["issue"] == second["issue"] else None
            kind = "conflict" if files or specs else "union" if union else "same-item" if same else None
            if kind:
                out.append({"files": sorted(files), "issue": same, "item": first["item"] if same else None, "kind": kind,
                            "pull_requests": [first["number"], second["number"]], "specs": sorted(specs),
                            "union_files": sorted(union)})
    return out


# --- delivery (FR-37, ADR-0097; spec 237) ---------------------------------------------

DELIVERY_PAGES = 3  # GraphQL pages of 100: the newest 300 pull requests into the integration branch
ISSUES_ALL_LIMIT = 1000
RUNS_LIMIT = 1000
RUN_FAILURES = ("failure", "timed_out", "startup_failure")  # `cancelled` is a superseded run
RUN_RETENTION = 90 * 86400  # seconds GitHub keeps workflow runs
WINDOWS = (("release", None), ("30", 30), ("90", 90))
PASSING = ("pass", "pass with remarks")
FIX_TYPES = ("fix", "hotfix")
# spec 238 contracts/usage-line.md
USAGE_LINE = re.compile(r"^Usage: (unknown \((?P<statuses>[^)]*)\)|(?P<segments>.+))$", re.M)
DUR = r"\d+h\d{2}m|unknown"
USAGE_SEGMENT = re.compile(rf"^(?P<tool>\S+) (?P<models>\S+) (?P<tokens>\d+|unknown) tokens, (?P<requests>\d+|unknown) requests, "
                           rf"active (?P<active>{DUR}), waiting (?P<waiting>{DUR}), unattributed (?P<unattributed>{DUR})$")
PULL_REQUESTS_QUERY = """query($owner: String!, $name: String!, $base: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequests(baseRefName: $base, states: [OPEN, MERGED], first: 100, after: $cursor,
                 orderBy: {field: CREATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes { number createdAt mergedAt headRefName additions deletions changedFiles
              commits(first: 1) { nodes { commit { authoredDate } } } }
    }
  }
}"""


def moment(text: object) -> datetime | None:
    """A git or GitHub time as an aware datetime, or None."""
    if not isinstance(text, str) or not text:
        return None
    try:
        found = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return found if found.tzinfo else None


def utc(text: object) -> str | None:
    """A time as UTC with `Z` and whole seconds, or None."""
    found = moment(text)
    return found.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z") if found else None


def seconds_between(start: object, end: object) -> int | None:
    first, last = moment(start), moment(end)
    return max(0, int((last - first).total_seconds())) if first and last else None


def integer(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def median(values: list[int]) -> int | None:
    """The middle value; of an even sample the floor of the mean of the two middle ones (ADR-0097)."""
    ordered = sorted(values)
    if not ordered:
        return None
    half = len(ordered) // 2
    return ordered[half] if len(ordered) % 2 else (ordered[half - 1] + ordered[half]) // 2


def source(available: bool, reason: str | None, **extra: Any) -> dict:
    return {"available": available, "reason": reason, **extra}


def gh_json(*args: str) -> tuple[Any, str | None]:
    """The JSON answer of `gh <args>`, or (None, the reason)."""
    try:
        result = gh(*args)
    except FileNotFoundError:
        return None, "gh (GitHub CLI) is not installed"
    except subprocess.TimeoutExpired:
        return None, f"gh did not answer within {GH_TIMEOUT} s"
    if result.returncode != 0:
        return None, status_rules.first_line(result.stderr) or f"gh exited with {result.returncode}"
    try:
        return json.loads(result.stdout or "null"), None
    except json.JSONDecodeError as error:
        return None, f"unexpected gh output: {error}"


def read_pull_request_nodes(name: str) -> dict:
    owner, _, repo = name.partition("/")
    nodes: list = []
    cursor = None
    for _ in range(DELIVERY_PAGES):
        args = ["api", "graphql", "-f", f"query={PULL_REQUESTS_QUERY}", "-f", f"owner={owner}", "-f", f"name={repo}",
                "-f", f"base={INTEGRATION}"] + (["-f", f"cursor={cursor}"] if cursor else [])
        answer, reason = gh_json(*args)
        if reason:
            return source(False, reason, truncated=False, nodes=[])
        try:
            if answer.get("errors"):
                return source(False, f"GitHub GraphQL: {answer['errors'][0].get('message')}", truncated=False, nodes=[])
            found = answer["data"]["repository"]["pullRequests"]
            page, info = found["nodes"], found["pageInfo"]
            if not isinstance(page, list) or not all(isinstance(n, dict) and isinstance(n.get("number"), int) for n in page):
                raise TypeError("nodes")
        except (AttributeError, KeyError, TypeError, IndexError):
            return source(False, "unexpected gh output: gh api graphql did not return the pull requests", truncated=False, nodes=[])
        nodes += page
        cursor = info.get("endCursor") if info.get("hasNextPage") else None
        if not cursor:
            return source(True, None, truncated=False, nodes=nodes)
    return source(True, None, truncated=True, nodes=nodes)


def read_all_issues() -> dict:
    answer, reason = gh_json("issue", "list", "--state", "all", "--limit", str(ISSUES_ALL_LIMIT), "--json", "number,createdAt,issueType")
    typed = reason is None
    if reason:  # a gh without issue types: no Bug is known
        answer, reason = gh_json("issue", "list", "--state", "all", "--limit", str(ISSUES_ALL_LIMIT), "--json", "number,createdAt")
    if reason:
        return source(False, reason, typed=False, issues=[])
    if not isinstance(answer, list) or not all(isinstance(i, dict) and isinstance(i.get("number"), int) for i in answer):
        return source(False, "unexpected gh output: gh issue list did not return a list of objects with a number", typed=False, issues=[])
    return source(True, None, typed=typed, issues=answer)


def read_failed_runs() -> dict:
    runs: list = []
    oldest = None
    for status in RUN_FAILURES:
        answer, reason = gh_json("run", "list", "--status", status, "--limit", str(RUNS_LIMIT), "--json", "headBranch,event,createdAt")
        if reason:
            return source(False, reason, oldest=None, runs=[])
        if not isinstance(answer, list) or not all(isinstance(r, dict) for r in answer):
            return source(False, "unexpected gh output: gh run list did not return a list of objects", oldest=None, runs=[])
        runs += answer
        if len(answer) >= RUNS_LIMIT:  # older runs of this status are not listed
            first = min((utc(r.get("createdAt")) for r in answer if utc(r.get("createdAt"))), default=None)
            oldest = max(filter(None, (oldest, first)), default=None)
    return source(True, None, oldest=oldest, runs=runs)


def read_delivery_github(offline: bool, raw: dict) -> dict:
    """GitHub's part of the delivery: the pull requests, every issue and the failed runs, each with its reason."""
    name = (raw.get("repository") or {}).get("nameWithOwner") if raw.get("available") else None
    if offline or not raw.get("available") or not isinstance(name, str) or "/" not in name:
        reason = "offline" if offline else raw.get("reason") or "the repository's name is unknown"
        return {"issues": source(False, reason, typed=False, issues=[]), "pull_requests": source(False, reason, truncated=False, nodes=[]),
                "runs": source(False, reason, oldest=None, runs=[])}
    with ThreadPoolExecutor(max_workers=3) as pool:  # three independent reads, about 10 s together
        issues, prs, runs = pool.submit(read_all_issues), pool.submit(read_pull_request_nodes, name), pool.submit(read_failed_runs)
        return {"issues": issues.result(), "pull_requests": prs.result(), "runs": runs.result()}


SQUASHES: dict[str, dict[str, dict]] = {}  # the history read once per tip (the local mode rebuilds every 5 s)


def read_squashes(ref: str) -> dict[str, dict]:
    """Body and size (numstat) of every commit of `ref`, by short SHA (as `merged[].sha`); kept for its tip."""
    if not status_rules.git_ok("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"):
        return {}
    tip = f"{os.getcwd()}@{git('rev-parse', ref)}"
    if tip in SQUASHES:
        return SQUASHES[tip]
    log = process_rules.git_text("log", "--no-renames", "--numstat", "--format=%x1e%H%x1f%B%x1d", ref)
    out = {}
    for record in log.split("\x1e")[1:]:
        sha, _, rest = record.partition("\x1f")
        body, _, stats = rest.partition("\x1d")
        added = deleted = files = 0
        for line in stats.splitlines():
            parts = line.split("\t")
            if len(parts) == 3:
                files += 1
                added += int(parts[0]) if parts[0].isdigit() else 0  # `-` for a binary file
                deleted += int(parts[1]) if parts[1].isdigit() else 0
        out[sha[:7]] = {"body": body, "size": {"additions": added, "deletions": deleted, "files": files}}
    SQUASHES.clear()
    SQUASHES[tip] = out
    return out


def read_tags() -> list[dict]:
    """The `v*` tags with the date of the commit each names (as `release.latest`)."""
    out = []
    for line in git("for-each-ref", "--format=%(refname:short)%09%(*committerdate:iso-strict)%09%(committerdate:iso-strict)",
                    "refs/tags/v*").splitlines():
        tag, peeled, own = (line.split("\t") + ["", ""])[:3]
        when = utc(peeled or own)
        if tag and when:
            out.append({"date": when, "tag": tag})
    return sorted(out, key=lambda t: t["date"])


# --- agent cost (spec 524, ADR-0106) -----------------------------------------------------------

PRICES = HERE / "model_prices.json"  # managed beside this script in products (spec 524 FR-002)
PRICES_SCHEMA, PRICES_VERSION = "af-model-prices", 1
RATES = ("input", "output", "cache_read", "cache_write_5m", "cache_write_1h")
PRICE_KEYS = {*RATES, "as_of", "source", "long_context"}
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MICRO = 1_000_000  # micro-dollars per dollar
SPLIT = ("cache_write_5m_tokens", "cache_write_1h_tokens")
LINE_COST = "the `Usage:` line has no per-model tokens"


def unknown_cost(reason: str) -> dict:
    return {"as_of": None, "high": None, "low": None, "reason": reason}


def rate(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0


def price_problems(table: object) -> list[str]:
    """What makes a price table unusable (spec 524 data-model.md "Price table"); [] when none."""
    if not isinstance(table, dict):
        return ["not a JSON object"]
    if table.get("schema") != PRICES_SCHEMA or table.get("version") != PRICES_VERSION:
        return [f"schema {table.get('schema')!r} version {table.get('version')!r}, expected {PRICES_SCHEMA!r} version {PRICES_VERSION}"]
    found = [] if table.get("currency") == "USD" else [f"currency {table.get('currency')!r} is not 'USD'"]
    models = table.get("models")
    if not isinstance(models, dict) or not models:
        return found + ["models is not a non-empty object"]
    for name, entry in models.items():
        if not isinstance(entry, dict):
            found.append(f"{name}: not an object")
            continue
        found += [f"{name}: unknown key {key}" for key in sorted(set(entry) - PRICE_KEYS)]
        found += [f"{name}: {key} is not a non-negative number" for key in RATES if not rate(entry.get(key))]
        if not (isinstance(entry.get("as_of"), str) and DAY.match(entry["as_of"])):
            found.append(f"{name}: as_of is not a date YYYY-MM-DD")
        if not (isinstance(entry.get("source"), str) and entry["source"].startswith("https://")):
            found.append(f"{name}: source is not an https URL")
        tier = entry.get("long_context")
        if tier is not None:
            if not isinstance(tier, dict) or set(tier) != {"above_prompt_tokens", *RATES}:
                found.append(f"{name}: long_context needs above_prompt_tokens and the five rates")
            else:
                above = tier["above_prompt_tokens"]
                if not (isinstance(above, int) and not isinstance(above, bool) and above > 0):
                    found.append(f"{name}: long_context.above_prompt_tokens is not a positive integer")
                found += [f"{name}: long_context.{key} is not a non-negative number" for key in RATES if not rate(tier[key])]
    return found


def read_prices(path: Path = PRICES) -> dict:
    """The price table as `{available, reason, as_of, models}`; never raises."""
    if not path.is_file():
        return {"as_of": None, "available": False, "models": {}, "reason": "no price table"}
    try:
        table = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return {"as_of": None, "available": False, "models": {}, "reason": "the price table is invalid: not JSON"}
    found = price_problems(table)
    if found:
        return {"as_of": None, "available": False, "models": {}, "reason": f"the price table is invalid: {found[0]}"}
    return {"as_of": min(entry["as_of"] for entry in table["models"].values()), "available": True,
            "models": table["models"], "reason": None}


def priced(tokens: int, per_million: float) -> int:
    """Micro-dollars of `tokens` at a rate in dollars per million tokens."""
    return round(tokens * per_million)


def model_usage(slot: object) -> dict | None:
    """The `all` usage of one model's `{main, subagent}` slot: subagent apart only where the tool tells it apart."""
    if not isinstance(slot, dict) or not isinstance(slot.get("main"), dict):
        return None
    main, sub = slot["main"], slot.get("subagent")
    if not isinstance(sub, dict) or all(value is None for value in sub.values()):
        return dict(main)
    keys = set(main) | set(sub)
    return {key: (None if main.get(key) is None or sub.get(key) is None else main[key] + sub[key]) for key in keys}


def model_cost(model: str, usage: dict, prices: dict) -> tuple[int, int, str] | str:
    """`(low, high, as_of)` in micro-dollars of one model's usage, or the reason it is unknown."""
    entry = prices["models"].get(model)
    if entry is None:
        return f"no price for model {model}"
    counts = [integer(usage.get(key)) for key in ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")]
    if any(count is None for count in counts):
        return f"tokens unknown for {model}"
    fresh, output, read_tokens, write = counts  # type: ignore[misc]
    five, hour = (integer(usage.get(key)) for key in SPLIT)
    tiers = [entry] + ([entry["long_context"]] if entry.get("long_context") else [])
    ends = []
    for tier in tiers:
        base = priced(fresh, tier["input"]) + priced(output, tier["output"]) + priced(read_tokens, tier["cache_read"])
        if five is not None and hour is not None and five + hour == write:
            writes = [priced(five, tier["cache_write_5m"]) + priced(hour, tier["cache_write_1h"])]
        else:
            writes = [priced(write, tier["cache_write_5m"]), priced(write, tier["cache_write_1h"])]
        ends += [base + amount for amount in writes]
    return min(ends), max(ends), entry["as_of"]


def dollars(micro: int) -> float:
    return round(micro / MICRO, 6)


def cost_of(low: int, high: int, as_of: str | None) -> dict:
    return {"as_of": as_of, "high": dollars(high), "low": dollars(low), "reason": None}


def tool_cost(tool: dict, prices: dict) -> dict:
    """The cost of one tool of an execution record (spec 524 data-model.md "Tool cost computation")."""
    if tool.get("status") != "measured":
        return unknown_cost("not measured")
    if not prices["available"]:
        return unknown_cost(prices["reason"])
    attributed = tool.get("attributed") if isinstance(tool.get("attributed"), dict) else {}
    models = attributed.get("models")
    if not isinstance(models, dict):
        return unknown_cost("no per-model usage")
    low = high = 0
    dates = []
    for model, slot in sorted(models.items()):
        usage = model_usage(slot)
        found = model_cost(str(model), usage, prices) if usage is not None else f"no usage for model {model}"
        if isinstance(found, str):
            return unknown_cost(found)
        low, high = low + found[0], high + found[1]
        dates.append(found[2])
    return cost_of(low, high, min(dates) if dates else None)


def total_cost(tools: list[dict]) -> dict:
    """The pull request's cost: the sum of its measured tools, unknown when any of them is (spec 524 FR-009)."""
    measured = [tool for tool in tools if tool["status"] == "measured"]
    if not measured:
        return unknown_cost("no measured tool")
    for tool in measured:
        if tool["cost"]["reason"]:
            return unknown_cost(f"{tool['tool']}: {tool['cost']['reason']}")
    dates = [tool["cost"]["as_of"] for tool in measured if tool["cost"]["as_of"]]
    return cost_of(sum(round(t["cost"]["low"] * MICRO) for t in measured),
                   sum(round(t["cost"]["high"] * MICRO) for t in measured), min(dates) if dates else None)


def window_cost(merges: list[dict]) -> dict:
    """Total and median cost over a window's merged pull requests with a known cost (spec 524 FR-012)."""
    known = [f["usage"]["cost"] for f in merges if f["usage"]["cost"]["reason"] is None]
    lows = [round(c["low"] * MICRO) for c in known]
    highs = [round(c["high"] * MICRO) for c in known]
    if not known:
        return {"median": None, "n": 0, "reason": None, "total": None, "without": len(merges)}
    return {"median": {"high": dollars(median(highs)), "low": dollars(median(lows))}, "n": len(known),
            "reason": None, "total": {"high": dollars(sum(highs)), "low": dollars(sum(lows))},
            "without": len(merges) - len(known)}


# --- usage and review of one pull request --------------------------------------------------


def no_usage(reason: str) -> dict:
    return {"cost": unknown_cost(reason), "head": None, "measured_at": None, "reason": reason, "source": None, "steps": None,
            "tools": []}


def line_seconds(text: str) -> int | None:
    found = re.fullmatch(r"(\d+)h(\d{2})m", text)
    return int(found.group(1)) * 3600 + int(found.group(2)) * 60 if found else None


def usage_from_line(body: str) -> dict | None:
    """The usage of a `Usage:` line (spec 238 contracts/usage-line.md), or None without a line."""
    found = list(USAGE_LINE.finditer(body or ""))
    if not found:
        return None
    line = found[-1]
    if line.group("statuses") is not None:
        return no_usage(f"Usage: unknown ({line.group('statuses')})")
    tools = []
    for segment in line.group("segments").split("; "):
        part = USAGE_SEGMENT.match(segment)
        if not part:
            return no_usage("the Usage: line does not follow its contract")
        number = lambda key: int(part.group(key)) if part.group(key).isdigit() else None  # noqa: E731
        tools.append({"active_seconds": line_seconds(part.group("active")),
                      "cache_read_tokens": None, "cache_write_tokens": None, "cost": unknown_cost(LINE_COST),
                      "input_tokens": None,
                      "models": [] if part.group("models") == "unknown" else sorted(part.group("models").split(",")),
                      "output_tokens": None, "requests": number("requests"), "status": "measured", "tokens": number("tokens"),
                      "tool": part.group("tool"), "unattributed_seconds": line_seconds(part.group("unattributed")),
                      "waiting_seconds": line_seconds(part.group("waiting"))})
    return {"cost": unknown_cost(LINE_COST), "head": None, "measured_at": None, "reason": None, "source": "line",
            "steps": None, "tools": tools}


def record_tool(tool: dict, prices: dict) -> dict:
    attributed = tool.get("attributed") if isinstance(tool.get("attributed"), dict) else {}
    unattributed = tool.get("unattributed") if isinstance(tool.get("unattributed"), dict) else {}
    usage = execution_record.all_usage(attributed)
    measured = tool.get("status") == "measured"
    models = attributed.get("models")
    later = (0 if not unattributed.get("sessions") else integer(unattributed.get("active_seconds"))) if measured else None
    return {"active_seconds": integer(attributed.get("active_seconds")),
            "cache_read_tokens": integer(usage.get("cache_read_tokens")),
            "cache_write_tokens": integer(usage.get("cache_write_tokens")), "cost": tool_cost(tool, prices),
            "input_tokens": integer(usage.get("input_tokens")),
            "models": sorted(m for m in models if isinstance(m, str)) if isinstance(models, dict) else [],
            "output_tokens": integer(usage.get("output_tokens")),
            "requests": integer(usage.get("requests")), "status": str(tool.get("status")),
            "tokens": execution_record.tokens(usage), "tool": str(tool.get("tool")), "unattributed_seconds": later,
            "waiting_seconds": integer(attributed.get("waiting_seconds"))}


def usage_from_record(path: Path, end: str | None, prices: dict) -> dict | None:
    """The usage of an execution record (ADR-0096), "no data" when it is invalid, None without a file."""
    if not path.is_file():
        return None
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return no_usage("the record is not JSON")
    found = execution_record.problems(record)
    if found:
        return no_usage(f"the record is invalid: {found[0]}")
    steps = record["steps"]
    known = [step["at"] for step in steps]
    timeline = []
    for index, step in enumerate(steps):
        following = next((at for at in known[index + 1:] if at), None)
        timeline.append({"at": step["at"], "seconds": seconds_between(step["at"], following or end) if step["at"] else None,
                         "source": step["source"], "step": step["step"]})
    tools = [record_tool(tool, prices) for tool in record["tools"]]
    return {"cost": total_cost(tools), "head": record["head"][:7], "measured_at": record["measured_at"], "reason": None,
            "source": "record", "steps": timeline, "tools": tools}


def usage_of(spec: str | None, body: str, end: str | None, prices: dict) -> dict:
    """The record of the spec directory, else the `Usage:` line, else "no data" (ADR-0097)."""
    if spec:
        found = usage_from_record(SPECS / spec / execution_record.RECORD, end, prices)
        if found:
            return found
    return usage_from_line(body) or no_usage("no execution record and no Usage: line")


def distinct_findings(text: str) -> dict:
    """P0–P3 of every round of a review record; a `carried:` row repeats an earlier finding."""
    counts = {severity: 0 for severity in SEVERITIES}
    for found in review_rules.rounds(text):
        table = review_rules.findings_table(found.body)
        where = review_rules.columns(table[0]) if table else None
        if not where:
            continue
        severity, status, _ = where
        for cells in table[1]:
            if len(cells) > max(severity, status) and cells[severity] in counts and not review_rules.CARRIED.match(cells[status]):
                counts[cells[severity]] += 1
    return counts


def passing(verdict: object) -> bool:
    return isinstance(verdict, str) and verdict.strip().lower() in PASSING


def review_of_fact(spec: dict | None, body: str, comment: dict | None) -> dict:
    if spec and spec["review"]:
        rounds = spec["review"]
        text = read(SPECS / spec["directory"] / "review.md")
        # last.round counts review rounds only, by the gate's own rule; the headings stay in `rounds` (ADR-0071, #564)
        reviews = review_rules.counts(review_rules.rounds(text))[-1][0]
        return {"findings": distinct_findings(text),
                "first_pass": rounds[0]["number"] == 1 and passing(rounds[0]["verdict"]),
                "last": {"round": reviews, "verdict": rounds[-1]["verdict"]}, "rounds": rounds, "source": "record"}
    lines = review_rules.LEAN_REVIEW.findall(body or "")
    if lines:
        number, _, verdict = lines[-1]
        return {"findings": None, "first_pass": int(number) == 1 and passing(verdict),
                "last": {"round": int(number), "verdict": verdict}, "rounds": [], "source": "line"}
    if comment and comment.get("round"):
        return {"findings": None, "first_pass": comment["round"] == 1 and passing(comment.get("verdict")),
                "last": {"round": comment["round"], "verdict": comment.get("verdict")}, "rounds": [], "source": "comment"}
    return {"findings": None, "first_pass": None, "last": None, "rounds": [], "source": None}


def failed_runs(runs: dict, branch: str | None, merged: str | None, end: str) -> int | None:
    """Failed runs of the pull request's branch before its merge (open: so far), or None when unknown."""
    if not runs["available"] or not branch:
        return None
    if merged and (seconds_between(merged, end) or 0) > RUN_RETENTION:
        return None
    if merged and runs["oldest"] and merged <= runs["oldest"]:
        return None
    limit = moment(merged)
    return sum(1 for run in runs["runs"] if run.get("event") == "pull_request" and run.get("headBranch") == branch
               and (limit is None or (moment(run.get("createdAt")) or limit) < limit))


# --- facts and windows ---------------------------------------------------------------------


def delivery_facts(doc: dict, gh_part: dict, squashes: dict[str, dict], bodies: dict[int, str], prices: dict) -> list[dict]:
    end = doc["generated"]["at"]
    nodes = {node["number"]: node for node in gh_part["pull_requests"]["nodes"]}
    opened = {issue["number"]: utc(issue.get("createdAt")) for issue in gh_part["issues"]["issues"]}
    specs = {spec["directory"]: spec for spec in doc["specs"]}
    spec_of = {spec["pull_request"]: spec["directory"] for spec in doc["specs"] if spec["pull_request"]}
    items = {item["issue"]: item["id"] for item in doc["items"] if item["issue"] and item["kind"] != "epic"}

    def github_times(number: int, issue: int | None) -> tuple[dict | None, dict]:
        node = nodes.get(number)
        first = ((node or {}).get("commits") or {}).get("nodes") or [] if node else []
        return node, {"first_commit": utc(((first[0] if first else {}).get("commit") or {}).get("authoredDate")),
                      "issue_opened": opened.get(issue) if issue else None,
                      "opened": utc((node or {}).get("createdAt"))}

    facts = []
    for change in doc["merged"]:
        number = change["pull_request"]
        squash = squashes.get(change["sha"], {"body": "", "size": None})
        spec = spec_of.get(number)
        node, times = github_times(number, change["issue"])
        merged = utc(change["date"])
        review = review_of_fact(specs.get(spec) if spec else None, squash["body"], None)
        facts.append({
            "failed_runs": failed_runs(gh_part["runs"], (node or {}).get("headRefName"), merged, end),
            "issue": change["issue"], "item": items.get(change["issue"]) if change["issue"] else None,
            "merge_sha": change["sha"], "number": number,
            "path": "full" if spec else "lean" if review["source"] == "line" else None,
            "review": review, "size": squash["size"], "spec": spec, "state": "merged",
            "tasks": specs[spec]["tasks"] if spec else None, "times": {**times, "merged": merged}, "title": change["subject"],
            "type": change["type"], "usage": usage_of(spec, squash["body"], merged, prices),
        })
    for pr in doc["github"]["pull_requests"]:
        node, times = github_times(pr["number"], pr["issue"])
        title = SUBJECT.match(pr["title"])
        spec = specs.get(pr["spec"]) if pr["spec"] else None
        facts.append({
            "failed_runs": failed_runs(gh_part["runs"], pr["branch"], None, end),
            "issue": pr["issue"], "item": pr["item"], "merge_sha": None, "number": pr["number"], "path": pr["path"],
            "review": review_of_fact(None, bodies.get(pr["number"], ""), pr["review"]),
            "size": ({"additions": node["additions"], "deletions": node["deletions"], "files": node["changedFiles"]}
                     if node and all(isinstance(node.get(k), int) for k in ("additions", "deletions", "changedFiles")) else None),
            "spec": pr["spec"], "state": "open", "tasks": spec["tasks"] if spec else None,
            "times": {**times, "merged": None, "opened": times["opened"] or utc(pr["created_at"])}, "title": pr["title"],
            "type": title.group("type") if title else None,
            "usage": usage_of(pr["spec"], bodies.get(pr["number"], ""), None, prices),
        })
    for fact in facts:  # an open record ends its last step at its measurement
        usage = fact["usage"]
        if fact["state"] == "open" and usage["source"] == "record":
            last = next((s for s in reversed(usage["steps"]) if s["at"]), None)
            if last and not any(s["at"] for s in usage["steps"][usage["steps"].index(last) + 1:]):
                last["seconds"] = seconds_between(last["at"], usage["measured_at"])
    return sorted(facts, key=lambda f: f["number"])


def timed(values: list[int | None], reason: str | None) -> dict:
    if reason:
        return {"median": None, "n": None, "reason": reason}
    sample = [v for v in values if v is not None]
    return {"median": median(sample), "n": len(sample), "reason": None}


def delivery_window(ident: str, days: int | None, doc: dict, facts: list[dict], tags: list[dict], gh_part: dict) -> dict:
    end = doc["generated"]["at"]
    latest = doc["release"]["latest"]
    if days is None:
        start = utc(latest["date"]) if latest else None
    else:
        start = utc((moment(end) - timedelta(days=days)).isoformat())
    out: dict[str, Any] = {"end": end, "id": ident, "release": ({"date": utc(latest["date"]), "tag": latest["tag"]}
                                                                if days is None and latest else None),
                           "seconds": seconds_between(start, end), "start": start}
    if start is None:
        reason = "no release tag"
        return {**out, "change_failure": {"bugs": None, "features": None, "reason": reason},
                "cost": {"median": None, "n": None, "reason": reason, "total": None, "without": None},
                "lead_time": timed([], reason),
                "merges": None, "releases": None, "restore": timed([], reason),
                "review": {"findings": None, "first_pass": None, "rounds": None}}
    low, high = moment(start), moment(end)

    def inside(text: object) -> bool:
        when = moment(text)
        return bool(when and low < when <= high)

    merged = [f for f in facts if f["state"] == "merged"]
    merges = [f for f in merged if inside(f["times"]["merged"])]
    prs, issues = gh_part["pull_requests"], gh_part["issues"]
    issue_reason = issues["reason"] if not issues["available"] else None if issues["typed"] else "the issues have no types"
    bugs = [i for i in issues["issues"] if status_rules.type_name(i) == "Bug"] if not issue_reason else []
    restore = []
    for bug in bugs:
        fix = min((f for f in merged if f["type"] in FIX_TYPES and f["issue"] == bug["number"]),
                  key=lambda f: f["times"]["merged"], default=None)
        if fix and inside(fix["times"]["merged"]):
            restore.append(seconds_between(bug.get("createdAt"), fix["times"]["merged"]))
    reviewed = [f for f in merges if f["review"]["last"]]
    counted = [f for f in reviewed if f["review"]["findings"] is not None]
    return {**out,
            "change_failure": {"bugs": None if issue_reason else sum(1 for b in bugs if inside(b.get("createdAt"))),
                               "features": sum(1 for f in merges if f["type"] == "feat"), "reason": issue_reason},
            "cost": window_cost(merges),
            "lead_time": timed([seconds_between(f["times"]["opened"], f["times"]["merged"]) for f in merges],
                               None if prs["available"] else prs["reason"]),
            "merges": len(merges), "releases": sum(1 for t in tags if inside(t["date"])),
            "restore": timed(restore, issue_reason),
            "review": {"findings": {"P0": sum(f["review"]["findings"]["P0"] for f in counted),
                                    "P1": sum(f["review"]["findings"]["P1"] for f in counted), "n": len(counted)},
                       "first_pass": {"n": sum(1 for f in reviewed if f["review"]["first_pass"] is not None),
                                      "passed": sum(1 for f in reviewed if f["review"]["first_pass"])},
                       "rounds": {"n": len(reviewed), "total": sum(f["review"]["last"]["round"] for f in reviewed)}}}


def build_delivery(doc: dict, gh_part: dict, squashes: dict[str, dict], bodies: dict[int, str], tags: list[dict],
                   prices: dict | None = None) -> dict:
    """The `delivery` part of the document (spec 237 data-model.md, ADR-0097; the cost: spec 524, ADR-0106)."""
    prices = prices if prices is not None else read_prices()
    facts = delivery_facts(doc, gh_part, squashes, bodies, prices)
    issues, prs, runs = gh_part["issues"], gh_part["pull_requests"], gh_part["runs"]
    return {"prices": {key: prices[key] for key in ("as_of", "available", "reason")}, "pull_requests": facts,
            "sources": {"issues": source(issues["available"], issues["reason"], typed=issues["typed"]),
                        "pull_requests": source(prs["available"], prs["reason"], truncated=prs["truncated"]),
                        "runs": source(runs["available"], runs["reason"], oldest=runs["oldest"])},
            "windows": [delivery_window(ident, days, doc, facts, tags, gh_part) for ident, days in WINDOWS]}


# --- graph -----------------------------------------------------------------


def node(ident: str, kind: str, label: str, title: str | None, status: str | None,
         path: str | None = None, url: str | None = None) -> dict:
    return {"horizons": [], "id": ident, "label": label, "path": path, "status": status, "title": title,
            "type": kind, "url": url}


def build_graph(doc: dict, unions: list[str]) -> dict:
    url = (doc["repository"]["url"] or "").rstrip("/") or None
    nodes: dict[str, dict] = {}
    edges: set[tuple[str, str, str]] = set()
    cites: dict[str, list[str]] = {}

    def issue_node(number: int, title: str | None = None) -> str:
        key = f"issue:{number}"
        if key not in nodes:
            nodes[key] = node(key, "issue", f"#{number}", title, None, url=f"{url}/issues/{number}" if url else None)
        elif title and not nodes[key]["title"]:
            nodes[key]["title"] = title
        return key

    for row in doc["requirements"]:
        nodes[row["id"]] = node(row["id"], "requirement", row["id"], row["title"], row["status"],
                                roadmap_rules.REGISTER.as_posix())
        cites[row["id"]] = row["cites"]
    for row in doc["changes"]:
        nodes[row["id"]] = node(row["id"], "change", row["id"], row["title"], row["status"], CHANGES.as_posix())
        cites[row["id"]] = row["cites"] + row["requirements"]
        if row["issue"]:
            edges.add((row["id"], issue_node(row["issue"]), "issue"))
    for row in doc["adrs"]:
        nodes[row["id"]] = node(row["id"], "adr", row["id"], row["title"], row["status"], row["path"])
        cites[row["id"]] = row["cites"]
    for item in doc["items"]:
        nodes[item["id"]] = node(item["id"], "item", item["id"], item["title"], item["state"],
                                 roadmap_rules.ROADMAP.as_posix())
        nodes[item["id"]]["horizons"] = [item["horizon"]]
        cites[item["id"]] = item["cites"]
        for after in item["after"]:
            edges.add((item["id"], after, "after"))
        if item["issue"]:
            edges.add((item["id"], issue_node(item["issue"], f"{item['id']} {item['title']}"), "issue"))
    for spec in doc["specs"]:
        key = f"spec:{spec['directory']}"
        status = "merged" if spec["pull_request"] else "open"
        nodes[key] = node(key, "spec", spec["directory"], spec["title"], status, f"{SPECS.as_posix()}/{spec['directory']}")
        cites[key] = spec["cites"]
        if spec["issue"]:
            edges.add((key, issue_node(spec["issue"]), "issue"))
        if spec["pull_request"]:
            edges.add((key, f"pr:{spec['pull_request']}", "pull-request"))
    spec_prs = {spec["pull_request"] for spec in doc["specs"] if spec["pull_request"]}
    represented = {roadmap_rules.ROADMAP.as_posix()} | {row["path"] for row in doc["adrs"]}
    for change in doc["merged"]:
        key = f"pr:{change['pull_request']}"
        nodes[key] = node(key, "pull-request", f"PR #{change['pull_request']}", change["subject"], "merged",
                          url=f"{url}/pull/{change['pull_request']}" if url else None)
        cites[key] = sorted(cited(change["subject"]))
        if change["issue"]:
            edges.add((key, issue_node(change["issue"]), "issue"))
        if change["pull_request"] in spec_prs:
            for path in change["files"]:
                if path.startswith(f"{SPECS.as_posix()}/") or is_union(path, unions) or path in represented:
                    continue
                file_key = f"file:{path}"
                nodes.setdefault(file_key, node(file_key, "file", path.rsplit("/", 1)[-1], path, None, path))
                edges.add((key, file_key, "file"))
    for pr in doc["github"]["pull_requests"]:
        key = f"pr:{pr['number']}"
        nodes[key] = node(key, "pull-request", f"PR #{pr['number']}", pr["title"], "draft" if pr["draft"] else "open",
                          url=pr["url"])
        cites[key] = sorted(cited(pr["title"]))
        if pr["issue"]:
            edges.add((key, issue_node(pr["issue"]), "issue"))
    for issue in doc["github"]["deferred"] + doc["github"]["bugs"]:
        if f"issue:{issue['number']}" in nodes:
            nodes[f"issue:{issue['number']}"]["status"] = "open"
    for source, targets in cites.items():
        for target in targets:
            if target in nodes and target != source:
                edges.add((source, target, "cites"))
    edges = {edge for edge in edges if edge[0] in nodes and edge[1] in nodes}

    # horizons (grilling of #200): items their own; issue, spec and pull request through the issue;
    # FR, NFR, ADR and CR those of the items that cite them directly
    by_issue: dict[str, set[str]] = {}
    for item in doc["items"]:
        if item["issue"]:
            by_issue.setdefault(f"issue:{item['issue']}", set()).add(item["horizon"])
    for key, horizons in by_issue.items():
        nodes[key]["horizons"] = sorted(horizons)
    for source, target, kind in edges:
        if kind == "issue" and target in by_issue and nodes[source]["type"] in ("spec", "pull-request"):
            nodes[source]["horizons"] = sorted(set(nodes[source]["horizons"]) | by_issue[target])
        if kind == "cites" and nodes[source]["type"] == "item" and nodes[target]["type"] in ("requirement", "adr", "change"):
            nodes[target]["horizons"] = sorted(set(nodes[target]["horizons"]) | set(nodes[source]["horizons"]))
    return {"edges": [{"kind": k, "source": s, "target": t} for s, t, k in sorted(edges)],
            "nodes": [nodes[key] for key in sorted(nodes)]}


# --- document --------------------------------------------------------------


def build(offline: bool = False, mode: str = "local", cache: GitHubCache | None = None, prices: Path = PRICES) -> dict:
    """The dashboard document of the repository in the current directory (schema 2)."""
    def cached(key: Any, read_fn: Callable[[], Any], ttl: float | None = None) -> Any:
        return cache.get(key, read_fn, ttl) if cache else read_fn()

    def status_github(branch: dict, off: bool) -> dict:
        return cached(("status", branch["name"], off), lambda: status_rules.read_github(branch, off))

    status = status_rules.collect(offline, github=status_github)
    profile = status["profile"]
    items = read_items()
    merged, release, spec_prs = read_history()
    specs = read_specs()
    for spec in specs:
        spec["pull_request"] = spec_prs.get(spec["directory"])
    items_by_issue = {item["issue"]: item["id"] for item in items
                      if item["issue"] and not roadmap_rules.EPIC_ID.fullmatch(item["id"])}
    raw = cached(("dashboard", offline), lambda: read_github(offline))
    github = shape_github(raw, items_by_issue)
    for item in items:
        if item["issue"]:
            numbers = {c["pull_request"] for c in merged if c["issue"] == item["issue"]}
            numbers |= {p["number"] for p in github["pull_requests"] if p["issue"] == item["issue"]}
            item["pull_requests"] = sorted(numbers)
    repo = github["repository"] or {"url": remote_url()}
    unions = union_patterns()
    _, stages = roadmap_rules.stage_list(Path("."))  # the list CI Roadmap and the router use
    doc = {
        "adrs": read_adrs(),
        "changes": read_changes(),
        "collisions": collisions(github["pull_requests"], unions),
        "generated": {"at": generated_at(), "branch": status["branch"]["name"], "head": status["branch"]["head"],
                      "mode": mode},
        "github": {k: github[k] for k in ("available", "bugs", "cut", "deferred", "pull_requests", "reason", "truncated")},
        "items": items,
        "merged": merged,
        "release": release,
        "repository": {"kind": profile["kind"], "name": repo.get("name") or profile["product"],
                       "url": repo.get("url"), "visibility": repo.get("visibility")},
        "requirements": read_requirements(),
        "schema": SCHEMA,
        "specs": specs,
        "stage": {"current": status["stage"]["current"], "done_when": status["stage"]["done_when"],
                  "gate": status["stage"]["gate"], "reason": status["stage"]["reason"], "stages": list(stages)},
        "status": status,
    }
    link_registers(doc)
    doc["graph"] = build_graph(doc, unions)
    seen = raw if github["available"] else {"available": False, "reason": github["reason"]}
    gh_part = cached(("delivery", offline), lambda: read_delivery_github(offline, seen), DELIVERY_TTL)
    bodies = {pr["number"]: pr["body"] for pr in raw.get("prs") or [] if github["available"] and isinstance(pr.get("body"), str)}
    doc["delivery"] = build_delivery(doc, gh_part, read_squashes(integration_ref()), bodies, read_tags(), read_prices(prices))
    return doc


# --- local mode (`factory dashboard`, US-21) ----------------------------------------

CORE_APP = Path("dashboard") / "dist"  # `npm run build` in dashboard/ (core)
PRODUCT_APP = Path(".factory") / "dashboard"  # the bundle product sync installs from core's Release (US-17, spec 541)


def default_app(repo: Path = HERE.parent) -> Path:
    """The built application: core's `dashboard/dist` when it is built, else a product's installed bundle."""
    for app in (repo / CORE_APP, repo / PRODUCT_APP):
        if (app / "index.html").is_file():
            return app
    return repo / CORE_APP


APP = default_app()
HOST = "127.0.0.1"  # the local mode is for this machine only
PORT = 8765
BUILD_HINT = "npm --prefix dashboard ci && npm --prefix dashboard run build"
SYNC_HINT = "in a product, sync it from a core release that ships the dashboard (docs/runbooks/product-sync.md in ai-factory-core)"


class LocalDashboard:
    """Builds the document for each request of the page; one build at a time (the build reads
    the current directory), GitHub through one cache for the whole session."""

    def __init__(self, offline: bool) -> None:
        self.offline = offline
        self.cache = GitHubCache()
        self.lock = threading.Lock()

    def document(self) -> bytes:
        with self.lock:
            doc = build(self.offline, "local", self.cache)
        return (json.dumps(doc, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


class Handler(SimpleHTTPRequestHandler):
    """The built application from `directory`, and `dashboard.json` fresh on every request."""

    def __init__(self, *args: Any, local: LocalDashboard, **kwargs: Any) -> None:
        self.local = local
        super().__init__(*args, **kwargs)

    def do_GET(self) -> None:  # noqa: N802 (http.server's name)
        # Only this machine's own names: a page elsewhere that rebinds its DNS name to 127.0.0.1
        # must not read the document (local branch state, GitHub data read with the user's gh).
        port = self.server.server_address[1]
        if self.headers.get("Host", "") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            self.send_error(HTTPStatus.FORBIDDEN, "factory dashboard answers only http://127.0.0.1 and http://localhost")
            return
        if self.path.split("?", 1)[0] in ("/dashboard.json", "/./dashboard.json"):
            try:
                body = self.local.document()
            except Exception as error:  # the page shows the failure and retries; the server keeps running
                print(f"factory dashboard: dashboard.json could not be built: {error!r}", file=sys.stderr, flush=True)
                self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR, "dashboard.json could not be built",
                                "The terminal running factory dashboard shows why.")
                return
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def end_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        if not self.path.startswith(("/assets/", "/dashboard.json", "/./dashboard.json")):  # hashed assets; the document is no-store
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 (http.server's signature)
        return  # quiet: the page asks every 5 s


def serve(app: Path, port: int, offline: bool, ready: Callable[[ThreadingHTTPServer], None] | None = None) -> int:
    """`factory dashboard`: serve until interrupted. 2 when the application is not built."""
    if not (app / "index.html").is_file():
        print(f"factory dashboard: the application is not built ({app}/index.html is missing); "
              f"in core run `{BUILD_HINT}` in the repository root, then `python3 scripts/factory_dashboard.py` again; "
              f"{SYNC_HINT}",
              file=sys.stderr)
        return 2
    local = LocalDashboard(offline)
    local.document()  # fail early outside a repository with a profile
    handler = functools.partial(Handler, directory=str(app), local=local)
    try:
        server = ThreadingHTTPServer((HOST, port), handler)
    except OSError as error:
        print(f"factory dashboard: cannot listen on {HOST}:{port}: {error.strerror}; choose another --port", file=sys.stderr)
        return 2
    with server:
        print(f"factory dashboard: http://{HOST}:{server.server_address[1]}/ (Ctrl+C stops it)", flush=True)
        if ready:
            ready(server)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--json", action="store_true", help="print the document (schema 2)")
    target.add_argument("--output", type=Path, help="write the document to this file")
    parser.add_argument("--offline", action="store_true", help="do not call gh")
    parser.add_argument("--root", type=Path, default=Path("."), help="repository root (default: .)")
    parser.add_argument("--mode", choices=MODES, default="local", help="local (default) or snapshot (CI)")
    parser.add_argument("--prices", type=Path, default=PRICES,
                        help="the price table of the agent cost (default: model_prices.json beside this script; spec 524)")
    parser.add_argument("--port", type=int, default=PORT, help=f"local mode: the port on {HOST} (default: {PORT})")
    parser.add_argument("--app", type=Path, default=APP, help="local mode: the built application (default: dashboard/dist, else .factory/dashboard)")
    args = parser.parse_args(argv)
    output = args.output.resolve() if args.output else None
    app = args.app.resolve()
    prices = args.prices.resolve()
    try:
        os.chdir(args.root)
    except OSError as error:
        print(f"factory dashboard: cannot enter {args.root}: {error.strerror}", file=sys.stderr)
        return 2
    try:
        if not args.json and not output:
            return serve(app, args.port, args.offline)
        doc = build(args.offline, args.mode, prices=prices)
    except (status_rules.NotARepository, process_rules.QuotedPath) as error:
        print(f"factory dashboard: {error}", file=sys.stderr)
        return 2
    except FileNotFoundError as error:
        if error.filename != "git":
            raise
        print("factory dashboard: git is not installed", file=sys.stderr)
        return 2
    text = json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)  # dashboard/public/ is not in git (CI snapshot)
        output.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
