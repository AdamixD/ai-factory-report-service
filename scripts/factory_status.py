#!/usr/bin/env python3
"""factory status – the repository state for the router and the dashboard (FR-22, ADR-0033).

Usage: python3 scripts/factory_status.py [--json] [--offline] [--root DIR]

Reads the profile (.factory/factory.yaml), the stage and items of a product or of core
(docs/roadmap.md), the source register and incoming/ drop folder, the
requirements register, the current branch and the spec directory it adds
(the new specs/<name>/ that CI Spec artefacts sees, plus new ones in the working
tree), the task progress and the review record, and -
unless --offline or `gh` is unavailable - the branch's pull request and its
checks. From these facts it computes the current step, the next skills or
commands and the gate flags by fixed rules. The document format (schema 1) is
described in skills/af-factory/references/status.md.

Never writes. Deterministic: the same repository and the same GitHub answers
give the same output. Exit code 0 when the state was read (closed gates are
data, not errors), 2 when DIR is not a git repository with a profile.
Standard library only; products receive this file as a managed copy and import
process_rules.py, check_roadmap.py (which imports check_doc_ids.py, the register's row
parser), check_review_record.py and check_spec_artifacts.py from scripts/ci/ next to it
(all managed), so the router and CI share their rules (core ADR-0065).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable

sys.dont_write_bytecode = True  # never leave __pycache__ in a product's scripts/ci
sys.path.insert(0, str(Path(__file__).resolve().parent / "ci"))

import check_review_record as review_rules  # noqa: E402
import check_roadmap as roadmap_rules  # noqa: E402
import check_spec_artifacts as path_rules  # noqa: E402
import process_rules  # noqa: E402
from process_rules import ALLOWED_TYPES, BRANCH  # noqa: E402,F401  (one table with CI Issue type; BRANCH: the dashboard)

SCHEMA = 1
PROFILE = Path(".factory/factory.yaml")
CORE_LOCK = Path(".factory/factory.lock")  # product sync's record of the core it came from (core ADR-0021)
SOURCES = Path("docs/sources/README.md")
INCOMING = Path("docs/sources/incoming")
BOOTSTRAP = Path("docs/runbooks/bootstrap.md")  # product template; the maintainer follows it once
PRODUCT = Path("docs/product.md")  # a product's one-page "why", written by product-level af-grilling (core ADR-0022, #321)
ADRS = Path("docs/adr")
ADR_FILE = re.compile(r"^(ADR-\d{4})-.*\.md$")
FRONT_STATUS = re.compile(r"^status:\s*(.+?)\s*$", re.MULTILINE)
PROTECTED = (process_rules.INTEGRATION, process_rules.PRODUCTION)
ACCEPTED = ("accepted", "implemented", "verified")
TASK = re.compile(r"^\s*- \[([ xX])\] ")
FAILED = ("FAILURE", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE", "ERROR")
PASSED = ("SUCCESS", "NEUTRAL", "SKIPPED")
GH_TIMEOUT = 20
# The title af-pr gives the issue of a pull request's deferred review findings (core ADR-0041, ADR-0054).
DEFERRED_PREFIX = "Deferred review findings of"


class NotARepository(Exception):
    pass


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout.strip()


def git_ok(*args: str) -> bool:
    return subprocess.run(["git", *args], capture_output=True, text=True).returncode == 0


def step(run: str, why: str) -> dict:
    return {"run": run, "why": why}


def gate(gate_id: str, blocks: str, reason: str) -> dict:
    return {"blocks": blocks, "id": gate_id, "reason": reason}


# --- facts -----------------------------------------------------------------


def read_profile() -> dict:
    if not PROFILE.is_file():
        raise NotARepository(f"{PROFILE} not found; run from a repository made by factory init or core")
    values: dict[str, str] = {}
    for line in PROFILE.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^([a-z-]+):\s*(.*?)\s*(#.*)?$", line)
        if match:
            values[match.group(1)] = match.group(2)
    stacks = values.get("stacks", "[]").strip("[]")
    profile = {
        "kind": values.get("kind", "product"),
        "product": values.get("product"),
        "stacks": [part.strip() for part in stacks.split(",") if part.strip()],
        "provides": roadmap_rules.profile_provides(Path(".")),  # read as CI Roadmap reads it: None when unknown (ADR-0047)
    }
    if profile["kind"] == "product":  # only a product has a core lock (core ADR-0021)
        profile["core_commit"] = read_core_commit()
    return profile


def read_core_commit() -> str | None:
    """`core.commit` of .factory/factory.lock: a SHA, `<sha>-dirty` (written from a dirty core, #203 E-4)
    or `unknown`; None without a readable lock (core has none)."""
    try:
        commit = (json.loads(CORE_LOCK.read_text(encoding="utf-8")).get("core") or {}).get("commit")
    except (OSError, ValueError, AttributeError):
        return None
    return commit if isinstance(commit, str) else None


def read_roadmap(profile: dict) -> tuple[dict, dict, list]:
    """(stage, roadmap facts, roadmap items); parsing and rules are those of check_roadmap.py."""
    stage = {"current": None, "done_when": None, "gate": None, "reason": None}
    roadmap = {"due": [], "epic": None, "errors": [], "present": False, "ready": []}
    path = roadmap_rules.ROADMAP
    if not path.is_file():
        stage["reason"] = f"no {path}"
        return stage, roadmap, []
    roadmap["present"] = True
    roadmap["errors"] = roadmap_rules.check(Path(".")) or []
    found = roadmap_rules.sections(path.read_text(encoding="utf-8").splitlines())
    for _, line in found.get("Stage", []):
        match = re.match(r"^- (Current|Gate|Done when):\s*(.*)$", line)
        if match and match.group(2).strip():
            stage[{"Current": "current", "Gate": "gate", "Done when": "done_when"}[match.group(1)]] = match.group(2).strip()
    basis, stages = roadmap_rules.stages_for(profile["kind"], profile["provides"])  # core's stages in core (core ADR-0044)
    if stage["current"] not in stages:
        stage["reason"] = f"Current {stage['current']!r} is not a stage of {basis}"
        stage["current"] = None
    items, _ = roadmap_rules.parse_items(found)
    epic = roadmap_rules.current_epic(items)
    if epic:
        roadmap["epic"] = {"id": epic.id, "issue": epic.issue, "state": epic.state}
    for item in items:
        if item.horizon == "Now" and item.state == "ready" and not roadmap_rules.is_epic(item):
            roadmap["ready"].append({"id": item.id, "issue": item.issue})
        decide = roadmap_rules.DECIDE_AT.search(item.notes)
        if (item.state == "needs-clarification" and decide and stage["current"]
                and decide.group(1) in stages and stages.index(decide.group(1)) <= stages.index(stage["current"])):
            roadmap["due"].append({"decide_at": decide.group(1), "id": item.id})
    return stage, roadmap, items


def read_sources(profile: dict) -> dict | None:
    if profile["kind"] == "core":
        return None
    registered = 0
    if SOURCES.is_file():
        registered = sum(1 for line in SOURCES.read_text(encoding="utf-8").splitlines() if re.match(r"^\| SRC-\d+ ", line))
    incoming: list[str] = []
    if INCOMING.is_dir():  # hidden files (.gitkeep, .DS_Store) are not source material
        incoming = sorted(path.as_posix() for path in INCOMING.rglob("*") if path.is_file() and not path.name.startswith("."))
    return {"incoming": incoming, "registered": registered}


def read_requirements() -> dict:
    statuses = roadmap_rules.register(Path(".")).values()
    return {"accepted": sum(1 for s in statuses if s in ACCEPTED), "proposed": sum(1 for s in statuses if s == "proposed")}


def read_decisions() -> dict:
    """Decisions waiting for the maintainer (core ADR-0069): the IDs of ADRs whose frontmatter status
    is `proposed` (sorted) and of FR and NFR rows whose Status cell is `proposed` (register order)."""
    adrs: list[str] = []
    if ADRS.is_dir():
        for path in sorted(ADRS.glob("ADR-*.md")):
            match = ADR_FILE.match(path.name)
            text = path.read_text(encoding="utf-8")
            front = text.split("---", 2)[1] if text.startswith("---") and text.count("---") >= 2 else ""
            status = FRONT_STATUS.search(front)
            if match and status and status.group(1) == "proposed":
                adrs.append(match.group(1))
    rows = [ident for ident, status in roadmap_rules.requirement_rows(Path(".")).items() if status == "proposed"]
    return {"adrs": adrs, "requirements": rows}


class BranchContext:
    """Facts of one run that the document does not print: base ref, merge base, the base's spec
    directories and the problems CI `Spec artefacts` will report (computed once per run)."""

    def __init__(self) -> None:
        self.base: str | None = None
        self.start: str | None = None
        self.existing: set[str] = set()
        self.outside: list[str] = []
        self.new_dirs: set[str] = set()
        self.problems: list[str] = []
        self.missing: str | None = None  # why the base cannot be used, when it cannot
        self.fetch: str | None = None  # the command that makes it usable
        self.develop_pr: tuple[int, str] | None = None  # a hotfix's open pull request into develop
        self.develop_error: str | None = None  # why GitHub could not say whether it reached develop


def read_branch() -> tuple[dict, BranchContext]:
    symbolic = subprocess.run(["git", "symbolic-ref", "--short", "-q", "HEAD"], capture_output=True, text=True)
    name = symbolic.stdout.strip() if symbolic.returncode == 0 else None  # None: detached
    head = git("rev-parse", "--short", "HEAD") if git_ok("rev-parse", "--verify", "--quiet", "HEAD") else None
    branch = {"base": None, "changed": None, "head": head, "issue": None, "name": name,
              "origin": git_ok("remote", "get-url", "origin"), "path": None, "target": None, "type": None,
              "uncommitted": len([line for line in git("status", "--porcelain").splitlines() if line])}
    context = BranchContext()
    parsed = process_rules.parse_branch(name)  # sync/<issue>-core-vX.Y.Z is a sync branch too (ADR-0064)
    if parsed:
        branch["type"], branch["issue"] = parsed
        branch["base"] = process_rules.branch_base(branch["type"])
        if branch["type"] != "spike":  # a hotfix's first pull request goes into develop too (ADR-0065)
            branch["target"] = process_rules.INTEGRATION
    if branch["type"] and branch["type"] not in ("spike", "sync"):
        # without a base ref or a merge base the changed paths, the path and the review are unknown:
        # say so (gate base-missing, step no-base) instead of guessing
        context.base = base_ref(branch["base"])
        if context.base is None:
            context.fetch = f"git fetch origin {branch['base']}"
            context.missing = f"neither origin/{branch['base']} nor {branch['base']} exists: run `{context.fetch}`"
            return branch, context
        found = subprocess.run(["git", "merge-base", context.base, "HEAD"], capture_output=True, text=True)
        if found.returncode != 0:
            context.fetch = f"git fetch --unshallow origin {branch['base']}"
            context.missing = (f"{context.base} and HEAD have no merge base: in a shallow clone run `{context.fetch}`; "
                               "unrelated histories need a branch made from the base")
            return branch, context
        context.start = found.stdout.strip()
        context.existing = path_rules.existing_spec_dirs(context.start)
        changed = changed_paths(context.start)
        branch["changed"] = len(changed)
        context.outside, context.new_dirs, context.problems = path_rules.classify(changed, context.existing)
        if context.outside or context.new_dirs or context.problems:
            branch["path"] = "full"
        else:
            branch["path"] = "lean" if changed or branch["type"] == "docs" else "full"
    return branch, context


def base_ref(base: str | None) -> str | None:
    for ref in (f"origin/{base}", base):
        if base and git_ok("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"):
            return ref
    return None


def changed_paths(start: str) -> list[str]:
    """Paths the branch's commits change against the merge base: what CI Spec artefacts sees (ADR-0019).

    Uncommitted files never change the path; spec artefacts and task checkboxes, by contrast,
    are read from the working tree, so the step follows the files an agent has just written.
    """
    return sorted(process_rules.git_paths("diff", "--name-only", "--no-renames", start, "HEAD"))


def read_text(path: str) -> str | None:
    file = Path(path)
    return file.read_text(encoding="utf-8") if file.is_file() else None


def read_feature(branch: dict, context: BranchContext) -> dict | None:
    """The new spec directory, whatever its name: the committed ones CI sees plus new ones in the
    working tree. Their problems (CI `spec_problems`, read from the working tree) join
    `context.problems`, so gate spec-artefacts reports what CI Spec artefacts will report."""
    if branch["path"] != "full":
        return None
    candidates = set(context.new_dirs)
    if Path("specs").is_dir():
        candidates |= {path.as_posix() for path in Path("specs").iterdir()
                       if path.is_dir() and not path.name.startswith(".") and path.as_posix() not in context.existing}
    if not candidates:
        return None
    context.problems += path_rules.spec_problems(candidates, read_text)
    directory = Path(sorted(candidates)[0])
    artefacts = {name.removesuffix(".md"): (directory / name).is_file() for name in ("spec.md", "plan.md", "tasks.md", "review.md")}
    marks: list[str] = []
    if artefacts["tasks"]:
        for line in (directory / "tasks.md").read_text(encoding="utf-8").splitlines():
            match = TASK.match(line)
            if match:
                marks.append(match.group(1))
    return {
        "artefacts": artefacts,
        "directory": directory.as_posix(),
        "review": read_review(directory / "review.md", context.base) if artefacts["review"] else None,
        "tasks": {"done": sum(1 for mark in marks if mark in "xX"), "total": len(marks)},
    }


def read_review(path: Path, base: str) -> dict:
    """The last round: whether it covers HEAD and its open P0/P1 findings (rules of check_review_record.py)."""
    sha, number, body = review_rules.last_round(path.read_text(encoding="utf-8"))
    if sha is None:
        return {"blocking": [], "covers_head": False, "round": None}
    covers = (git_ok("rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}")
              and git_ok("merge-base", "--is-ancestor", sha, "HEAD")
              and not review_rules.commits_after(sha, "HEAD", base, path.as_posix())
              and not review_rules.resolved_merges(sha, "HEAD", base))
    return {"blocking": review_rules.open_blocking(body), "covers_head": bool(covers), "round": number}


def read_github(branch: dict, offline: bool) -> dict:
    github = {"available": False, "issue": None, "open_bugs": None, "open_deferred": None, "open_issues": None,
              "open_pull_requests": None,
              "pull_request": None, "reason": None}
    if offline:
        github["reason"] = "offline"
        return github

    def gh(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["gh", *args], capture_output=True, text=True, timeout=GH_TIMEOUT)

    try:
        prs = gh("pr", "list", "--state", "open", "--json", "number", "--limit", "200")
        issues = gh("issue", "list", "--state", "open", "--json", "number,issueType,title", "--limit", "200")
        typed = issues.returncode == 0
        if not typed:  # a gh without issue types: count issues, leave open_bugs unknown
            issues = gh("issue", "list", "--state", "open", "--json", "number,title", "--limit", "200")
        for result in (prs, issues):
            if result.returncode != 0:
                github["reason"] = first_line(result.stderr) or f"gh exited with {result.returncode}"
                return github
        github["open_pull_requests"] = len(json.loads(prs.stdout or "[]"))
        listed_issues = json.loads(issues.stdout or "[]")
        github["open_issues"] = len(listed_issues)
        github["open_deferred"] = sum(1 for issue in listed_issues if (issue.get("title") or "").startswith(DEFERRED_PREFIX))
        if typed:
            github["open_bugs"] = sum(1 for issue in listed_issues if type_name(issue) == "Bug")
        if typed and branch["issue"]:
            viewed = gh("issue", "view", str(branch["issue"]), "--json", "number,issueType,parent")
            if viewed.returncode == 0:
                data = json.loads(viewed.stdout or "{}")
                parent = data.get("parent") or {}
                github["issue"] = {"number": branch["issue"], "parent": parent.get("number"), "type": type_name(data)}
            else:  # GitHub stays available; the issue gates cannot run, and reason says why
                github["reason"] = (f"gh issue view {branch['issue']}: "
                                    f"{first_line(viewed.stderr) or f'exited with {viewed.returncode}'}")
        if branch["name"] and branch["name"] not in PROTECTED:
            # the branch's latest pull request in any state; an empty list means none (no message parsing)
            found = gh("pr", "list", "--head", branch["name"], "--state", "all", "--limit", "1",
                       "--json", "number,state,statusCheckRollup,baseRefName")
            if found.returncode != 0:
                github["reason"] = first_line(found.stderr) or f"gh exited with {found.returncode}"
                github["open_issues"] = github["open_pull_requests"] = github["open_bugs"] = github["issue"] = None
                github["open_deferred"] = None
                return github
            listed = json.loads(found.stdout or "[]")
            if listed:
                data = listed[0]
                github["pull_request"] = {"base": data.get("baseRefName"), "checks": checks(data.get("statusCheckRollup") or []),
                                          "number": data["number"], "state": data["state"].lower()}
    except FileNotFoundError:
        github["reason"] = "gh (GitHub CLI) is not installed"
        return github
    except subprocess.TimeoutExpired:
        github["reason"] = f"gh did not answer within {GH_TIMEOUT} s"
        github["open_deferred"] = None  # a count from a run that failed later is not trusted (core ADR-0054)
        return github
    except (json.JSONDecodeError, KeyError, AttributeError, TypeError) as error:
        github["reason"] = f"unexpected gh output: {error}"
        github["open_deferred"] = None
        return github
    github["available"] = True
    return github


def read_hotfix(branch: dict, context: "BranchContext", offline: bool) -> None:
    """The hotfix's pull request into develop (ADR-0006, ADR-0065), by the merge train's rule
    (`process_rules.develop_pull_request`): merged → `branch.target` is main; open → the step names
    it; a gh problem → the step says so. Nothing offline."""
    if offline:
        return
    try:
        if process_rules.develop_pull_request(branch["issue"], "merged", timeout=GH_TIMEOUT):
            branch["target"] = process_rules.PRODUCTION  # the second pull request
            return
        context.develop_pr = process_rules.develop_pull_request(branch["issue"], "open", timeout=GH_TIMEOUT)
    except RuntimeError as error:
        context.develop_error = str(error)


def type_name(issue: dict) -> str | None:
    return (issue.get("issueType") or {}).get("name")


def first_line(text: str) -> str:
    return next((line.strip() for line in text.splitlines() if line.strip()), "")


def checks(rollup: list[dict]) -> str:
    if not rollup:
        return "none"
    results = [(entry.get("status") or "COMPLETED", entry.get("conclusion") or entry.get("state") or "") for entry in rollup]
    if any(conclusion in FAILED for _, conclusion in results):
        return "failure"
    if all(status == "COMPLETED" and conclusion in PASSED for status, conclusion in results):
        return "success"
    return "pending"


# --- rules -----------------------------------------------------------------


def compute_gates(state: dict, items: list, context: BranchContext) -> list[dict]:
    gates: list[dict] = []
    sources, roadmap, feature, branch = state["sources"], state["roadmap"], state["feature"], state["branch"]
    if sources and sources["incoming"]:
        gates.append(gate("incoming-sources", "new-work",
                          f"{len(sources['incoming'])} file(s) in {INCOMING.as_posix()}/ wait for af-intake"))
    if roadmap["errors"]:
        gates.append(gate("roadmap-invalid", "new-work", f"docs/roadmap.md has {len(roadmap['errors'])} error(s); fix it with af-roadmap"))
    if roadmap["due"]:
        ids = ", ".join(item["id"] for item in roadmap["due"])
        gates.append(gate("clarification-due", "specify", f"needs-clarification item(s) {ids} reached their decide-at stage"))
    if context.missing:
        gates.append(gate("base-missing", "pr", f"{context.missing}; until then the path, the feature and its review are unknown"))
    if context.problems:
        more = f" (and {len(context.problems) - 1} more)" if len(context.problems) > 1 else ""
        gates.append(gate("spec-artefacts", "pr", f"CI Spec artefacts will fail: {context.problems[0]}{more}"))
    if branch["type"] == "docs" and context.outside and not context.new_dirs:
        gates.append(gate("not-lean", "pr", "a docs/ branch changes paths outside docs/ and specs/ without a spec "
                          "directory: take the full path (core ADR-0019, CI Spec artefacts)"))
    if branch["type"] == "feat":  # products and core alike (core ADR-0044)
        if not roadmap["present"]:
            gates.append(gate("not-in-roadmap", "specify", "there is no docs/roadmap.md: plan the feature with af-roadmap first"))
        elif branch["issue"] not in {item.issue for item in items}:
            gates.append(gate("not-in-roadmap", "specify", f"issue #{branch['issue']} is in no roadmap item; plan it with af-roadmap first"))
    gates += issue_gates(state, items)
    deferred = state["github"]["open_deferred"]
    if deferred:  # products and core (core ADR-0054, ADR-0059)
        gates.append(gate("deferred-findings", "stage", f"{deferred} open deferred-findings issue(s): resolve each "
                          "finding (fixed, closed with a reason, or moved to a named item of the next stage) before "
                          "af-roadmap moves the stage (core ADR-0054, ADR-0059)"))
    if feature and feature["artefacts"]["tasks"] and feature["tasks"]["total"] and feature["tasks"]["done"] == feature["tasks"]["total"]:
        review = feature["review"]
        if not review or not review["covers_head"]:
            gates.append(gate("review-missing", "pr", "no review round covers HEAD; run af-code-review"))
        elif review["blocking"]:
            gates.append(gate("review-blocking", "pr", f"open P0/P1 finding(s) {', '.join(review['blocking'])} in round {review['round']}"))
    pull = state["github"]["pull_request"]
    if pull and pull["state"] == "open" and pull["checks"] == "failure":
        gates.append(gate("checks-failing", "merge", f"checks of pull request #{pull['number']} fail"))
    return sorted(gates, key=lambda g: g["id"])


def issue_gates(state: dict, items: list) -> list[dict]:
    """The branch issue's type and parent against its branch and the current epic (core ADR-0040)."""
    branch, issue = state["branch"], state["github"]["issue"]
    if not issue or not issue["type"]:
        return []
    gates: list[dict] = []
    allowed = ALLOWED_TYPES.get(branch["type"] or "", ())
    if allowed and issue["type"] not in allowed:
        gates.append(gate("issue-type-mismatch", "pr", f"issue #{issue['number']} has type {issue['type']}; a "
                          f"{branch['type']}/ branch takes {' or '.join(allowed)} (gh issue edit {issue['number']} --type …)"))
    if items:  # products and core alike (core ADR-0044)
        epic = roadmap_rules.current_epic(items)
        item = next((i for i in items if i.horizon == "Now" and i.issue == issue["number"] and not roadmap_rules.is_epic(i)), None)
        if epic and epic.issue and item and issue["parent"] != epic.issue:
            found = f"#{issue['parent']}" if issue["parent"] else "none"
            gates.append(gate("issue-parent-mismatch", "pr", f"issue #{issue['number']} ({item.id}) has parent {found}; the "
                              f"current epic {epic.id} is #{epic.issue} (gh issue edit {issue['number']} --parent {epic.issue})"))
    return gates


def compute_step(state: dict, context: BranchContext) -> tuple[str, list[dict]]:
    branch, feature, github = state["branch"], state["feature"], state["github"]
    if state["profile"]["kind"] == "product" and (branch["head"] is None or not branch["origin"]):
        missing = "no commit yet" if branch["head"] is None else "no remote origin"
        return "bootstrap", [step(BOOTSTRAP.as_posix(), f"{missing}: the maintainer follows this runbook once (the GitHub "
                                  "repository, a bootstrap issue, the first commit, main, the first push) before any other step")]
    if branch["name"] in PROTECTED:
        return "no-feature", start_work(state)
    if branch["type"] is None:
        return "no-feature", [step("speckit-specify", "no work branch: start one for a GitHub issue "
                                   "(its hook creates <type>/<issue>-<slug>)")]
    if branch["type"] == "spike":
        return "spike", [step("af-adr", "a spike is never merged: record its decision"),
                         step("af-requirements", "or record the requirement it found")]
    if branch["type"] == "sync":
        return "sync", [step("af-merge", "merge the sync pull request when its checks pass")]
    if branch["path"] is None:
        return "no-base", [step(context.fetch or f"git fetch origin {branch['base']}", f"{branch['base']} or its merge base "
                                "with HEAD is not available locally, so the path, the feature and its review cannot be read "
                                "(gate base-missing)")]
    pull = github["pull_request"]
    if pull and pull["state"] == "merged":
        return "done", [step("af-factory", f"pull request #{pull['number']} is merged; switch to develop for the next item")]
    if branch["path"] == "lean":
        before: list[dict] = []
        if state["profile"]["kind"] == "product" and not state["roadmap"]["present"]:
            before = start_work(state)  # a P0 docs/ branch: the step it is in comes first (C-6, #203)
        return "lean", before + [step("af-pr", "lean path (only docs/ and the root CHANGELOG.md change, core ADR-0019, "
                                                "ADR-0060): the pull request description is the record")]
    if feature is None:
        return "specify", [step("af-grilling", "feature level: settle the open decisions first"),
                           step("speckit-specify", f"name issue #{branch['issue']} and type {branch['type']}")]
    artefacts, tasks, review = feature["artefacts"], feature["tasks"], feature["review"]
    if not artefacts["plan"]:
        return "clarify-plan", [step("speckit-clarify", "clarify runs on every full-path feature (core ADR-0019)"),
                                step("speckit-plan", "then plan")]
    if not artefacts["tasks"]:
        return "tasks", [step("speckit-tasks", "plan.md exists, tasks.md does not")]
    if tasks["done"] == 0:
        return "analyze-implement", [step("speckit-analyze", "check spec, plan and tasks before implementing"),
                                     step("speckit-implement", f"then implement {tasks['total']} task(s)")]
    if tasks["done"] < tasks["total"]:
        return "implement", [step("speckit-implement", f"{tasks['done']} of {tasks['total']} tasks done")]
    if not review or not review["covers_head"]:
        return "review", [step("af-code-review", "every task is done and no review round covers HEAD")]
    if review["blocking"]:
        return "review", [step("af-code-review", f"fix {', '.join(review['blocking'])}, then review the new HEAD")]
    if branch["type"] == "hotfix" and (not pull or pull["state"] == "closed"):
        return hotfix_step(branch, review, context)
    if not pull or pull["state"] == "closed":
        return "pr", [step("af-pr", f"review round {review['round']} covers HEAD with no open P0/P1")]
    if pull["checks"] == "success":
        hotfix = "; merge it with --hotfix (ADR-0065)" if branch["type"] == "hotfix" else ""
        return "merge", [step("af-merge", f"checks of pull request #{pull['number']} pass{hotfix}")]
    if pull["checks"] == "failure":
        return "ci", [step("af-code-review", f"fix the failing checks of pull request #{pull['number']}, then review the new HEAD")]
    why = "checks are running" if pull["checks"] == "pending" else "no check has reported yet"
    return "ci", [step(f"gh pr checks {pull['number']} --watch", f"{why}; ask again when they finish")]


def hotfix_step(branch: dict, review: dict, context: BranchContext) -> tuple[str, list[dict]]:
    """A reviewed hotfix without an open pull request: develop first through fix/<N>-<slug>, then
    main through the merge train's --hotfix (ADR-0006, ADR-0065)."""
    if branch["target"] == process_rules.PRODUCTION:
        return "hotfix-main", [
            step("af-pr", f"issue #{branch['issue']} reached develop: open the pull request {branch['name']} -> main "
                          f"(title fix: #{branch['issue']} …, Refs #{branch['issue']})"),
            step("af-merge", "then merge it with --hotfix when its checks pass (ADR-0065)")]
    fix = "fix/" + branch["name"].split("/", 1)[1]
    if context.develop_pr:
        number, head = context.develop_pr
        return "hotfix-develop", [step("af-merge", f"the hotfix's pull request #{number} ({head}) into develop is open: "
                                                   "merge it through the train first; then the hotfix branch goes into "
                                                   "main (ADR-0065)")]
    unknown = (f" (GitHub could not say whether a pull request of issue #{branch['issue']} reached develop: "
               f"{context.develop_error})") if context.develop_error else ""
    return "hotfix-develop", [
        step(f"git switch -c {fix} && git merge origin/{process_rules.INTEGRATION}",
             f"review round {review['round']} covers HEAD: the hotfix's pull request into develop comes from {fix} "
             f"(the hotfix plus a merge of develop); the hotfix branch never takes develop (ADR-0065){unknown}"),
        step("af-pr", f"on {fix}: the pull request into develop (title fix: #{branch['issue']} …, Closes #{branch['issue']})")]


def start_work(state: dict) -> list[dict]:
    """Next step on develop or main: by the profile and the product's evidence."""
    profile, sources, roadmap, requirements = state["profile"], state["sources"], state["roadmap"], state["requirements"]
    core = profile["kind"] == "core"  # core has no sources and no product stages (core ADR-0044)
    if not core and sources["incoming"]:
        return [step("af-intake", "archive the files in docs/sources/incoming/ before new work")]
    if not roadmap["present"]:
        if core:
            return [step("af-roadmap", "core has no docs/roadmap.md: write core's plan (core ADR-0044)")]
        if not sources["registered"]:
            return [step("af-intake", "no source material is archived yet (stage P0a)")]
        if not requirements["accepted"]:
            proposed = [row for row in state["decisions"]["requirements"] if row.startswith("FR-")]
            if proposed:  # grilling is done; the rows wait for the maintainer (C-6, #203)
                return [step("af-requirements", f"ask the maintainer to accept or change {', '.join(proposed)}: "
                                                "the rows are proposed and none is accepted yet (stage P0b)")]
            return [step("af-grilling", "product level: no requirement is accepted yet (stage P0b); it writes "
                                        f"{PRODUCT.as_posix()}, the glossary and the domain model"),
                    step("af-requirements", "record the agreed requirements")]
        return [step("af-roadmap", "requirements are accepted and there is no docs/roadmap.md yet")]
    if roadmap["errors"]:
        return [step("af-roadmap", "fix docs/roadmap.md first")]
    if roadmap["due"]:
        ids = ", ".join(item["id"] for item in roadmap["due"])
        return [step("af-grilling", f"{'epic' if core else 'product'} level: settle {ids}, due at stage {state['stage']['current']}"),
                step("af-roadmap", "then update the items")]
    if roadmap["ready"]:
        first = roadmap["ready"][0]
        issue = f" (issue #{first['issue']})" if first["issue"] else " (no issue yet: af-roadmap proposes one)"
        if first["id"].startswith("T-") and state["stage"]["current"] == "P2":
            return [step("af-prototype", f"acceptance of the prototype for {first['id']}{issue}, the first ready item")] + beside_next(state)
        return [step("af-grilling", f"feature level for {first['id']}{issue}, the first ready item")] + beside_next(state)
    return [step("af-roadmap", f"no ready item: refresh the plan or pass the gate ({state['stage']['gate'] or 'see Stage'})")] + beside_next(state)


def beside_next(state: dict) -> list[dict]:
    """What the maintainer weighs against the next work: open bugs, open deferred findings, decisions
    waiting for the maintainer and, in a product, a missing docs/product.md and a core lock from a dirty core."""
    return bugs_step(state) + deferred_step(state) + decisions_step(state) + product_step(state) + core_lock_step(state)


def core_lock_step(state: dict) -> list[dict]:
    """A product whose core lock names a dirty core: the files it got are in no core commit (#203 E-4)."""
    commit = state["profile"].get("core_commit")
    if not (commit or "").endswith("-dirty"):
        return []
    return [step("factory sync --pr", f"{CORE_LOCK.as_posix()} names core {commit}: it was created or synced from a "
                                      "dirty core working tree; the next product sync from a release tag records a "
                                      "clean revision (core ADR-0021, core docs/runbooks/product-sync.md)")]


def decisions_step(state: dict) -> list[dict]:
    """ADRs and requirement rows still `proposed`: named, never a gate (core ADR-0069)."""
    adrs, rows = state["decisions"]["adrs"], state["decisions"]["requirements"]
    entries = []
    if adrs:
        entries.append(step("af-adr", f"{', '.join(adrs)} proposed; "
                                      "ask the maintainer to accept or reject them (core ADR-0069)"))
    if rows:
        entries.append(step("af-requirements", f"{', '.join(rows)} proposed; "
                                               "ask the maintainer to accept, change or withdraw them (core ADR-0069)"))
    return entries


def product_step(state: dict) -> list[dict]:
    """A product with a roadmap but no docs/product.md backfills it (core ADR-0022, #321)."""
    if state["profile"]["kind"] != "product" or PRODUCT.is_file():
        return []
    return [step("af-grilling", f"product level: write {PRODUCT.as_posix()} (the product's one-page why) in a small "
                                "docs/ pull request; it is missing (core ADR-0022)")]


def deferred_step(state: dict) -> list[dict]:
    """Open deferred review findings (core ADR-0054, ADR-0059): named beside the next work, due at the next stage move."""
    count = state["github"]["open_deferred"]
    if not count:
        return []
    return [step(f'gh issue list --search "{DEFERRED_PREFIX} in:title" --state open',
                 f"{count} open deferred-findings issue(s): decide whether one goes before the next item; "
                 "due at the next stage move (core ADR-0054, ADR-0059)")]


def bugs_step(state: dict) -> list[dict]:
    """Open bugs, named beside the next work; the maintainer decides which goes first."""
    count = state["github"]["open_bugs"]
    if not count:
        return []
    return [step('gh issue list --search "type:Bug" --state open',
                 f"{count} open bug(s): decide whether one goes before the next item (fix/ branch, af-triage hand-over)")]


# --- output ----------------------------------------------------------------


def collect(offline: bool, github: Callable[[dict, bool], dict] | None = None) -> dict:
    """The state document. `github` reads the GitHub part (default `read_github`); the dashboard's
    local mode passes a cached reader so `gh` runs at most once a minute (core ADR-0062)."""
    if not git_ok("rev-parse", "--is-inside-work-tree"):
        raise NotARepository("not a git repository")
    profile = read_profile()
    stage, roadmap, items = read_roadmap(profile)
    branch, context = read_branch()
    if branch["type"] == "hotfix":
        read_hotfix(branch, context, offline)
    state = {
        "branch": branch,
        "decisions": read_decisions(),
        "feature": read_feature(branch, context),
        "github": (github or read_github)(branch, offline),
        "profile": profile,
        "requirements": read_requirements(),
        "roadmap": roadmap,
        "schema": SCHEMA,
        "sources": read_sources(profile),
        "stage": stage,
    }
    state["gates"] = compute_gates(state, items, context)
    state["step"], state["next"] = compute_step(state, context)
    return state


def text(state: dict) -> str:
    stage = state["stage"]["current"] or f"– ({state['stage']['reason']})"
    lines = [f"Profile: {state['profile']['kind']} {state['profile']['product'] or ''}".rstrip(),
             f"Stage: {stage}",
             f"Branch: {state['branch']['name'] or '(detached)'}",
             f"Step: {state['step']}"]
    lines += [f"Next: {entry['run']} – {entry['why']}" for entry in state["next"]]
    lines += [f"Gate {entry['id']} (blocks {entry['blocks']}): {entry['reason']}" for entry in state["gates"]]
    github = state["github"]
    lines.append("GitHub: " + ("available" if github["available"] else f"unavailable ({github['reason']})"))
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="print the state document (schema 1)")
    parser.add_argument("--offline", action="store_true", help="do not call gh")
    parser.add_argument("--root", type=Path, default=Path("."), help="repository root (default: .)")
    args = parser.parse_args(argv)
    try:
        os.chdir(args.root)
    except OSError as error:
        print(f"factory status: cannot enter {args.root}: {error.strerror}", file=sys.stderr)
        return 2
    try:
        state = collect(args.offline)
    except (NotARepository, process_rules.QuotedPath) as error:
        print(f"factory status: {error}", file=sys.stderr)
        return 2
    except FileNotFoundError as error:
        if error.filename != "git":
            raise
        print("factory status: git is not installed", file=sys.stderr)
        return 2
    print(json.dumps(state, indent=2, sort_keys=True, ensure_ascii=False) if args.json else text(state), end="\n" if args.json else "")
    return 0


if __name__ == "__main__":
    sys.exit(main())
