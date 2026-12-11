#!/usr/bin/env python3
"""Consistency check: the roadmap and the registers against GitHub (core FR-47, ADR-0076).

Lists every drift between the repository and GitHub, each with its fix:

- `row-behind`: a roadmap row's issue is closed while the row is neither `done` nor `dropped`;
- `issue-open`: a `done` or `dropped` row's issue is open – except, while a release is prepared
  and not tagged (a `CHANGELOG.md` section without its tag `v<version>`), the release Task's row
  (the issue of the commit `chore(release): #<issue> v<version>`) and, when that release raises
  the minor or major version, the epic rows (`release.py prepare` wrote them `done`; `publish`
  closes their issues);
- `no-row`: an open issue of type Task or User Story has no roadmap row; a deferred-findings issue
  (title `Deferred review findings of #…`, core ADR-0054) and the Task of a withdrawal's roadmap pull
  request (title `Record the withdrawal of …`, `scripts/withdraw.py`, core ADR-0082) need none. Without issue types (no
  issue has one) the rule is skipped and the report says so;
- `unparked`: an ADR (frontmatter), an FR or NFR (`docs/requirements/requirements.md`) or a CR
  (`docs/requirements/changes.md`) is `proposed` and no roadmap row that is neither `done` nor
  `dropped` cites its ID: the decision is not parked for later work, so the maintainer accepts or
  rejects it;
- `setting`: the repository does not delete head branches after a merge ("Automatically delete
  head branches");
- `long-body`: the issue of a roadmap row, or a Bug issue that is not an intake issue, open or closed,
  has a body over 30,000 characters: `tracker-sync` mirrors bodies into the Jira descriptions and never
  cuts one, so the ticket keeps its last description until the body is shortened (core ADR-0102,
  spec 523).

It also lists warnings, which block nothing (the exit code, the router's gate `consistency` and the
release read only the drift):

- `stale-claim`: an open issue has been assigned for 5 working days (Monday to Friday, UTC, since the
  latest `assigned` event of a current assignee) with no work branch `<type>/<N>-…` on GitHub and no
  open or merged pull request of the issue (head `<type>/<N>-…` or `Closes/Fixes/Resolves/Refs #N`).
  The assignee is the claim that shows the work as In Progress in Jira (core ADR-0109); an intake issue
  (its assignee is the intake claim), an issue of type Epic and the issue of an `E` row are left out.
  The branches, the pull requests and the issue events are read only when some issue is a candidate;
  when they cannot be read the warning is skipped and the report says so.

Not run on pull requests (a pull request does not fail for drift it did not cause); the router
turns the drift into its gate `consistency` and `scripts/release.py prepare` refuses on it.

Usage: check_consistency.py [--root DIR] [--json]
GitHub through `gh api` (`{owner}/{repo}` from the clone's remote); $CONSISTENCY_TIMEOUT
(seconds, default 20) bounds each call.
Exit code 0 = no drift (warnings allowed), 1 = drift, 2 = GitHub (or git) could not answer. Standard library only; managed in
products, which have no release (and so no release window).
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Sequence

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_doc_ids as doc_ids  # noqa: E402
import check_roadmap as roadmap_rules  # noqa: E402
import process_rules  # noqa: E402
import withdrawal_rules  # noqa: E402  (the pull requests of an issue: head or reference, core ADR-0082)

PREFIX = "Consistency:"
DEFAULT_TIMEOUT = 20
DEFERRED_PREFIX = "Deferred review findings of"  # af-pr's title (core ADR-0041, ADR-0054)
WITHDRAWAL_PREFIX = "Record the withdrawal of"  # scripts/withdraw.py's Task of a roadmap pull request (core ADR-0082)
ROW_TYPES = ("Task", "User Story")
ENDED = roadmap_rules.ENDED
CHANGELOG = Path("CHANGELOG.md")
CHANGELOG_VERSION = re.compile(r"^## \[(\d+)\.(\d+)\.(\d+)\]", re.MULTILINE)
CR_FILE = doc_ids.CHANGES
BODY_MAX = 30000  # characters of an issue body a Jira description mirrors (tracker_sync.BODY_MAX, core ADR-0102)
INTAKE_LABEL = "intake"
ISSUES_JQ = ('.[] | [.number, .state, (.state_reason // ""), (.type.name // ""), (.pull_request != null), .title,'
             f' (.body // "" | length), any(.labels[]?; (.name? // .) == "{INTAKE_LABEL}"),'
             ' [.assignees[]?.login]] | @json')
STALE_DAYS = 5  # working days a claim may stand without a branch or a pull request (core ADR-0109)
PULLS_JQ = '.[] | [.number, .state, (.merged_at != null), .head.ref, (.body // "")] | @json'
ASSIGNED_JQ = '.[] | select(.event == "assigned") | [(.assignee.login // ""), .created_at] | @json'


class Unavailable(Exception):
    """GitHub could not answer; the message names why."""


@dataclass(frozen=True)
class Issue:
    number: int
    open: bool
    reason: str = ""
    type: str = ""
    title: str = ""
    body: int = 0  # the body's length in characters
    intake: bool = False  # it carries the label `intake`
    assignees: tuple[str, ...] = ()  # the logins of its assignees: the claim (core ADR-0109)


@dataclass(frozen=True)
class Drift:
    kind: str
    subject: str
    problem: str
    fix: str

    def line(self) -> str:
        return f"{self.kind} {self.subject}: {self.problem}; fix: {self.fix}"


@dataclass(frozen=True)
class Window:
    """A prepared release that is not tagged yet: its release issue and whether it closes the epic."""
    version: str = ""
    issue: int | None = None
    epics: bool = False


@dataclass(frozen=True)
class Claim:
    """An open issue someone has claimed (core ADR-0109), with the facts `stale-claim` reads."""
    number: int
    assignees: tuple[str, ...]
    since: datetime.date  # the UTC date of the latest `assigned` event of a current assignee
    branch: bool = False  # a work branch <type>/<N>-… exists on GitHub
    pull: bool = False  # an open or merged pull request of the issue exists


@dataclass
class Report:
    drift: list[Drift] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    warnings: list[Drift] = field(default_factory=list)  # reported, never blocking (`stale-claim`)

    def as_json(self) -> dict:
        return {"drift": [asdict(d) for d in self.drift], "skipped": list(self.skipped),
                "warnings": [asdict(w) for w in self.warnings]}


# --- repository facts -----------------------------------------------------------------------

def git(root: Path, *args: str) -> str:
    """The output of a git command; a failure is Unavailable (a silent empty answer would open a release window)."""
    try:
        done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    except FileNotFoundError:
        raise Unavailable("git is not installed") from None
    if done.returncode != 0:
        detail = next((line.strip() for line in done.stderr.splitlines() if line.strip()), "")
        raise Unavailable(f"git {' '.join(args[:2])} failed: {detail or f'exit {done.returncode}'}")
    return done.stdout


def roadmap_items(root: Path) -> list[roadmap_rules.Item]:
    path = root / roadmap_rules.ROADMAP
    if not path.is_file():
        return []
    items, _ = roadmap_rules.parse_items(roadmap_rules.sections(path.read_text(encoding="utf-8").splitlines()))
    return items


def statuses(root: Path) -> dict[str, str]:
    """ID -> status of every ADR, FR, NFR and CR."""
    found = {ident: status for _, ident, status in doc_ids.register_rows(root)}
    adr_dir = root / doc_ids.ADR_DIR
    if adr_dir.is_dir():
        for path in sorted(adr_dir.glob("ADR-*.md")):
            match = doc_ids.ADR_NAME.match(path.name)
            if match:
                found[f"ADR-{match.group(1)}"] = doc_ids.frontmatter(path.read_text(encoding="utf-8")).get("status", "")
    changes = root / CR_FILE
    if changes.is_file():
        for line in changes.read_text(encoding="utf-8").splitlines():
            match = doc_ids.CR_ROW.match(line)
            if match:
                found[match.group(1)] = doc_ids.cells(line)[-1]  # the one splitter of register rows (#574)
    return found


def changelog_versions(text: str) -> list[tuple[int, int, int]]:
    """The versions of the `## [X.Y.Z]` sections of a `CHANGELOG.md`, oldest first."""
    return sorted({tuple(map(int, m)) for m in CHANGELOG_VERSION.findall(text)})


def closes_epic(version: tuple[int, int, int], previous: tuple[int, int, int] | None) -> bool:
    """A minor (or major) release closes the current epic; a patch release does not. The one rule for
    `release.py` (prepare, publish) and the release window below."""
    return previous is None or version[:2] != previous[:2]


def release_issue(root: Path, rev: str, version: str) -> int | None:
    """The release Task's issue: N of the commit `chore(release): #N v<version>` at `rev` or before it."""
    pattern = rf"^chore\(release\): #[0-9]+ v{re.escape(version)}( |$)"
    subjects = git(root, "log", "-E", f"--grep={pattern}", "--format=%s", rev).splitlines()
    match = re.match(r"chore\(release\): #(\d+) ", subjects[0]) if subjects else None
    return int(match.group(1)) if match else None


