#!/usr/bin/env python3
"""Review record check (FR-48, FR-64, ADR-0030, ADR-0041, ADR-0056, ADR-0058, ADR-0071, ADR-0096, ADR-0107; spec 057 FR-014, spec 091, spec 170, spec 188, spec 238, spec 525).

Full path – a pull request into develop that adds a spec directory specs/<name>/ (NFR-10)
must carry specs/<name>/review.md, written by `af-code-review`, in which:

- rounds `## Round <n> – <YYYY-MM-DD> – `<sha>`` are numbered 1..n in order, on distinct SHAs;
- every round has `Axes:`, `Reviewers: <subagent|sequential>, <model>` and a `Verdict:` that
  matches its findings (any P0/P1 row: blocked; only P2/P3: pass with remarks; none: pass);
- a round with `Kind: technical – <ci|base merge>: <sentence>` is technical (ADR-0071): it follows
  a round that is not blocked, a `base merge` round's delta has no commit of the branch other than
  the record, and the third and every later technical round has its own `Escalated:`;
- review rounds (those without `Kind:`) are counted apart: a review round after the third is
  narrow (ADR-0056), and review round 4 and every review round after the fifth have
  `Escalated: <the maintainer's words>` (one escalation covers rounds 4 and 5); a narrow round –
  every technical round too – has `Scope: narrow` and holds no P2 or P3 other than
  `deferred: #<issue>`;
- every finding row has a severity P0..P3 and a status `open`, `fixed in <sha>`,
  `overridden: <reason>`, `carried: R<n>-<m>`, `deferred: #<issue>` (P2/P3 only) or
  `bug: #<issue>: <the maintainer's words>` (P1 only, ADR-0056);
- a round before the last has no open P0/P1; each `carried:` names a row of the next round
  of the same or higher severity; each `fixed in <sha>` names a commit on the branch, after
  that round's SHA, that changes more than the record files (review.md and, beside it, the execution
  record usage.json, ADR-0096);
- the last round has no `fixed in` or `carried:`, no open finding (a P3 is fixed, overridden or
  deferred like a P2, core ADR-0076), and is `blocked`
  only when each of its P0 findings is `overridden` and each P1 `overridden` or `bug:`;
- the last round's SHA is on the branch, followed only by merge commits, commits of the base
  and commits that change nothing but review.md and usage.json of its spec directory; each of those merges has two parents and the tree
  git's own merge of them gives (a resolved conflict or an edit needs a round, ADR-0071);
- the rounds' `Axes:` together hold spec, standards and every axis the changed paths require
  by the file classes of .factory/file-classes.json (contract, data, ui); the last round
  holds those its own delta requires;
- every `GR-<DOM>-NNN` in a round's `Cites` column is a `### GR-…` heading of policies/*/POLICY.md
  at the head, or of .factory/policies.md when policies/ is absent (ADR-0058);
- the Spec Kit step gate (FR-64, ADR-0107, spec 525): specs/<name>/usage.json, the execution record, exists
  and is valid (record_rules.py, versions 1 and 2), and every Spec Kit step (specify, clarify, plan, tasks,
  analyze, implement) is shown invoked by a measured tool's sessions, or review.md has a section
  `## Spec Kit steps` with `- <step>: overridden: <the maintainer's words>`; a step that a measured tool
  cannot show (its steps unknown; none since T-73, spec 495) is a warning, not a failure.

Lean path – a pull request that adds no spec directory: the description, passed in the
environment variable PR_BODY, has a line `Review: round <n> at <sha>, verdict <verdict>`
whose SHA is on the branch and followed only by merge commits and commits of the base, each merge
git's own merge of its two parents (ADR-0071);
`blocked` needs every P0 `overridden: <reason>` and every P1 overridden or `bug:`; a round after
the third needs `Scope: narrow`, and round 4 and every round after the fifth an `Escalated:` line;
a findings table in the description, whatever the verdict, cites only known `GR-` IDs (ADR-0058).

Pull requests into another branch (main) are skipped, as in the spec artefacts check. A sync
pull request from core is skipped when scripts/ci/sync_exemption.py finds it exempt (ADR-0064;
the required job `Core sync` checks its content; product CI puts core's helper at the tag of a
sync head whose merge base runs Core sync, else the merge base's, next to this script, and
without one nothing is exempt; core ADR-0112); any other sync/ head is checked like any other
(core ADR-0042). The skip and the new spec directories are the rules of
scripts/ci/process_rules.py (core ADR-0065).

Usage: check_review_record.py --base REV [--head REV] [--target-branch NAME] [--head-branch NAME]
Exit code 0 = ok, 1 = problems found, 2 = usage or git error. Standard library only.
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
import process_rules  # noqa: E402
import record_rules  # noqa: E402  (the execution record's rules; CI copies it beside this script, ADR-0107)

CHECKED_TARGET = process_rules.INTEGRATION
PREFIX = "Review record:"
RECORD = "review.md"
USAGE = "usage.json"  # the execution record, written at af-pr after the review (ADR-0096)
BODY_VARIABLE = "PR_BODY"
FILE_CLASSES = ".factory/file-classes.json"
ALWAYS = ("spec", "standards")
AXES = ("spec", "standards", "contract", "data", "ui")
CLASS_AXES = ("contract", "data", "ui")  # file classes that select a review axis (ADR-0030, ADR-0037)
VERDICTS = ("pass", "pass with remarks", "blocked")
ROUND = record_rules.ROUND  # the round heading, shared with the execution record's writer
SEVERITY = re.compile(r"^P[0-3]$")
FIXED = re.compile(r"^fixed in `?([0-9a-f]{7,40})`?$")
OVERRIDDEN = re.compile(r"^overridden:(.*)$")
CARRIED = re.compile(r"^carried: (R\d+-\d+)$")
DEFERRED = re.compile(r"^deferred: #([1-9]\d*)$")
BUG = re.compile(r"^bug:(.*)$")
BUG_FORM = re.compile(r"^bug: #([1-9]\d*)(?::\s*(.*))?$")  # the issue, then the maintainer's words (ADR-0056)
REVIEWERS = re.compile(r"^Reviewers: (subagent|sequential), (\S.*)$")
LEAN_REVIEW = re.compile(r"^Review: round ([1-9]\d*) at `?([0-9a-f]{7,40})`?, verdict (pass with remarks|pass|blocked)\s*$", re.M)
SEPARATOR = re.compile(r"^:?-{3,}:?$")
BLOCKING = ("P0", "P1")
NARROW_AFTER = 3  # rounds after the third are narrow (ADR-0056)
ESCALATION_COVERS = 5  # the escalation of round 4 also covers round 5 (ADR-0056)
TECHNICAL_FREE = 2  # technical rounds without an escalation (ADR-0071)
KIND = re.compile(r"^Kind: technical [–-] (ci|base merge): \S")  # a technical round (ADR-0071)
CELL_BORDER = re.compile(r"(?<!\\)\|")  # a pipe not escaped as \| (GFM)
RULE_ID = re.compile(r"\bGR-[A-Z]{2,5}-\d{3}\b")  # the grammar of generator/factory/policies.py (ADR-0058)
RULE_HEADING = re.compile(r"^### (GR-[A-Z]{2,5}-\d{3})\s*$", re.M)
POLICIES = "policies"
POLICY_INDEX = ".factory/policies.md"  # a product's index, written by factory sync


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def succeeds(*args: str) -> bool:
    return subprocess.run(["git", *args], capture_output=True).returncode == 0


def changed_paths(start: str, end: str) -> list[str]:
    return process_rules.git_paths("diff", "--name-only", "--no-renames", start, end)


def new_spec_dirs(merge_base: str, head: str) -> list[str]:
    return sorted(process_rules.new_spec_dirs(changed_paths(merge_base, head), process_rules.existing_spec_dirs(merge_base)))


# --- record parsing ----------------------------------------------------------


@dataclass
class Finding:
    ident: str
    severity: str
    status: str


@dataclass
class Round:
    number: int
    sha: str
    body: list[str]
    lines: dict[str, str] = field(default_factory=dict)  # Axes, Reviewers, Verdict, Escalated, Kind, Scope

    @property
    def technical(self) -> bool:
        """A round with a `Kind:` line counts as technical even when the line is malformed (reported apart)."""
        return "Kind" in self.lines


def rounds(text: str) -> list[Round]:
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if ROUND.match(line)]
    found: list[Round] = []
    for start in starts:
        end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
        match = ROUND.match(lines[start])
        body = lines[start + 1 : end]
        named = {}
        for line in body:
            for name in ("Axes", "Reviewers", "Verdict", "Escalated", "Kind", "Scope"):
                if line.startswith(f"{name}:") and name not in named:
                    named[name] = line
        found.append(Round(int(match.group(1)), match.group(3), body, named))
    return found


def escalation_needed(number: int) -> bool:
    """Review round 4 and every review round after the fifth start with `Escalated:` (ADR-0041, ADR-0056);
    `number` counts review rounds only, not technical ones (ADR-0071)."""
    return number == NARROW_AFTER + 1 or number > ESCALATION_COVERS


def counts(found: list[Round]) -> list[tuple[int, int]]:
    """For each round: (review rounds up to it, technical rounds up to it) (ADR-0071)."""
    review = technical = 0
    out: list[tuple[int, int]] = []
    for r in found:
        if r.technical:
            technical += 1
        else:
            review += 1
        out.append((review, technical))
    return out


def escalation_problem(where: str, number: int, label: str = "round", note: str = "") -> str:
    """`label` is "review round" when technical rounds put the count apart from the heading (ADR-0071)."""
    if number == NARROW_AFTER + 1:
        return f"{where}: {label} {number} needs 'Escalated: <the maintainer's words>' (ADR-0041, ADR-0056){note}"
    return (f"{where}: {label} {number} needs its own 'Escalated: <the maintainer's words>'; one escalation covers "
            f"only rounds 4 and 5 (ADR-0056){note}")


def bug_problem(where: str, name: str, severity: str, status: str) -> str | None:
    """Why a `bug:` status is malformed or misplaced, or None (ADR-0056)."""
    form = BUG_FORM.match(status)
    if form is None:
        return f"{where}: {name}: 'bug:' names no issue; write 'bug: #<issue>: <the maintainer's words>'"
    if not (form.group(2) or "").strip():
        return f"{where}: {name}: 'bug: #{form.group(1)}' has no words after the issue number"
    if severity != "P1":
        return f"{where}: {name}: a bug: status is only for a P1 finding (ADR-0056)"
    return None


def resolved(finding: "Finding") -> bool:
    """A P0/P1 that lets a blocked last round pass: overridden with a reason, or a P1 moved to a Bug."""
    override = OVERRIDDEN.match(finding.status)
    if override:
        return bool(override.group(1).strip())
    return BUG.match(finding.status) is not None and bug_problem("", finding.ident, finding.severity, finding.status) is None


def last_round(text: str) -> tuple[str | None, int | None, list[str]]:
    """(SHA, number, body lines) of the last round; SHA None when the record has no round."""
    found = rounds(text)
    if not found:
        return None, None, []
    return found[-1].sha, found[-1].number, found[-1].body


def findings_table(body: list[str]) -> tuple[list[str], list[list[str]]] | None:
    """(lower-case header, data rows) of the findings table of a round; None without a table."""
    rows = [[cell.strip() for cell in CELL_BORDER.split(line.strip().strip("|"))] for line in body if line.strip().startswith("|")]
    if not rows:
        return None
    data = [cells for cells in rows[1:] if not all(SEPARATOR.match(cell) for cell in cells)]
    return [cell.lower() for cell in rows[0]], data


def columns(header: list[str]) -> tuple[int, int, int | None] | None:
    """Indexes of Severity, Status and ID (None without an ID column); None without Severity or Status."""
    if "severity" not in header or "status" not in header:
        return None
    return header.index("severity"), header.index("status"), header.index("id") if "id" in header else None


def open_blocking(body: list[str]) -> list[str]:
    """IDs (or whole rows without an ID column) of the open P0 and P1 findings of a round."""
    table = findings_table(body)
    found = columns(table[0]) if table else None
    if found is None:
        return []
    header, data = table
    sev, stat, ident = found
    return [cells[ident] if ident is not None else " | ".join(cells) for cells in data
            if len(cells) == len(header) and cells[stat] == "open" and cells[sev] in BLOCKING]


def cited_rules(body: list[str]) -> list[tuple[str, str]]:
    """(finding ID or whole row, GR ID) per `GR-` ID of the Cites column; none without that column."""
    table = findings_table(body)
    if table is None or "cites" not in table[0]:
        return []
    header, data = table
    cites, ident = header.index("cites"), header.index("id") if "id" in header else None
    return [(cells[ident] if ident is not None else " | ".join(cells), rule) for cells in data
            if len(cells) == len(header) for rule in RULE_ID.findall(cells[cites])]


@functools.cache
def known_rules(head: str) -> tuple[str, set[str]] | None:
    """(source, IDs) of the rules at the head: policies/*/POLICY.md, else the product index; None without both."""
    if process_rules.git_paths("ls-tree", "--name-only", head, POLICIES) == [POLICIES]:
        paths = [p for p in process_rules.git_paths("ls-tree", "-r", "--name-only", head, f"{POLICIES}/")
                 if re.fullmatch(rf"{POLICIES}/[^/]+/POLICY\.md", p)]
        return f"{POLICIES}/", {rule for p in paths for rule in RULE_HEADING.findall(git("show", f"{head}:{p}"))}
    if succeeds("cat-file", "-e", f"{head}:{POLICY_INDEX}"):
        return POLICY_INDEX, set(RULE_HEADING.findall(git("show", f"{head}:{POLICY_INDEX}")))
    return None


def cite_problems(where: str, body: list[str], head: str) -> list[str]:
    """Each cited `GR-` ID that no rule at the head defines (ADR-0058); the rules are read only when cited."""
    cited = cited_rules(body)
    if not cited:
        return []
    known = known_rules(head)
    if known is None:
        return [f"{where}: {name}: Cites {rule}, but the head has no policies (policies/ or {POLICY_INDEX}); "
                "run factory sync (ADR-0058)" for name, rule in cited]
    source, rules = known
    return [f"{where}: {name}: Cites {rule}, which no rule of {source} defines (ADR-0058)"
            for name, rule in cited if rule not in rules]


def parse_findings(where: str, body: list[str]) -> tuple[list[Finding], list[str]]:
    """The findings of a round and the problems of its table (shape, severity, status format)."""
    table = findings_table(body)
    if table is None:
        if any(line.strip() == "No findings." for line in body):
            return [], []
        return [], [f"{where}: neither a findings table nor 'No findings.'"]
    header, data = table
    found = columns(header)
    if found is None:
        return [], [f"{where}: the findings table needs the columns Severity and Status"]
    sev, stat, ident = found
    findings: list[Finding] = []
    problems: list[str] = []
    for cells in data:
        if len(cells) != len(header):
            problems.append(f"{where}: row {' | '.join(cells)!r} has {len(cells)} cells, the header {len(header)}")
            continue
        name = cells[ident] if ident is not None else " | ".join(cells)
        severity, status = cells[sev], cells[stat]
        if not SEVERITY.match(severity):
            problems.append(f"{where}: {name}: severity {severity!r} is not P0..P3")
            continue
        override = OVERRIDDEN.match(status)
        if override and not override.group(1).strip():
            problems.append(f"{where}: {name}: override without a reason")
        elif BUG.match(status):
            problem = bug_problem(where, name, severity, status)
            if problem:
                problems.append(problem)
        elif not (status == "open" or override or FIXED.match(status) or CARRIED.match(status) or DEFERRED.match(status)):
            problems.append(f"{where}: {name}: status {status!r} is not open, 'fixed in <sha>', 'overridden: <reason>', "
                            "'carried: R<n>-<m>', 'deferred: #<issue>' or 'bug: #<issue>: <words>'")
        elif DEFERRED.match(status) and severity in BLOCKING:
            problems.append(f"{where}: {name}: a {severity} finding cannot be deferred (only P2 and P3, ADR-0041)")
        findings.append(Finding(name, severity, status))
    return findings, problems


def expected_verdict(findings: list[Finding]) -> str:
    if any(f.severity in BLOCKING for f in findings):
        return "blocked"
    return "pass with remarks" if findings else "pass"


# --- file classes ------------------------------------------------------------


def glob_regex(pattern: str) -> re.Pattern[str]:
    """A file-class glob: `**` crosses directories, `*` and `?` do not."""
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif pattern[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(f"^{out}$")


def file_classes(head: str) -> dict[str, list[re.Pattern[str]]]:
    if not succeeds("cat-file", "-e", f"{head}:{FILE_CLASSES}"):
        return {}
    data = json.loads(git("show", f"{head}:{FILE_CLASSES}"))
    return {name: [glob_regex(g) for g in globs] for name, globs in data.get("classes", {}).items() if name in CLASS_AXES}


def branch_paths(start: str, end: str, base: str) -> list[str]:
    """Files changed by the branch's own commits in start..end: no merges, no commits of the base."""
    found: set[str] = set()
    for commit in git("rev-list", "--no-merges", f"{start}..{end}", "--not", base).split():
        found.update(process_rules.git_paths("diff-tree", "--no-commit-id", "--name-only", "-r", commit))
    return sorted(found)


def required_axes(paths: list[str], classes: dict[str, list[re.Pattern[str]]]) -> set[str]:
    return set(ALWAYS) | {name for name, globs in classes.items() if any(g.match(p) for p in paths for g in globs)}


def axes_of(line: str | None) -> set[str]:
    return {a.strip() for a in line.split(":", 1)[1].split(",") if a.strip()} if line else set()


# --- rules -------------------------------------------------------------------


def record_files(path: str) -> set[str]:
    """The files no round reviews: the review record `path` and the execution record beside it (ADR-0041,
    ADR-0096); none on the lean path (`path` empty)."""
    return {path, str(PurePosixPath(path).with_name(USAGE))} if path else set()


def commits_after(sha: str, head: str, base: str, path: str) -> list[tuple[str, list[str]]]:
    """Non-merge commits after the reviewed SHA, not on the base, that change files other than the record
    files of `path` (review.md and usage.json beside it)."""
    records = record_files(path)
    found: list[tuple[str, list[str]]] = []
    for commit in git("rev-list", "--no-merges", f"{sha}..{head}", "--not", base).split():
        files = process_rules.git_paths("diff-tree", "--no-commit-id", "--name-only", "-r", commit)
        others = [f for f in files if f not in records]
        if others:
            found.append((commit, others))
    return found


REGISTER_DRIVER = "scripts/merge_registers.py"  # in core and, as a managed file, in every product


@functools.cache
def driver_config() -> list[str]:
    """The register merge driver for `merge=register` files, as the merge train and a set-up clone
    use it (core #360): without it git's text merge would see conflicts the driver resolved. The
    driver of the repository checked, not one beside this file: review.yml runs a copy of this
    check from the runner's temporary directory (core spec 554). No work tree or no driver: none."""
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    driver = Path(top.stdout.strip()) / REGISTER_DRIVER if top.returncode == 0 and top.stdout.strip() else None
    if driver is None or not driver.is_file():
        return []
    return ["-c", f"merge.register.driver={sys.executable} '{driver}' %O %A %B %P"]


def resolved_merges(sha: str, head: str, base: str) -> list[tuple[str, str]]:
    """Merge commits after the reviewed SHA, not on the base, whose tree is not git's own merge of their
    parents (with the register driver, core #360): resolved conflicts, edits in the merge commit, or more
    than two parents (ADR-0071)."""
    found: list[tuple[str, str]] = []
    for line in git("rev-list", "--merges", "--parents", f"{sha}..{head}", "--not", base).splitlines():
        commit, *parents = line.split()
        if len(parents) != 2:
            found.append((commit, f"merges {len(parents)} parents"))
            continue
        merged = subprocess.run(["git", *driver_config(), "merge-tree", "--write-tree", *parents], capture_output=True, text=True)
        if merged.returncode == 1:
            found.append((commit, "resolves conflicts"))
        elif merged.returncode != 0:
            found.append((commit, f"cannot be re-merged to verify it (git merge-tree: {merged.stderr.strip() or merged.returncode})"))
        elif merged.stdout.split("\n", 1)[0].strip() != git("rev-parse", f"{commit}^{{tree}}").strip():
            found.append((commit, "changes content beyond git's own merge"))
    return found


def merge_problems(where: str, sha: str, head: str, base: str, fix: str) -> list[str]:
    return [f"{where}: merge {commit[:7]} after the reviewed {sha} {why}; {fix} (ADR-0071)"
            for commit, why in resolved_merges(sha, head, base)]


def fix_problem(where: str, finding: Finding, fix: str, reviewed: str, head: str, path: str) -> str | None:
    if not succeeds("rev-parse", "--verify", "--quiet", f"{fix}^{{commit}}"):
        return f"{where}: {finding.ident}: fixed in {fix}: commit not found"
    if not succeeds("merge-base", "--is-ancestor", fix, head):
        return f"{where}: {finding.ident}: fixed in {fix}: commit is not on the branch"
    if git("rev-parse", fix).strip() == git("rev-parse", reviewed).strip() or not succeeds("merge-base", "--is-ancestor", reviewed, fix):
        return f"{where}: {finding.ident}: fixed in {fix}: commit does not come after the reviewed {reviewed}"
    if len(git("rev-list", "--parents", "-n", "1", fix).split()) > 2:
        return f"{where}: {finding.ident}: fixed in {fix}: a merge commit fixes nothing; name the commit that changes the finding"
    files = process_rules.git_paths("diff-tree", "--no-commit-id", "--name-only", "-r", fix)
    if not [f for f in files if f not in record_files(path)]:
        return f"{where}: {finding.ident}: fixed in {fix}: the commit changes only {', '.join(sorted(files)) or path}, not the finding"
    return None


def technical_problems(where: str, r: Round, previous: Round | None, technical: int, escalated: bool,
                       base: str, path: str) -> list[str]:
    """A technical round (ADR-0071): its form, the round before it, its escalation and a base merge's delta."""
    match = KIND.match(r.lines["Kind"])
    problems = [] if match else [f"{where}: 'Kind:' must read 'Kind: technical – <ci|base merge>: <one sentence>' (ADR-0071)"]
    if previous is None:
        problems.append(f"{where}: a technical round cannot be round 1; it reviews a change after a round (ADR-0071)")
    elif previous.lines.get("Verdict", "").removeprefix("Verdict:").strip() == "blocked":
        problems.append(f"{where}: a technical round cannot follow a blocked round; fixing findings is a review round (ADR-0071)")
    if technical > TECHNICAL_FREE and not escalated:
        problems.append(f"{where}: technical round {technical} needs its own 'Escalated: <the maintainer's words>'; "
                        f"only {TECHNICAL_FREE} technical rounds run without one (ADR-0071)")
    if match and match.group(1) == "base merge" and previous is not None and succeeds("rev-parse", "--verify", "--quiet", f"{previous.sha}^{{commit}}") \
            and succeeds("rev-parse", "--verify", "--quiet", f"{r.sha}^{{commit}}"):
        problems += [f"{where}: a base merge round has commit {commit[:7]} of the branch, which changes {', '.join(others[:5])}; "
                     "review it in a review round or as 'Kind: technical – ci: …' (ADR-0071)"
                     for commit, others in commits_after(previous.sha, r.sha, base, path)]
    return problems


def round_problems(path: str, found: list[Round], base: str, head: str, merge_base: str) -> list[str]:
    problems: list[str] = []
    numbers = [r.number for r in found]
    if numbers != list(range(1, len(found) + 1)):
        problems.append(f"{path}: rounds are numbered {numbers}, expected 1..{len(found)} in order")
    shas = [git("rev-parse", "--verify", "--quiet", f"{r.sha}^{{commit}}").strip() if succeeds("rev-parse", "--verify", "--quiet", f"{r.sha}^{{commit}}") else r.sha for r in found]
    if len(set(shas)) != len(shas):
        problems.append(f"{path}: two rounds review the same SHA; a new round needs a new HEAD")
    parsed: list[list[Finding]] = []
    numbered = counts(found)
    narrow = [r.technical or review > NARROW_AFTER for r, (review, _) in zip(found, numbered)]
    for k, (r, (review, technical)) in enumerate(zip(found, numbered)):
        where = f"{path} round {r.number}"
        findings, table_problems = parse_findings(where, r.body)
        parsed.append(findings)
        problems += table_problems + cite_problems(where, r.body, head)
        if "Axes" not in r.lines:
            problems.append(f"{where}: no 'Axes:' line")
        else:
            named = axes_of(r.lines["Axes"])
            unknown = sorted(named - set(AXES))
            if not named or unknown:
                problems.append(f"{where}: 'Axes:' must list axes of {', '.join(AXES)}"
                                + (f"; unknown: {', '.join(unknown)}" if unknown else "; it is empty"))
        reviewers = r.lines.get("Reviewers")
        if reviewers is None or not REVIEWERS.match(reviewers):
            problems.append(f"{where}: no 'Reviewers: <subagent|sequential>, <model>' line")
        verdict = r.lines.get("Verdict", "").removeprefix("Verdict:").strip()
        if verdict not in VERDICTS:
            problems.append(f"{where}: 'Verdict:' is {verdict!r}, not one of {', '.join(VERDICTS)}")
        elif not table_problems and verdict != expected_verdict(findings):
            problems.append(f"{where}: 'Verdict: {verdict}' does not match its findings ({expected_verdict(findings)})")
        escalated = bool(r.lines.get("Escalated", "").removeprefix("Escalated:").strip())
        if r.technical:
            problems += technical_problems(where, r, found[k - 1] if k else None, technical, escalated, base, path)
        elif escalation_needed(review) and not escalated:
            problems.append(escalation_problem(where, review) if review == r.number else
                            escalation_problem(where, review, "review round", "; technical rounds are not counted (ADR-0071)"))
        if narrow[k]:
            if r.lines.get("Scope", "").removeprefix("Scope:").strip() != "narrow":
                problems.append(f"{where}: a technical round needs 'Scope: narrow' (ADR-0071)" if r.technical else
                                f"{where}: a round after the third needs 'Scope: narrow' (ADR-0056)")
            for f in findings:
                kind = "in a technical round" if r.technical else "after round 3"
                cite = "ADR-0071" if r.technical else "ADR-0056"
                if f.severity == "P2" and not DEFERRED.match(f.status):
                    problems.append(f"{where}: {f.ident}: a P2 finding {kind} must be 'deferred: #<issue>', "
                                    f"not fixed in this pull request ({cite})")
                elif f.severity == "P3" and not DEFERRED.match(f.status):
                    problems.append(f"{where}: {f.ident}: a P3 finding {kind} must be 'deferred: #<issue>', "
                                    f"not fixed in this pull request nor left open ({cite}, core ADR-0076)")
    last = len(found) - 1
    for k, (r, findings) in enumerate(zip(found, parsed)):
        where = f"{path} round {r.number}"
        later = {f.ident: f for f in parsed[k + 1]} if k < last else {}
        for f in findings:
            carried, fixed = CARRIED.match(f.status), FIXED.match(f.status)
            if k < last:
                if f.status == "open" and f.severity in BLOCKING:
                    problems.append(f"{where}: {f.ident}: open {f.severity} in an earlier round; mark it fixed in, overridden or carried")
                if carried:
                    target = later.get(carried.group(1))
                    if target is None:
                        problems.append(f"{where}: {f.ident}: carried to {carried.group(1)}, which round {found[k + 1].number} does not have")
                    elif int(target.severity[1]) > int(f.severity[1]):
                        problems.append(f"{where}: {f.ident}: carried to {target.ident} with the lower severity {target.severity}")
                if fixed:
                    problem = fix_problem(where, f, fixed.group(1), r.sha, head, path)
                    if problem:
                        problems.append(problem)
            else:
                if fixed or carried:
                    problems.append(f"{where}: {f.ident}: '{f.status}' in the last round; a fix after the last round needs a new round")
                elif f.status == "open" and not (f.severity in ("P2", "P3") and narrow[k]):
                    hint = ("fix it and review again, or record the maintainer's override" if f.severity in BLOCKING
                            else "fix it, defer it to an issue (deferred: #<issue>) or record an override; "
                                 "no finding stays open (core ADR-0076)")
                    problems.append(f"{where}: {f.ident}: open {f.severity} finding ({hint})")
    if found and found[-1].lines.get("Verdict", "").removeprefix("Verdict:").strip() == "blocked":
        if not all(resolved(f) for f in parsed[-1] if f.severity in BLOCKING):
            problems.append(f"{path} round {found[-1].number}: the last round is blocked; every P0 in it must be overridden "
                            "and every P1 overridden or moved to a Bug ('bug: #<issue>: <words>', ADR-0056)")
    classes = file_classes(head)
    whole = required_axes(changed_paths(merge_base, head), classes)
    ran = set().union(*(axes_of(r.lines.get("Axes")) for r in found)) if found else set()
    if whole - ran:
        problems.append(f"{path}: no round ran the axes {', '.join(sorted(whole - ran))}, which the changed files require")
    if found and succeeds("rev-parse", "--verify", "--quiet", f"{found[-1].sha}^{{commit}}"):
        start = found[-2].sha if len(found) > 1 and succeeds("rev-parse", "--verify", "--quiet", f"{found[-2].sha}^{{commit}}") else merge_base
        delta = required_axes(branch_paths(start, found[-1].sha, base), classes)
        missing = delta - axes_of(found[-1].lines.get("Axes"))
        if missing:
            problems.append(f"{path} round {found[-1].number}: 'Axes:' misses {', '.join(sorted(missing))}, which its delta requires")
    return problems


def check_dir(directory: str, base: str, head: str, merge_base: str | None = None) -> list[str]:
    path = f"{directory}/{RECORD}"
    if not succeeds("cat-file", "-e", f"{head}:{path}"):
        return [f"{path}: missing; run af-code-review on the branch and commit the round (FR-48)"]
    found = rounds(git("show", f"{head}:{path}"))
    if not found:
        return [f"{path}: no round '## Round <n> – <YYYY-MM-DD> – `<sha>`'"]
    sha, where = found[-1].sha, f"{path} round {found[-1].number}"
    if not succeeds("rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}"):
        return [f"{where}: commit {sha} not found"]
    if not succeeds("merge-base", "--is-ancestor", sha, head):
        return [f"{where}: commit {sha} is not on the branch"]
    merge_base = merge_base or git("merge-base", base, head).strip()
    problems = [
        f"{where}: commit {commit[:7]} after the reviewed {sha} changes {', '.join(others[:5])}; "
        "review the new HEAD (af-code-review) and record a new round"
        for commit, others in commits_after(sha, head, base, path)
    ]
    problems += merge_problems(where, sha, head, base, "review the resolution in a round 'Kind: technical – base merge: …'")
    steps, notes = step_gate(directory, head)
    for note in notes:
        print(note)
    return problems + round_problems(path, found, base, head, merge_base) + steps


def step_gate(directory: str, head: str) -> tuple[list[str], list[str]]:
    """Problems and notes of the Spec Kit step gate (FR-64, ADR-0107, spec 525 contracts/step-gate.md): the
    execution record must exist and show every Spec Kit step invoked, or the maintainer's override names it."""
    usage = f"{directory}/{USAGE}"
    again = "write the execution record again (af-pr step 6, FR-64)"
    if not succeeds("cat-file", "-e", f"{head}:{usage}"):
        return [f"{usage}: missing; write the execution record (af-pr step 6, FR-64)"], []
    try:
        record = json.loads(git("show", f"{head}:{usage}"))
    except ValueError:
        return [f"{usage}: not JSON; {again}"], []
    found = record_rules.problems(record)
    if found:
        return [f"{usage}: {found[0]}; {again}"], []
    review = f"{directory}/{RECORD}"
    overrides, problems = record_rules.step_overrides(review, git("show", f"{head}:{review}"))
    failures, warnings, notes = record_rules.step_report(record, overrides, review)
    return (problems + [f"{usage}: {failure}" for failure in failures],
            [f"::warning title=Review record::{usage}: {warning}" for warning in warnings]
            + [f"{PREFIX} {directory}: {note}" for note in notes])


def check_lean(body: str | None, base: str, head: str) -> list[str]:
    where = "pull request description"
    if body is None:
        return [f"{where}: not given; CI passes it in the environment variable {BODY_VARIABLE} (lean path, ADR-0041)"]
    lines = LEAN_REVIEW.findall(body)
    if not lines:
        return [f"{where}: no line 'Review: round <n> at <sha>, verdict <pass|pass with remarks|blocked>' (lean path, ADR-0041); run af-code-review"]
    number, sha, verdict = lines[-1]
    if not succeeds("rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}"):
        return [f"{where}: reviewed commit {sha} not found"]
    if not succeeds("merge-base", "--is-ancestor", sha, head):
        return [f"{where}: reviewed commit {sha} is not on the branch"]
    problems = [f"{where}: commit {commit[:7]} after the reviewed {sha} changes {', '.join(others[:5])}; review the new HEAD"
                for commit, others in commits_after(sha, head, base, "")]
    problems += merge_problems(where, sha, head, base, "review the new HEAD")
    problems += cite_problems(where, body.splitlines(), head)
    if verdict == "blocked":
        findings, table_problems = parse_findings(where, body.splitlines())
        problems += table_problems
        blocking = [f for f in findings if f.severity in BLOCKING]
        if not blocking:
            problems.append(f"{where}: verdict blocked needs the findings table with every P0 and P1 'overridden: <reason>'")
        problems += [f"{where}: {f.ident}: {f.severity} is not overridden; a blocked lean review passes only with every P0 "
                     "overridden and every P1 overridden or moved to a Bug"
                     for f in blocking if not resolved(f) and not BUG.match(f.status)]
    number = int(number)
    if escalation_needed(number) and not re.search(r"^Escalated:\s*\S", body, re.M):
        problems.append(escalation_problem(where, number))
    if number > NARROW_AFTER and not re.search(r"^Scope: narrow\s*$", body, re.M):
        problems.append(f"{where}: round {number} after the third needs 'Scope: narrow' (ADR-0056)")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", required=True, help="base revision, e.g. origin/develop")
    parser.add_argument("--head", default="HEAD", help="head revision (default HEAD)")
    parser.add_argument("--target-branch", default=CHECKED_TARGET, help="branch the pull request merges into")
    parser.add_argument("--head-branch", default="", help="pull request branch")
    args = parser.parse_args(argv)

    try:
        reason = process_rules.skip_reason(args.base, args.head, args.target_branch, args.head_branch)
        if reason:
            print(f"{PREFIX} skipped ({reason})")
            return 0
        merge_base = git("merge-base", args.base, args.head).strip()
        directories = new_spec_dirs(merge_base, args.head)
        if directories:
            problems = [problem for directory in directories for problem in check_dir(directory, args.base, args.head, merge_base)]
        else:
            problems = check_lean(os.environ.get(BODY_VARIABLE), args.base, args.head)
    except subprocess.CalledProcessError as exc:
        print(f"{PREFIX} git {' '.join(exc.cmd[1:])} failed: {exc.stderr.strip()}", file=sys.stderr)
        return 2
    except process_rules.QuotedPath as exc:
        print(f"{PREFIX} {exc}", file=sys.stderr)
        return 2
    if problems:
        for problem in problems:
            print(f"{PREFIX} {problem}", file=sys.stderr)
        return 1
    if directories:
        print(f"{PREFIX} ok ({', '.join(f'{d}/{RECORD}' for d in directories)})")
    else:
        print(f"{PREFIX} ok (lean path, review line in the description)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