def release_window(root: Path) -> Window:
    """The release prepared on HEAD and not tagged: the newest `CHANGELOG.md` version without its tag."""
    path = root / CHANGELOG
    if not path.is_file():
        return Window()
    versions = changelog_versions(path.read_text(encoding="utf-8"))
    tags = set(git(root, "tag", "--list", "v*").split())
    untagged = [v for v in versions if f"v{'.'.join(map(str, v))}" not in tags]
    if not untagged:
        return Window()
    version = untagged[-1]
    name = ".".join(map(str, version))
    older = [v for v in versions if v < version]
    return Window(name, release_issue(root, "HEAD", name), closes_epic(version, older[-1] if older else None))


# --- GitHub facts ---------------------------------------------------------------------------

def gh(root: Path, timeout: float, *args: str) -> str:
    try:
        done = subprocess.run(["gh", *args], cwd=root, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise Unavailable("gh (GitHub CLI) is not installed") from None
    except subprocess.TimeoutExpired:
        raise Unavailable(f"gh did not answer within {timeout:g} s") from None
    if done.returncode != 0:
        detail = next((line.strip() for line in done.stderr.splitlines() if line.strip()), "")
        raise Unavailable(f"gh {' '.join(args[:2])} failed: {detail or f'exit {done.returncode}'}")
    return done.stdout


def github_issues(root: Path, timeout: float) -> dict[int, Issue]:
    """Every issue of the repository (pull requests left out), by number."""
    out = gh(root, timeout, "api", "--paginate", "repos/{owner}/{repo}/issues?state=all&per_page=100", "--jq", ISSUES_JQ)
    issues: dict[int, Issue] = {}
    try:
        for line in out.splitlines():
            if not line.strip():
                continue
            number, state, reason, kind, is_pull, title, *rest = json.loads(line)
            if not is_pull:
                assignees = tuple(str(login) for login in rest[2] if login) if len(rest) > 2 and rest[2] else ()
                issues[int(number)] = Issue(int(number), state == "open", reason or "", kind or "", title or "",
                                            int(rest[0]) if rest else 0, bool(rest[1]) if len(rest) > 1 else False,
                                            assignees)
    except (ValueError, TypeError) as error:
        raise Unavailable(f"unexpected gh output: {error}") from None
    return issues


def claim_candidates(items: list[roadmap_rules.Item], issues: dict[int, Issue]) -> dict[int, tuple[str, ...]]:
    """Open, assigned issues whose claim `stale-claim` checks: no intake issue, no Epic, no `E` row's issue."""
    epics = {item.issue for item in items if item.issue is not None and roadmap_rules.is_epic(item)}
    return {number: issue.assignees for number, issue in sorted(issues.items())
            if issue.open and issue.assignees and not issue.intake and issue.type != "Epic" and number not in epics}


def claimed_since(assignees: tuple[str, ...], events: list[tuple[str, str]]) -> datetime.date | None:
    """The UTC date of the latest `assigned` event of a current assignee (`events`: (login, created_at))."""
    times = [created for login, created in events if login in assignees and created]
    return datetime.date.fromisoformat(max(times)[:10]) if times else None


def read_claims(root: Path, timeout: float, candidates: dict[int, tuple[str, ...]]) -> list[Claim]:
    """The branches, the pull requests and the assignment events of the candidates (raises Unavailable)."""
    branches = gh(root, timeout, "api", "--paginate", "repos/{owner}/{repo}/branches?per_page=100", "--jq", ".[].name")
    with_branch = {parsed[1] for name in branches.split() if (parsed := process_rules.parse_branch(name))}
    pulls = []
    try:
        for line in gh(root, timeout, "api", "--paginate", "repos/{owner}/{repo}/pulls?state=all&per_page=100",
                       "--jq", PULLS_JQ).splitlines():
            if line.strip():
                number, state, merged, head, body = json.loads(line)
                if state == "open" or merged:
                    pulls.append({"number": number, "headRefName": head, "body": body})
        claims = []
        for number, assignees in candidates.items():
            out = gh(root, timeout, "api", "--paginate", f"repos/{{owner}}/{{repo}}/issues/{number}/events?per_page=100",
                     "--jq", ASSIGNED_JQ)
            events = [tuple(json.loads(line)) for line in out.splitlines() if line.strip()]
            since = claimed_since(assignees, events)
            if since is not None:
                claims.append(Claim(number, assignees, since, number in with_branch,
                                    bool(withdrawal_rules.pulls_of(number, pulls))))
    except (ValueError, TypeError) as error:
        raise Unavailable(f"unexpected gh output: {error}") from None
    return claims


def working_days(since: datetime.date, today: datetime.date) -> int:
    """Monday-to-Friday dates after `since`, up to and including `today`."""
    days, day = 0, since
    while day < today:
        day += datetime.timedelta(days=1)
        days += day.weekday() < 5
    return days


def deletes_head_branches(root: Path, timeout: float) -> bool | None:
    value = gh(root, timeout, "api", "repos/{owner}/{repo}", "--jq", ".delete_branch_on_merge").strip()
    return {"true": True, "false": False}.get(value)


# --- rules ----------------------------------------------------------------------------------

def cites(item: roadmap_rules.Item, ident: str) -> bool:
    pattern = re.compile(rf"(?<![\w-]){re.escape(ident)}(?![\w-])")
    return ident in item.fr or bool(pattern.search(f"{item.text} {item.notes}"))


def find_drift(items: list[roadmap_rules.Item], issues: dict[int, Issue], status: dict[str, str],
               window: Window = Window(), deletes_branches: bool | None = True, claims: Sequence[Claim] = (),
               today: datetime.date | None = None) -> Report:
    report = Report()
    rows = {item.issue for item in items if item.issue is not None}
    for item in items:
        issue = issues.get(item.issue) if item.issue is not None else None
        if issue is None:
            continue
        if not issue.open and item.state not in ENDED:
            ended = "dropped" if issue.reason == "not_planned" else "done"
            report.drift.append(Drift("row-behind", item.id, f"#{issue.number} is closed but the row is {item.state}",
                                      f"set {item.id} {ended} with af-roadmap"))
        elif issue.open and item.state in ENDED:
            if item.issue == window.issue or (window.epics and window.version and roadmap_rules.is_epic(item)):
                continue  # release.py prepare wrote it; publish closes the issue
            report.drift.append(Drift("issue-open", item.id, f"the row is {item.state} but #{issue.number} is open",
                                      f"close #{issue.number}, or set {item.id} back with af-roadmap"))
    typed = any(issue.type for issue in issues.values())
    if typed:
        for issue in sorted(issues.values(), key=lambda i: i.number):
            if (issue.open and issue.type in ROW_TYPES and issue.number not in rows
                    and not issue.title.startswith((DEFERRED_PREFIX, WITHDRAWAL_PREFIX))):
                report.drift.append(Drift("no-row", f"#{issue.number}", f"the open {issue.type} has no roadmap row",
                                          "add a row with af-roadmap, or close the issue"))
    else:
        report.skipped.append("no-row: no issue has a type, so Tasks and User Stories cannot be told apart")
    live = [item for item in items if item.state not in ENDED]
    for ident in sorted(status, key=lambda i: (i.split("-")[0], int(i.split("-")[1]))):
        if status[ident] == "proposed" and not any(cites(item, ident) for item in live):
            report.drift.append(Drift("unparked", ident, "it is proposed and no open roadmap row cites it",
                                      "the maintainer accepts or rejects it, or the item that will implement it "
                                      "cites it"))
    mirrored = rows | {i.number for i in issues.values() if i.type == "Bug" and not i.intake}
    for number in sorted(mirrored):
        issue = issues.get(number)
        if issue is not None and issue.body > BODY_MAX:
            report.drift.append(Drift("long-body", f"#{number}", f"the body has {issue.body:,} characters, over the "
                                      f"{BODY_MAX:,} a Jira description mirrors; its ticket keeps its last description",
                                      "shorten the body, paraphrasing and linking the source (af-roadmap, af-triage; "
                                      "core ADR-0102)"))
    if deletes_branches is False:
        report.drift.append(Drift("setting", "repository", "head branches are not deleted after a merge",
                                  "turn on 'Automatically delete head branches' in the repository settings"))
    today = today or datetime.datetime.now(datetime.timezone.utc).date()
    for claim in sorted(claims, key=lambda c: c.number):
        days = working_days(claim.since, today)
        if days >= STALE_DAYS and not claim.branch and not claim.pull:
            names = ", ".join(f"@{login}" for login in claim.assignees)
            report.warnings.append(Drift(
                "stale-claim", f"#{claim.number}",
                f"assigned to {names} for {days} working days with no work branch on origin and no pull request",
                f"remove the assignee (gh issue edit {claim.number} --remove-assignee {','.join(claim.assignees)}) "
                "or start the work (core ADR-0109)"))
    return report


def run(root: Path, timeout: float = DEFAULT_TIMEOUT) -> Report:
    """The report for the repository at `root`. Raises Unavailable when GitHub cannot answer."""
    issues = github_issues(root, timeout)
    setting = deletes_head_branches(root, timeout)
    items = roadmap_items(root)
    candidates = claim_candidates(items, issues)
    claims, skipped = [], []
    if candidates:  # the extra reads only when someone holds a claim
        try:
            claims = read_claims(root, timeout, candidates)
        except Unavailable as error:  # a warning only: never makes the whole check unavailable
            skipped.append(f"stale-claim: the claims could not be read: {error}")
    report = find_drift(items, issues, statuses(root), release_window(root), setting, claims)
    report.skipped += skipped
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path("."), help="repository root (default: .)")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    args = parser.parse_args(argv)
    try:
        timeout = float(os.environ.get("CONSISTENCY_TIMEOUT") or DEFAULT_TIMEOUT)
    except ValueError:
        parser.error("CONSISTENCY_TIMEOUT must be a number of seconds")
    try:
        report = run(args.root, timeout)
    except Unavailable as error:
        if args.json:
            print(json.dumps({"available": False, "reason": str(error)}))
        else:
            print(f"[unknown] {PREFIX} the facts could not be read: {error}")
        return 2
    if args.json:
        print(json.dumps({"available": True, **report.as_json()}, indent=2))
    else:
        warned = f", {len(report.warnings)} warning(s)" if report.warnings else ""
        print(f"[{'FAIL' if report.drift else 'ok'}] {PREFIX} {len(report.drift)} drift(s){warned}")
        for drift in report.drift:
            print(f"  - {drift.line()}")
        for warning in report.warnings:
            print(f"  - warning: {warning.line()}")
        for note in report.skipped:
            print(f"  (skipped) {note}")
    return 1 if report.drift else 0


if __name__ == "__main__":
    sys.exit(main())
