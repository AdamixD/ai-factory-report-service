#!/usr/bin/env python3
"""factory status – the repository state for the router and the dashboard (FR-60, ADR-0033, ADR-0099, ADR-0101).

Usage: python3 scripts/factory_status.py [--json | --brief] [--offline] [--root DIR]
       python3 scripts/factory_status.py [--brief] --format claude|copilot [--offline] [--root DIR]

Reads the profile (.factory/factory.yaml), the stage and items of a product or of core
(docs/roadmap.md), the source register and incoming/ drop folder, the
requirements register, the current branch and the spec directory it adds
(the new specs/<name>/ that CI Spec artefacts sees, plus new ones in the working
tree), the task progress and the review record, and -
unless --offline or `gh` is unavailable - the branch's pull request and its
checks, and the work in progress (worktrees, local work branches, open pull
requests, the clean-up list of clean_merged.py), and the setup list (core ADR-0101): the
steps a repository needs after factory init, each checked from the profile, the working
tree and GitHub. From these facts it computes the current step, the next skills or
commands and the gate flags by fixed rules. The document format (schema 3) is described
in skills/af-factory/references/status.md.

From the command line, before it reads anything, it syncs the checkout (core
ADR-0099): unless --offline it fetches origin (pruning) and fast-forwards a clean
`develop` that is checked out; on a dirty tree, another branch or a diverged
`develop` it changes no local branch and no file and says why. `collect()`, which
the dashboard calls, never syncs and otherwise never writes. Deterministic: the
same repository and the same GitHub answers give the same output. Exit code 0
when the state was read (closed gates and a failed sync are data, not errors), 2
when DIR is not a git repository with a profile.

`--format claude|copilot` (core ADR-0090, spec 464) is the start hooks' call: it implies `--brief`
and prints it, under one header line, as the tool's start-hook output (Claude Code: the
`SessionStart` additional context; Copilot: `{"additionalContext": ...}`; `{}` for a resumed Copilot
session, read from the hook input on stdin). With `--format` it never fails: on any error it prints
valid hook output with one line saying the state could not be read, and exits 0. The hooks pass
`--offline`; the router's first run syncs `develop` and reads GitHub.
Standard library only; products receive this file as a managed copy and import
process_rules.py, check_roadmap.py (which imports check_doc_ids.py, the register's row
parser), check_review_record.py (which imports record_rules.py, the execution record's rules),
check_spec_artifacts.py, check_consistency.py and
withdrawal_rules.py from scripts/ci/ next to it
(all managed), so the router and CI share their rules (core ADR-0065).
"""

from __future__ import annotations

import argparse
import base64
import fnmatch
import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path
from typing import Callable

sys.dont_write_bytecode = True  # never leave __pycache__ in a product's scripts/ci
sys.path.insert(0, str(Path(__file__).resolve().parent / "ci"))

import check_consistency as consistency_rules  # noqa: E402  (the drift against GitHub, core ADR-0076)
import check_review_record as review_rules  # noqa: E402
import check_roadmap as roadmap_rules  # noqa: E402
import check_spec_artifacts as path_rules  # noqa: E402
import process_rules  # noqa: E402
import withdrawal_rules  # noqa: E402  (withdrawn work, core FR-51, ADR-0082)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import tracker_read  # noqa: E402  (the Jira overlay's agent side: the bot's report, core FR-57, spec 449)
import clean_merged as cleanup_rules  # noqa: E402  (the clean-up list's rules, read only: nothing is deleted here)
from process_rules import ALLOWED_TYPES, BRANCH  # noqa: E402,F401  (one table with CI Issue type; BRANCH: the dashboard)

SCHEMA = 3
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
FETCH_TIMEOUT = 20
OPEN_FIELDS = "number,title,headRefName,baseRefName,isDraft,statusCheckRollup"
RECENT_FIELDS = "number,state,headRefName,headRefOid"
RUN_FIELDS = "headSha,status,conclusion,workflowName"
STAGE_BLOCK = "stage"  # a closed gate that blocks the stage move brings the stage into --brief (core ADR-0099)
EPIC_GATES = ("issue-parent-mismatch", "not-in-roadmap")  # ... and these the current epic
# The title af-pr gives the issue of a pull request's deferred review findings (core ADR-0041, ADR-0054).
DEFERRED_PREFIX = consistency_rules.DEFERRED_PREFIX
# The setup list (core ADR-0101, FR-60): the steps in walking order, who performs each, what is read, and the
# runbook section in core's repository (products link to core's runbooks). The ids, the order and the actors stay
# (spec 513); T-67 filled in `rulesets` (spec 467), T-66 `vscode` (spec 466); T-86 added `pages` after `rulesets`
# (spec 547).
SETUP_STEPS = (
    ("issue-types", "human", "gh api graphql: the owner's issue types hold Task, Bug, User Story and Epic",
     "docs/runbooks/issue-types.md#1-check"),
    ("sync-list", "agent", "core's .github/sync-products.json on develop lists this repository",
     "docs/runbooks/sync-app.md#4-add-a-product"),
    ("sync-app", "human", "core's newest Product sync run with a job Sync <repository>: that job succeeded",
     "docs/runbooks/sync-app.md#4-add-a-product"),
    ("actions-policy", "human", "a workflow runs on pull_request_target: an active Actions policy allows that event",
     "docs/runbooks/product-sync.md#core-sync-on-a-public-repository"),
    ("rulesets", "human", "an active ruleset covers main and develop", "docs/runbooks/merge-train.md#rulesets"),
    ("pages", "agent", "a public repository: Pages builds from GitHub Actions and the environment github-pages lets "
     "develop deploy", "docs/runbooks/product-sync.md#the-dashboard-on-pages"),
    ("jira", "human", "with external-tracker: jira, the Environment jira with branch policies develop and main and "
     "its secret JIRA_TOKEN", "docs/runbooks/jira-overlay.md#3-the-profile-and-the-environment"),
    ("vscode", "human", "with the copilot agent, the VS Code approvals mode and allowlist in this machine's user "
     "settings", "docs/runbooks/vscode-copilot.md#2-the-allowlist"),
)
CORE_SETUP = {  # core checks the App's own settings, not an installation (docs/runbooks/sync-app.md section 3)
    "sync-app": ("variable SYNC_APP_CLIENT_ID and secret SYNC_APP_PRIVATE_KEY exist (names only)",
                 "docs/runbooks/sync-app.md#3-core-settings"),
}
# The VS Code step (core spec 466): this machine's user settings per edition, the allowlist entry of
# docs/runbooks/vscode-copilot.md that shows its block was pasted, and the keys of a blanket approval.
VSCODE_EDITIONS = ("Code", "Code - Insiders")
VSCODE_MARKER = r"/^git status\b/"
ISSUE_TYPES = ("Task", "Bug", "User Story", "Epic")  # core ADR-0040, ADR-0043
SETUP_SKILLS = (Path("skills/af-setup/SKILL.md"), Path(".claude/skills/af-setup/SKILL.md"),
                Path(".github/skills/af-setup/SKILL.md"))  # the wizard (US-49): core's source or a generated copy
SETUP_MARKING = "setup-not-applicable"  # the profile key: setup step id -> the maintainer's reason (core ADR-0101)
AGENT_TOOLS = ("claude", "copilot")  # an absent `agents:` means both, as factory sync reads it (core ADR-0087)
SYNC_LIST = ".github/sync-products.json"
DASHBOARD_WORKFLOW = Path(".github/workflows/dashboard.yml")  # the managed product workflow (core spec 547)
PAGES_ENVIRONMENT = "github-pages"  # the environment GitHub creates for a Pages site built by Actions
SYNC_WORKFLOW = "product-sync.yml"
SYNC_RUNS, SYNC_VIEWS = 10, 5  # Product sync runs listed, and job lists read, for the sync-app step
POLICY_API = "X-GitHub-Api-Version: 2026-03-10"  # the Actions policies API (docs/runbooks/product-sync.md)
TRIGGER = re.compile(r"^\s*(?:-\s*)?pull_request_target\s*(?::|$)|^\s*on\s*:.*\bpull_request_target\b")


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


def profile_values() -> dict[str, str]:
    """The top-level `key: value` lines of the profile (comments dropped)."""
    values: dict[str, str] = {}
    for line in PROFILE.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^([a-z-]+):\s*(.*?)\s*(#.*)?$", line)
        if match:
            values[match.group(1)] = match.group(2)
    return values


def read_marking() -> dict[str, str]:
    """`setup-not-applicable:` of the profile: step id -> the maintainer's reason (core ADR-0101). A block mapping
    of `  <id>: <reason>` lines (quotes and a trailing comment dropped), or `{}`; nothing else is read."""
    marked: dict[str, str] = {}
    inside = False
    for line in PROFILE.read_text(encoding="utf-8").splitlines():
        if not inside:
            inside = re.match(rf"^{SETUP_MARKING}:\s*(\{{\s*\}})?\s*(#.*)?$", line) is not None
            continue
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line[0].isspace():
            break
        match = re.match(r"^\s+([A-Za-z0-9_.-]+):\s*(.*?)\s*$", line)
        if match:
            marked[match.group(1)] = unquote(match.group(2))
    return marked


def unquote(value: str) -> str:
    quoted = re.match(r"""^(["'])(.*?)\1""", value)
    if quoted:
        return quoted.group(2)
    return re.sub(r"\s+#.*$", "", value).strip()


def read_profile() -> dict:
    if not PROFILE.is_file():
        raise NotARepository(f"{PROFILE} not found; run from a repository made by factory init or core")
    values = profile_values()
    stacks = values.get("stacks", "[]").strip("[]")
    profile = {
        "kind": values.get("kind", "product"),
        "product": values.get("product"),
        "stacks": [part.strip() for part in stacks.split(",") if part.strip()],
        "provides": roadmap_rules.profile_provides(Path(".")),  # read as CI Roadmap reads it: None when unknown (ADR-0047)
        "setup_not_applicable": read_marking(),  # the setup steps the maintainer marked n/a (core ADR-0101)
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
        self.unpushed = False  # a configured origin without origin/develop: the first push is missing (#568)
        # the issues the base's roadmap names (a feat/ branch with a base; None: the base has no roadmap), core ADR-0109
        self.base_issues: set[int] | None = None


def roadmap_issues_at(ref: str) -> set[int] | None:
    """The issues the roadmap at `ref` names, or None when `ref` has no docs/roadmap.md (core ADR-0109)."""
    shown = subprocess.run(["git", "show", f"{ref}:{roadmap_rules.ROADMAP.as_posix()}"], capture_output=True, text=True)
    if shown.returncode != 0:
        return None
    items, _ = roadmap_rules.parse_items(roadmap_rules.sections(shown.stdout.splitlines()))
    return {item.issue for item in items if item.issue is not None}


def read_branch() -> tuple[dict, BranchContext]:
    symbolic = subprocess.run(["git", "symbolic-ref", "--short", "-q", "HEAD"], capture_output=True, text=True)
    name = symbolic.stdout.strip() if symbolic.returncode == 0 else None  # None: detached
    head = git("rev-parse", "--short", "HEAD") if git_ok("rev-parse", "--verify", "--quiet", "HEAD") else None
    branch = {"base": None, "changed": None, "head": head, "issue": None, "name": name,
              "origin": git_ok("remote", "get-url", "origin"), "path": None, "target": None, "type": None,
              "uncommitted": len([line for line in git("status", "--porcelain").splitlines() if line])}
    context = BranchContext()
    context.unpushed = branch["origin"] and not git_ok("rev-parse", "--verify", "--quiet", "refs/remotes/origin/develop")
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
        if context.base is not None and branch["type"] == "feat":
            context.base_issues = roadmap_issues_at(context.base)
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


class GitHubFacts(dict):
    """The `github` section as printed, plus `pulls`, which is not printed: the open pull requests and the
    recent ones of any state that the work section reads (core ADR-0099). Carried on the section so that the
    dashboard's cache of `read_github` covers them too (core ADR-0062)."""

    pulls: dict | None = None
    setup: dict | None = None  # step id -> (state, reason) of the steps GitHub decides (core ADR-0101)


def read_github(branch: dict, offline: bool) -> dict:
    github = GitHubFacts({"available": False, "consistency": None, "consistency_reason": None, "issue": None,
                          "develop": None, "open_bugs": None, "open_deferred": None, "open_issues": None,
                          "open_pull_requests": None,
                          "pull_request": None, "reason": None, "reopened": None, "tracker": None, "withdrawn": None})
    if offline:
        github["reason"] = "offline"
        return github

    def gh(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["gh", *args], capture_output=True, text=True, timeout=GH_TIMEOUT)

    try:
        prs = gh("pr", "list", "--state", "open", "--json", OPEN_FIELDS, "--limit", "200")
        issues = gh("issue", "list", "--state", "open", "--json", "number,issueType,title", "--limit", "200")
        typed = issues.returncode == 0
        if not typed:  # a gh without issue types: count issues, leave open_bugs unknown
            issues = gh("issue", "list", "--state", "open", "--json", "number,title", "--limit", "200")
        for result in (prs, issues):
            if result.returncode != 0:
                github["reason"] = first_line(result.stderr) or f"gh exited with {result.returncode}"
                return github
        open_pulls = json.loads(prs.stdout or "[]")
        github["open_pull_requests"] = len(open_pulls)
        listed_issues = json.loads(issues.stdout or "[]")
        github["open_issues"] = len(listed_issues)
        github["open_deferred"] = sum(1 for issue in listed_issues if (issue.get("title") or "").startswith(DEFERRED_PREFIX))
        if typed:
            github["open_bugs"] = sum(1 for issue in listed_issues if type_name(issue) == "Bug")
        if branch["issue"]:
            fields = withdrawal_rules.VIEW_FIELDS + (",issueType,parent" if typed else "")
            viewed = gh("issue", "view", str(branch["issue"]), "--json", fields)
            if viewed.returncode == 0:
                data = json.loads(viewed.stdout or "{}")
                if typed:
                    parent = data.get("parent") or {}
                    github["issue"] = {"number": branch["issue"], "parent": parent.get("number"), "type": type_name(data)}
                if branch["type"] != "sync":  # a sync pull request carries no work item; the train skips it too
                    github["withdrawn"], unknown = read_withdrawn(data, branch["issue"])
                else:
                    unknown = None
                if unknown:  # GitHub stays available; the intake issue's withdrawal is unknown, and reason says why
                    github["reason"] = unknown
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
                github["open_deferred"] = github["withdrawn"] = None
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
        github["withdrawn"] = None  # nor a withdrawal: unknown never blocks (core ADR-0082)
        return github
    except (json.JSONDecodeError, KeyError, AttributeError, TypeError) as error:
        github["reason"] = f"unexpected gh output: {error}"
        github["open_deferred"] = github["withdrawn"] = None
        return github
    github["available"] = True
    github.pulls = read_pulls(gh, open_pulls)
    github["develop"] = read_develop_checks(gh)
    try:  # reopened withdrawn issues: an alarm beside the next work, never a gate (core ADR-0082)
        github["reopened"] = withdrawal_rules.reopened(timeout=GH_TIMEOUT)
    except RuntimeError:
        github["reopened"] = None
    try:  # the roadmap and the registers against GitHub (core ADR-0076); unknown never blocks
        github["consistency"] = consistency_rules.run(Path("."), GH_TIMEOUT).as_json()
    except consistency_rules.Unavailable as error:
        github["consistency_reason"] = str(error)
    github["tracker"] = read_tracker()
    github.setup = read_setup_facts(gh, setup_local())
    return github


def read_tracker() -> dict | None:
    """The latest finished run of the bot tracker-sync (not a relay or cancelled run, core ADR-0110) and its report's
    alarms and warnings, when the profile turns the Jira overlay on (core FR-49, FR-57, spec 449); None while it is
    off. Unknown is never read as none."""
    unknown = {"alarms": None, "mode": None, "run": None, "warnings": None}
    try:
        if tracker_read.overlay(Path(".")) is None:
            return None
    except tracker_read.Unread as error:
        return {**unknown, "reason": str(error)}

    def gh(args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["gh", *args], capture_output=True, text=True, timeout=GH_TIMEOUT)

    try:
        return tracker_read.read_report(gh)
    except subprocess.TimeoutExpired:
        return {**unknown, "reason": f"gh did not answer within {GH_TIMEOUT} s"}
    except (OSError, ValueError, AttributeError, tracker_read.Unread) as error:
        return {**unknown, "reason": f"the tracker-sync report could not be read: {error}"}


def read_pulls(gh: Callable[..., subprocess.CompletedProcess[str]], open_pulls: list) -> dict:
    """The pull requests the work section reads: the open ones already listed, and the recent ones of any
    state for the clean-up list (`recent` is `None` with a `reason` when that list could not be read)."""
    pulls = {"open": open_pulls, "reason": None, "recent": None}
    try:
        recent = gh("pr", "list", "--state", "all", "--limit", "200", "--json", RECENT_FIELDS)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pulls["reason"] = f"gh pr list --state all did not answer within {GH_TIMEOUT} s"
        return pulls
    if recent.returncode != 0:
        pulls["reason"] = f"gh pr list --state all: {first_line(recent.stderr) or f'exited with {recent.returncode}'}"
        return pulls
    try:
        pulls["recent"] = json.loads(recent.stdout or "[]")
    except json.JSONDecodeError as error:
        pulls["reason"] = f"unexpected gh output: {error}"
    return pulls


def read_develop_checks(gh: Callable[..., subprocess.CompletedProcess[str]]) -> dict:
    """The workflow runs of `develop`'s newest pushed commit (core ADR-0099: a red `develop` is an alarm): `sha`,
    `checks` (`success` | `failure` | `pending` | `none`, or `None` when unread, with `reason`), `failed` (the
    workflows that failed)."""
    answer = {"checks": None, "failed": [], "reason": None, "sha": None}
    try:
        listed = gh("run", "list", "--branch", process_rules.INTEGRATION, "--event", "push", "--limit", "20",
                    "--json", RUN_FIELDS)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        answer["reason"] = f"gh run list did not answer within {GH_TIMEOUT} s"
        return answer
    if listed.returncode != 0:
        answer["reason"] = f"gh run list: {first_line(listed.stderr) or f'exited with {listed.returncode}'}"
        return answer
    try:
        runs = [run for run in json.loads(listed.stdout or "[]") if isinstance(run, dict) and run.get("headSha")]
    except json.JSONDecodeError as error:
        answer["reason"] = f"unexpected gh output: {error}"
        return answer
    if not runs:
        answer["checks"] = "none"
        return answer
    sha = runs[0]["headSha"]  # gh lists the newest run first
    newest = [run for run in runs if run["headSha"] == sha]
    answer["sha"] = sha[:8]
    answer["failed"] = sorted({run.get("workflowName") or "?" for run in newest
                               if (run.get("conclusion") or "").upper() in FAILED})
    if answer["failed"]:
        answer["checks"] = "failure"
    elif all((run.get("status") or "").lower() == "completed" for run in newest):
        answer["checks"] = "success"
    else:
        answer["checks"] = "pending"
    return answer


def read_withdrawn(data: dict, issue: int) -> tuple[dict | None, str | None]:
    """The branch issue's withdrawal (core FR-51, ADR-0082): the first signal, from the issue, its
    intake issue and its row on origin/develop (never the branch's own roadmap), and the reason when
    the intake issue could not be read: then only the issue's own signals count, and the intake's
    withdrawal is unknown, never read as withdrawn (the merge train, which refuses what it cannot
    read, still checks it)."""
    data = {**data, "number": data.get("number") or issue}
    roadmap = withdrawal_rules.roadmap_at(withdrawal_rules.DEFAULT_REF)
    unknown = None
    try:
        found = withdrawal_rules.signals(data, withdrawal_rules.gh_view(timeout=GH_TIMEOUT), roadmap)
    except RuntimeError as error:
        found = withdrawal_rules.own_signals(data, roadmap)
        unknown = f"intake issue of #{issue} unreadable, its withdrawal is unknown: {error}"
    if not found:
        return None, unknown
    first = found[0]
    return {"issue": issue, "signal": first.kind, "detail": first.describe(), "more": len(found) - 1}, unknown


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


# --- setup list (core FR-60, ADR-0101) ------------------------------------------


def setup_local() -> dict:
    """The setup facts the working tree holds: the profile's kind, Jira overlay, agents and marking, core's
    repository from the core lock, and whether a workflow runs on `pull_request_target`."""
    values = profile_values() if PROFILE.is_file() else {}
    agents = values.get("agents")
    tools = [part.strip() for part in agents.strip("[]").split(",") if part.strip()] if agents else list(AGENT_TOOLS)
    core = None
    try:
        core = (json.loads(CORE_LOCK.read_text(encoding="utf-8")).get("core") or {}).get("repository")
    except (OSError, ValueError, AttributeError):
        pass
    return {"agents": tools, "core": core if isinstance(core, str) and core else None,
            "kind": values.get("kind", "product"), "marked": read_marking() if PROFILE.is_file() else {},
            "tracker": values.get("external-tracker", "none"), "trigger": pull_request_target(),
            "dashboard": DASHBOARD_WORKFLOW.is_file()}


def pull_request_target() -> bool:
    """Whether a workflow of `.github/workflows/` is triggered by `pull_request_target` (comments ignored)."""
    folder = Path(".github/workflows")
    if not folder.is_dir():
        return False
    for path in sorted(folder.glob("*.y*ml")):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if TRIGGER.search(line.split("#", 1)[0]):
                return True
    return False


def local_decision(step_id: str, local: dict) -> tuple[str | None, str] | None:
    """A step decided without GitHub: the maintainer's marking, a step that does not apply here, the VS Code step
    read from this machine, or a core lock that cannot name core; None when GitHub decides."""
    if step_id in local["marked"]:
        return "n/a", f"marked n/a: {local['marked'][step_id] or 'no reason given'}"
    core = local["kind"] == "core"
    if step_id == "sync-list" and core:
        return "n/a", "core is not in its own sync list"
    if step_id in ("sync-list", "sync-app") and not core and not local["core"]:
        return None, f"no core.repository in {CORE_LOCK.as_posix()}: core's sync list and runs cannot be read"
    if step_id == "actions-policy" and not local["trigger"]:
        return "n/a", "no workflow runs on pull_request_target"
    if step_id == "pages" and not local["dashboard"]:
        return "n/a", f"no dashboard workflow ({DASHBOARD_WORKFLOW.as_posix()}): product sync brings it"
    if step_id == "jira" and local["tracker"] != "jira":
        return "n/a", f"the Jira overlay is off (external-tracker: {local['tracker']})"
    if step_id == "vscode":
        if "copilot" not in local["agents"]:
            return "n/a", "the profile's agents do not include copilot"
        return vscode_fact()
    return None


def vscode_settings_paths(platform: str, environ: dict) -> list[tuple[str, Path]]:
    """The default profile's user settings of each VS Code edition on this machine (core spec 466 research R1), as
    (edition, path) in the order of VSCODE_EDITIONS; an unset variable gives no path."""
    if platform == "win32":
        base = environ.get("APPDATA")
        root = Path(base) if base else None
    elif platform == "darwin":
        home = environ.get("HOME")
        root = Path(home) / "Library" / "Application Support" if home else None
    else:
        config, home = environ.get("XDG_CONFIG_HOME"), environ.get("HOME")
        root = Path(config) if config else Path(home) / ".config" if home else None
    if root is None:
        return []
    return [(edition, root / edition / "User" / "settings.json") for edition in VSCODE_EDITIONS]


def strip_jsonc(text: str) -> str:
    """JSON with comments as VS Code writes it, made plain JSON: `//` and `/* */` comments outside strings and a
    comma before `}` or `]` are dropped (core spec 466 research R2)."""
    out: list[str] = []
    pending_comma = False
    i, size = 0, len(text)
    while i < size:
        char = text[i]
        if char == '"':
            end = i + 1
            while end < size and text[end] != '"':
                end += 2 if text[end] == "\\" else 1
            char, i = text[i:end + 1], end + 1
        elif text.startswith("//", i):
            end = text.find("\n", i)
            i = size if end < 0 else end
            continue
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = size if end < 0 else end + 2
            continue
        else:
            i += 1
        if char.isspace():
            out.append(char)
            continue
        if pending_comma and char not in "}]":
            out.append(",")
        pending_comma = char == ","
        if not pending_comma:
            out.append(char)
    return "".join(out)


def vscode_settings_cause(edition: str, path: Path) -> str | None:
    """Why one edition's user settings do not complete the VS Code step, or None when they do (core spec 466
    research R3; the causes in the order of its data model)."""
    where = f"the {edition} user settings"
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as error:
        return f"{where} cannot be read: {error.__class__.__name__}"
    try:
        settings = json.loads(strip_jsonc(text))
    except ValueError:
        settings = None
    if not isinstance(settings, dict):
        return f"{where} are not valid JSON with comments"
    if settings.get("chat.tools.global.autoApprove") is True:
        return f"{where} turn chat.tools.global.autoApprove on (approvals off everywhere)"
    default = settings.get("chat.defaultConfiguration")
    if isinstance(default, dict) and default.get("approvals") == "allowAll":
        return f"{where} make Allow all the default approvals"
    if settings.get("chat.tools.terminal.enableAutoApprove") is False:
        return f"{where} turn the terminal allowlist off (chat.tools.terminal.enableAutoApprove)"
    rules = settings.get("chat.tools.terminal.autoApprove")
    rule = rules.get(VSCODE_MARKER) if isinstance(rules, dict) else None
    if not (rule is True or (isinstance(rule, dict) and rule.get("approve") is True)):
        return f"{where} lack the runbook's allowlist entry {VSCODE_MARKER}"
    return None


def vscode_fact(platform: str | None = None, environ: dict | None = None) -> tuple[str | None, str | None]:
    """The VS Code step from this machine's user settings: done, n/a without any, else unknown with the first
    edition's cause – never todo, since the fact is per machine and the gate per repository (core spec 466)."""
    found = [(edition, path) for edition, path in
             vscode_settings_paths(platform or sys.platform, os.environ if environ is None else environ)
             if path.is_file()]
    if not found:
        return "n/a", "no VS Code user settings on this machine"
    causes = [vscode_settings_cause(edition, path) for edition, path in found]
    if None in causes:
        return "done", None
    return None, causes[0]


class SetupUnread(Exception):
    """A setup fact GitHub did not give; the message is the step's reason (unknown never blocks)."""


def read_setup_facts(gh: Callable[..., subprocess.CompletedProcess[str]], local: dict) -> dict:
    """The setup steps GitHub decides (research R2 of spec 513): step id -> (state, reason). Only steps without
    a local decision are read; values of secrets and variables are never read, only their names."""

    def call(*args: str) -> str:
        try:
            result = gh(*args)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            raise SetupUnread(f"gh {args[0]} {args[1]} did not answer within {GH_TIMEOUT} s") from None
        if result.returncode != 0:
            raise SetupUnread(f"gh {' '.join(a for a in args[:2])}: "
                              f"{first_line(result.stderr) or f'exited with {result.returncode}'}")
        return result.stdout

    def load(*args: str):
        try:
            return json.loads(call(*args) or "null")
        except json.JSONDecodeError as error:
            raise SetupUnread(f"unexpected gh output: {error}") from None

    wanted = [step_id for step_id, *_ in SETUP_STEPS if local_decision(step_id, local) is None]
    facts: dict = {}
    if not wanted:
        return facts
    try:
        repo = load("repo", "view", "--json", "nameWithOwner,defaultBranchRef,visibility")
        name, default = repo["nameWithOwner"], (repo.get("defaultBranchRef") or {}).get("name")
    except (SetupUnread, KeyError, TypeError) as error:
        reason = str(error) if isinstance(error, SetupUnread) else f"unexpected gh output: {error}"
        return {step_id: (None, f"this repository could not be read: {reason}") for step_id in wanted}
    # the rulesets reader needs the default branch (~DEFAULT_BRANCH), the Pages reader the visibility
    local = {**local, "default": default, "visibility": repo.get("visibility")}
    readers = {"issue-types": issue_types_fact, "sync-list": sync_list_fact, "sync-app": sync_app_fact,
               "actions-policy": actions_policy_fact, "rulesets": rulesets_fact, "pages": pages_fact,
               "jira": jira_fact}
    for step_id in [step_id for step_id in wanted if step_id in readers]:
        try:
            facts[step_id] = readers[step_id](load, name, local)
        except SetupUnread as error:
            facts[step_id] = (None, str(error))
        except (KeyError, TypeError, AttributeError, ValueError) as error:
            facts[step_id] = (None, f"unexpected gh output: {error}")
    return facts


def issue_types_fact(load, name: str, local: dict) -> tuple[str, str | None]:
    owner, repo = name.split("/", 1)
    query = ("query($owner:String!,$name:String!){repository(owner:$owner,name:$name)"
             "{issueTypes(first:25){nodes{name isEnabled}}}}")
    data = load("api", "graphql", "-f", f"query={query}", "-F", f"owner={owner}", "-F", f"name={repo}")
    repository = (data.get("data") or {}).get("repository") if isinstance(data, dict) else None
    if not isinstance(repository, dict) or "issueTypes" not in repository:  # another answer: unknown, never "no types"
        raise SetupUnread("gh api graphql: the answer holds no issue types of the repository")
    nodes = (repository.get("issueTypes") or {}).get("nodes") or []
    enabled = {node.get("name") for node in nodes if node.get("isEnabled", True)}
    missing = [kind for kind in ISSUE_TYPES if kind not in enabled]
    if missing:
        return "todo", f"the owner lacks the issue type(s) {', '.join(missing)} (core ADR-0043)"
    return "done", None


def sync_list_fact(load, name: str, local: dict) -> tuple[str, str | None]:
    data = load("api", f"repos/{local['core']}/contents/{SYNC_LIST}?ref={process_rules.INTEGRATION}")
    listed = json.loads(base64.b64decode(data["content"]).decode("utf-8"))
    names = {str(entry.get("repository", "")).lower() for entry in listed.get("products") or []}
    if name.lower() in names:
        return "done", None
    return "todo", f"{local['core']}'s {SYNC_LIST} on {process_rules.INTEGRATION} does not list {name}"


def sync_app_fact(load, name: str, local: dict) -> tuple[str, str | None]:
    if local["kind"] == "core":  # core holds the App's key; its installation is on the products (sync-app.md)
        missing = []
        if "SYNC_APP_CLIENT_ID" not in {entry.get("name") for entry in load("variable", "list", "--json", "name")}:
            missing.append("variable SYNC_APP_CLIENT_ID")
        if "SYNC_APP_PRIVATE_KEY" not in {entry.get("name") for entry in load("secret", "list", "--json", "name")}:
            missing.append("secret SYNC_APP_PRIVATE_KEY")
        return ("todo", f"missing {' and '.join(missing)}") if missing else ("done", None)
    core = local["core"]
    runs = load("run", "list", "--repo", core, "--workflow", SYNC_WORKFLOW, "--limit", str(SYNC_RUNS),
                "--json", "databaseId,status,conclusion")
    job_name = f"Sync {name}".lower()
    for run in [run for run in runs if (run.get("status") or "").lower() == "completed"][:SYNC_VIEWS]:
        jobs = load("run", "view", str(run["databaseId"]), "--repo", core, "--json", "jobs").get("jobs") or []
        job = next((job for job in jobs if (job.get("name") or "").lower() == job_name), None)
        if job:
            if (job.get("conclusion") or "").lower() == "success":
                return "done", None
            return "todo", (f"the job Sync {name} of {core}'s Product sync run {run['databaseId']} ended "
                            f"{(job.get('conclusion') or 'without a conclusion').lower()}")
    return "todo", (f"no recent Product sync run of {core} reached {name}: install the sync App on it and "
                    "dispatch a dry run")


def actions_policy_fact(load, name: str, local: dict) -> tuple[str, str | None]:
    listed = load("api", "-H", POLICY_API, f"repos/{name}/actions/policies?has_parents=true")
    active = [policy for policy in listed.get("policies") or [] if policy.get("enforcement") == "active"]
    allowing, blocking = [], []
    for policy in active:
        href = ((policy.get("_links") or {}).get("self") or {}).get("href") or ""
        path = href.split("api.github.com/", 1)[1] if "api.github.com/" in href else f"repos/{name}/actions/policies/{policy['id']}"
        detail = load("api", "-H", POLICY_API, path)
        for rule in detail.get("rules") or []:
            if rule.get("type") != "restrict_action_events":
                continue
            events = (rule.get("parameters") or {}).get("allowed_events") or []
            (allowing if "pull_request_target" in events else blocking).append(policy.get("name") or str(policy.get("id")))
    if blocking:
        return "todo", f"the Actions policy {', '.join(blocking)} does not allow pull_request_target"
    if allowing:
        return "done", None
    return "todo", "no active Actions policy allows pull_request_target, so Core sync never starts"


def rulesets_fact(load, name: str, local: dict) -> tuple[str, str | None]:
    try:
        listed = load("api", f"repos/{name}/rulesets?includes_parents=true")
    except SetupUnread as error:
        if "HTTP 403" in str(error) or "HTTP 404" in str(error):
            return "n/a", "the plan offers no rulesets: the convention applies (core ADR-0089)"
        raise
    covered: set[str] = set()
    branches = (process_rules.PRODUCTION, process_rules.INTEGRATION)
    for ruleset in listed or []:
        if ruleset.get("enforcement") != "active" or ruleset.get("target", "branch") != "branch":
            continue
        detail = load("api", f"repos/{name}/rulesets/{ruleset['id']}")
        refs = ((detail.get("conditions") or {}).get("ref_name") or {})
        include, exclude = refs.get("include") or [], refs.get("exclude") or []
        for branch in branches:
            if f"refs/heads/{branch}" in exclude:
                continue
            if "~ALL" in include or f"refs/heads/{branch}" in include or ("~DEFAULT_BRANCH" in include and branch == local["default"]):
                covered.add(branch)
    missing = [branch for branch in branches if branch not in covered]
    if missing:
        return "todo", f"no active ruleset covers {' and '.join(missing)}"
    return "done", None


def pages_fact(load, name: str, local: dict) -> tuple[str, str | None]:
    """The dashboard on Pages (core spec 547, ADR-0062): only a public repository publishes; Pages builds from
    GitHub Actions; the environment github-pages, when it names its branches, lets the integration branch deploy.
    At most three calls, the third only for custom branch policies."""
    visibility = local.get("visibility")
    if not visibility:
        raise SetupUnread("gh repo view gave no visibility of this repository")
    if str(visibility).upper() != "PUBLIC":  # private or internal: never on Pages, whatever the plan
        kind = "an internal" if str(visibility).upper() == "INTERNAL" else "a private"
        return "n/a", f"{kind} repository never publishes to Pages (core ADR-0062)"
    try:
        site = load("api", f"repos/{name}/pages")
    except SetupUnread as error:
        if "HTTP 404" in str(error):
            return "todo", "Pages is off"
        raise
    if not isinstance(site, dict):  # another answer: unknown, never "from a branch"
        raise SetupUnread(f"gh api repos/{name}/pages: the answer is not a Pages site")
    if site.get("build_type") != "workflow":
        return "todo", "Pages builds from a branch, not GitHub Actions"
    try:
        environment = load("api", f"repos/{name}/environments/{PAGES_ENVIRONMENT}")
    except SetupUnread as error:
        if "HTTP 404" in str(error):  # created by the first deployment, with the default branch allowed
            return "done", None
        raise
    if not isinstance(environment, dict):
        raise SetupUnread(f"gh api repos/{name}/environments/{PAGES_ENVIRONMENT}: the answer is not an environment")
    policy = environment.get("deployment_branch_policy") or {}
    if not policy.get("custom_branch_policies"):  # every branch, or protected branches (the rulesets step)
        return "done", None
    listed = load("api", f"repos/{name}/environments/{PAGES_ENVIRONMENT}/deployment-branch-policies")
    branch = process_rules.INTEGRATION
    for entry in listed.get("branch_policies") or []:
        if entry.get("type", "branch") == "branch" and fnmatch.fnmatchcase(branch, entry.get("name") or ""):
            return "done", None
    return "todo", f"the environment {PAGES_ENVIRONMENT} does not let {branch} deploy"


def jira_fact(load, name: str, local: dict) -> tuple[str, str | None]:
    try:
        policies = load("api", f"repos/{name}/environments/jira/deployment-branch-policies")
    except SetupUnread as error:
        if "HTTP 404" in str(error):
            return "todo", "no Environment jira"
        raise
    names = {policy.get("name") for policy in policies.get("branch_policies") or []}
    missing = [f"branch policy {branch}" for branch in (process_rules.INTEGRATION, process_rules.PRODUCTION)
               if branch not in names]
    if "JIRA_TOKEN" not in {entry.get("name") for entry in load("secret", "list", "--env", "jira", "--json", "name")}:
        missing.append("secret JIRA_TOKEN")
    return ("todo", f"the Environment jira lacks {' and '.join(missing)}") if missing else ("done", None)


def compute_setup(state: dict) -> list[dict]:
    """The setup list (core ADR-0101): each step's state by precedence – the marking, a step that does not apply
    or is read on this machine (`vscode`), GitHub's answer, else unknown with the reason."""
    local = setup_local()
    github = state["github"]
    facts = getattr(github, "setup", None)
    steps = []
    for step_id, actor, check, runbook in SETUP_STEPS:
        if local["kind"] == "core" and step_id in CORE_SETUP:
            check, runbook = CORE_SETUP[step_id]
        decided = local_decision(step_id, local)
        if decided is None:
            if facts is None:
                decided = None, f"GitHub was not read: {github.get('reason') or 'unknown'}"
            else:
                decided = facts.get(step_id) or (None, "GitHub was not read for this step")
        found, reason = decided
        steps.append({"actor": actor, "check": check, "id": step_id, "reason": None if found == "done" else reason,
                      "runbook": runbook, "state": found})
    return steps


def setup_todo(state: dict) -> list[dict]:
    return [entry for entry in state["setup"] if entry["state"] == "todo"]


def setup_installed() -> bool:
    return any(path.is_file() for path in SETUP_SKILLS)


def setup_step(state: dict) -> list[dict]:
    """On `develop` or `main` with a `todo` step: resume the setup at the first one – the wizard when it is
    installed, else that step's runbook section (core ADR-0101)."""
    todo = setup_todo(state)
    if not todo or state["step"] != "no-feature" or state["branch"]["name"] not in PROTECTED:
        return []
    first = todo[0]
    facts = f"{len(todo)} setup step(s) todo; first: {first['id']} ({first['actor']}): {first['reason']}"
    if setup_installed():
        return [step("af-setup", f"{facts}; resume the setup there (core ADR-0101)")]
    where = " in core's repository" if state["profile"]["kind"] == "product" else ""
    return [step(first["runbook"], f"{facts}; follow this runbook section{where}, then check the state again "
                                   "(core ADR-0101)")]


def setup_lines(state: dict) -> list[str]:
    """The brief's setup facts: the `todo` steps, else an unknown setup when GitHub answered, and marked ids
    that are no step."""
    lines = []
    todo = setup_todo(state)
    unknown = [entry for entry in state["setup"] if entry["state"] is None]
    if todo:
        first = todo[0]
        lines.append(f"Setup: {len(todo)} step(s) todo – first: {first['id']} ({first['actor']}): {first['reason']} "
                     f"({first['runbook']})")
    elif unknown and state["github"]["available"]:
        lines.append(f"Setup: unknown ({unknown[0]['id']}: {unknown[0]['reason']})")
    known = {step_id for step_id, *_ in SETUP_STEPS}
    strange = sorted(set(state["profile"].get("setup_not_applicable") or {}) - known)
    if strange:
        lines.append(f"Setup: {SETUP_MARKING} names unknown step(s) {', '.join(strange)} "
                     f"(known: {', '.join(sorted(known))})")
    return lines


# --- sync and work in progress (core FR-60, ADR-0099) -------------------------


def outcome(result: str, reason: str | None = None) -> dict:
    return {"reason": reason, "result": result}


def not_synced(offline: bool) -> dict:
    """The sync of a reader that does not sync: offline, or the dashboard's `collect()` (core ADR-0062)."""
    reason = "offline" if offline else "not run by this reader"
    return {"fast_forward": outcome("skipped", reason), "fetch": outcome("skipped", reason)}


def sync(offline: bool) -> dict:
    """Fetch origin and fast-forward a clean, checked-out `develop` (core ADR-0099, FR-60). Changes no local
    branch and no file on a dirty tree, another branch, a diverged `develop` or a fetch that did not run."""
    if offline:
        return not_synced(True)
    if not git_ok("remote", "get-url", "origin"):
        return {"fast_forward": outcome("skipped", "no remote origin"), "fetch": outcome("skipped", "no remote origin")}
    try:
        fetched = subprocess.run(["git", "fetch", "--prune", "--quiet", "origin"], capture_output=True, text=True,
                                 timeout=FETCH_TIMEOUT, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except subprocess.TimeoutExpired:
        fetch = outcome("failed", f"git fetch did not answer within {FETCH_TIMEOUT} s")
    else:
        fetch = (outcome("done") if fetched.returncode == 0
                 else outcome("failed", first_line(fetched.stderr) or f"git fetch exited with {fetched.returncode}"))
    if fetch["result"] != "done":
        return {"fast_forward": outcome("skipped", "the fetch did not run"), "fetch": fetch}
    return {"fast_forward": fast_forward(), "fetch": fetch}


def fast_forward() -> dict:
    symbolic = subprocess.run(["git", "symbolic-ref", "--short", "-q", "HEAD"], capture_output=True, text=True)
    name = symbolic.stdout.strip() if symbolic.returncode == 0 else None
    if name != process_rules.INTEGRATION:
        return outcome("skipped", f"the checkout is on {name}, not {process_rules.INTEGRATION}" if name
                       else "HEAD is detached")
    upstream = f"origin/{process_rules.INTEGRATION}"
    if not git_ok("rev-parse", "--verify", "--quiet", f"{upstream}^{{commit}}"):
        return outcome("skipped", f"no {upstream}")
    changes = len([line for line in git("status", "--porcelain").splitlines() if line])
    if changes:
        return outcome("skipped", f"{changes} uncommitted change(s): nothing is merged into a dirty tree")
    behind, ahead = ahead_behind(upstream, process_rules.INTEGRATION)
    if not behind:
        return outcome("up-to-date", f"{process_rules.INTEGRATION} is {ahead} commit(s) ahead of {upstream}" if ahead else None)
    if ahead:
        return outcome("failed", f"{process_rules.INTEGRATION} and {upstream} have diverged ({ahead} ahead, {behind} "
                                 "behind); nothing is merged")
    merged = subprocess.run(["git", "merge", "--ff-only", "--quiet", upstream], capture_output=True, text=True)
    if merged.returncode != 0:
        return outcome("failed", first_line(merged.stderr) or f"git merge --ff-only exited with {merged.returncode}")
    return outcome("done", f"{behind} commit(s) from {upstream}")


def ahead_behind(base: str, ref: str) -> tuple[int, int]:
    """(commits of `base` not in `ref`, commits of `ref` not in `base`): how far `ref` is behind and ahead."""
    left, right = git("rev-list", "--left-right", "--count", f"{base}...{ref}").split()
    return int(left), int(right)


def develop_counts() -> dict | None:
    upstream = f"origin/{process_rules.INTEGRATION}"
    if not all(git_ok("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}") for ref in (process_rules.INTEGRATION, upstream)):
        return None
    behind, ahead = ahead_behind(upstream, process_rules.INTEGRATION)
    return {"ahead": ahead, "behind": behind}


def relative(path: str, main: Path | None) -> str:
    """A worktree's path relative to the main worktree (`.` for it): the same in every clone and on a CI runner."""
    return os.path.relpath(Path(path).resolve(), main) if main else path


def read_worktrees() -> tuple[list[dict], Path | None]:
    """`git worktree list --porcelain`, in its order, and the main worktree (the first entry); paths are relative
    to it; `uncommitted` is `None` when the directory is missing."""
    top = Path(git("rev-parse", "--show-toplevel")).resolve()
    found: list[dict] = []
    main: Path | None = None
    entry: dict | None = None
    for line in git("worktree", "list", "--porcelain").splitlines() + [""]:
        if line.startswith("worktree "):
            entry = {"branch": None, "current": False, "head": None, "locked": False,
                     "path": line.removeprefix("worktree "), "prunable": False, "uncommitted": None}
        elif entry is None:
            continue
        elif line.startswith("HEAD "):
            entry["head"] = line.removeprefix("HEAD ")[:8]
        elif line.startswith("branch "):
            entry["branch"] = line.removeprefix("branch refs/heads/")
        elif line.startswith("locked"):
            entry["locked"] = True
        elif line.startswith("prunable"):
            entry["prunable"] = True
        elif not line:
            path = Path(entry["path"])
            main = main or path.resolve()
            entry["current"] = path.resolve() == top
            entry["path"] = relative(entry["path"], main)
            if path.is_dir():
                status = subprocess.run(["git", "-C", str(path), "status", "--porcelain"], capture_output=True, text=True)
                if status.returncode == 0:
                    entry["uncommitted"] = len([row for row in status.stdout.splitlines() if row])
            found.append(entry)
            entry = None
    return found, main


def read_work(github: dict) -> dict:
    """The work in progress (core ADR-0099, FR-60): worktrees, local work branches, open pull requests and the
    clean-up list of clean_merged.py's rules. Reads only; GitHub's parts are `None` with `reason` when unread."""
    trees, main = read_worktrees()
    tree_of = {tree["branch"]: tree["path"] for tree in trees if tree["branch"]}
    pulls = getattr(github, "pulls", None)
    open_pulls = sorted((pulls or {}).get("open") or [], key=lambda p: -int(p.get("number") or 0))  # newest first
    open_by_head: dict[str, int] = {}
    for pull in open_pulls:
        open_by_head.setdefault(pull.get("headRefName") or "", int(pull.get("number") or 0))
    reasons: list[str] = []
    try:
        local: dict | None = cleanup_rules.local_branches()
    except cleanup_rules.Unavailable as error:  # unknown is never read as no work branches
        local = None
        reasons.append(f"the local branches could not be read: {error}")
    branches: list[dict] = []
    for name, (_, gone) in sorted((local or {}).items()):
        if name in PROTECTED:
            continue
        parsed = process_rules.parse_branch(name)
        base = base_ref(process_rules.branch_base(parsed[0]) if parsed else process_rules.INTEGRATION)
        behind, ahead = ahead_behind(base, name) if base else (None, None)
        branches.append({"ahead": ahead, "base": base, "behind": behind, "gone": gone, "name": name,
                         "pull_request": open_by_head.get(name), "worktree": tree_of.get(name)})
    work = {"branches": branches if local is not None else None, "cleanup": None, "pull_requests": None,
            "reason": None, "worktrees": trees}
    if pulls is None:
        work["reason"] = "; ".join(reasons + [f"GitHub was not read: {github.get('reason') or 'unknown'}"])
        return work
    behind_of = {entry["name"]: entry["behind"] for entry in branches}
    work["pull_requests"] = [{"base": pull.get("baseRefName"), "behind": behind_of.get(pull.get("headRefName")),
                              "checks": checks(pull.get("statusCheckRollup") or []), "draft": bool(pull.get("isDraft")),
                              "head": pull.get("headRefName"), "number": pull.get("number"), "title": pull.get("title")}
                             for pull in open_pulls]
    if pulls.get("recent") is None:
        reasons.append(pulls.get("reason") or "the recent pull requests were not read")
    elif local is not None:
        work["cleanup"], unread = read_cleanup(pulls["recent"], local, main)
        reasons += [unread] if unread else []
    work["reason"] = "; ".join(reasons) or None
    return work


def read_cleanup(recent: list, local: dict, main: Path | None) -> tuple[list[dict] | None, str | None]:
    """Worktrees and local branches whose pull request ended, by `clean_merged.plan` (remote branches are not
    this checkout's work); nothing is deleted."""
    heads: dict[str, list] = {}
    for pull in sorted(recent, key=lambda p: -int(p.get("number") or 0)):
        if pull.get("headRefName") and pull.get("state"):
            heads.setdefault(pull["headRefName"], []).append(cleanup_rules.Pull(
                int(pull["number"]), pull["state"], pull["headRefName"], pull.get("headRefOid") or ""))
    try:
        plan = cleanup_rules.plan(heads, local, {}, cleanup_rules.worktrees(), git("rev-parse", "--show-toplevel"),
                                  git("branch", "--show-current") or None, "origin")
    except cleanup_rules.Unavailable as error:  # unknown is never read as nothing to clean up
        return None, f"the clean-up list could not be read: {error}"
    removed = {branch: relative(path, main) for path, branch in plan.remove_worktree}
    return [{"branch": branch, "pull_request": heads[branch][0].number, "state": heads[branch][0].state.lower(),
             "worktree": removed.get(branch)} for branch, _ in plan.delete_local], None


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
    if branch["type"] == "feat" and context.base:  # products and core alike (core ADR-0044); no base: gate base-missing
        # the roadmap of develop, not of the branch: a row that travels with its work gives the item no Jira ticket
        # while it is worked on (core ADR-0109)
        if context.base_issues is None:
            gates.append(gate("not-in-roadmap", "specify", "there is no docs/roadmap.md on develop: plan the feature "
                              "with af-roadmap first"))
        elif branch["issue"] not in context.base_issues:
            gates.append(gate("not-in-roadmap", "specify", f"issue #{branch['issue']} is in no roadmap item on "
                              "develop; land its row on develop with af-roadmap (a lean pull request) first"))
    gates += issue_gates(state, items)
    deferred = state["github"]["open_deferred"]
    if deferred:  # products and core (core ADR-0054, ADR-0059)
        gates.append(gate("deferred-findings", "stage", f"{deferred} open deferred-findings issue(s): resolve each "
                          "finding (fixed, closed with a reason, or moved to a named item of the next stage) before "
                          "af-roadmap moves the stage (core ADR-0054, ADR-0059)"))
    drift = (state["github"].get("consistency") or {}).get("drift") or []
    if drift:  # products and core (core ADR-0076); release.py prepare runs the same check and refuses
        first = drift[0]
        more = f" (and {len(drift) - 1} more)" if len(drift) > 1 else ""
        gates.append(gate("consistency", "stage", f"{len(drift)} drift(s) between the roadmap or the registers and "
                          f"GitHub, which also block a release: {first['kind']} {first['subject']}: {first['problem']}; "
                          f"fix: {first['fix']}{more} (python3 scripts/ci/check_consistency.py, core ADR-0076)"))
    if feature and feature["artefacts"]["tasks"] and feature["tasks"]["total"] and feature["tasks"]["done"] == feature["tasks"]["total"]:
        review = feature["review"]
        if not review or not review["covers_head"]:
            gates.append(gate("review-missing", "pr", "no review round covers HEAD; run af-code-review"))
        elif review["blocking"]:
            gates.append(gate("review-blocking", "pr", f"open P0/P1 finding(s) {', '.join(review['blocking'])} in round {review['round']}"))
    withdrawn = state["github"].get("withdrawn")
    if withdrawn:  # products and core (core FR-51, ADR-0082): stops a parallel session's pull request
        more = f" (and {withdrawn['more']} more signal(s))" if withdrawn["more"] else ""
        reason = (f"the work on issue #{withdrawn['issue']} is withdrawn: {withdrawn['detail']}{more}; do not open or "
                  "merge its pull request, a change of mind is a new intake (core ADR-0082)")
        gates.append(gate("withdrawn", "pr", reason))
        gates.append(gate("withdrawn-merge", "merge", reason))
    todo = setup_todo(state)
    if todo:  # products and core (core ADR-0101): unknown never closes it
        first = todo[0]
        gates.append(gate("setup-incomplete", "new-work", f"{len(todo)} setup step(s) todo; first: {first['id']} "
                          f"({first['actor']}): {first['reason']}; see {first['runbook']} (af-setup resumes there, "
                          "core ADR-0101)"))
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
    if state["profile"]["kind"] == "product" and context.unpushed:  # main is af-setup's check, not the router's (#568)
        return "bootstrap", [step(BOOTSTRAP.as_posix(), "no origin/develop: the maintainer runs the first push of develop "
                                  "and main once (runbook step 5; a clone that never fetched: git fetch origin) before any other step")]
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
    withdrawn = github.get("withdrawn")
    if withdrawn:  # merged code wins (the step above); otherwise the work stops here (core FR-51, ADR-0082)
        return "withdrawn", [step("af-factory", f"the work on issue #{withdrawn['issue']} is withdrawn ({withdrawn['detail']}): "
                                  "stop on this branch and switch to develop; af-pr and af-merge refuse it, and a change "
                                  "of mind is a new intake (gates withdrawn, withdrawn-merge)")]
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
    waiting for the maintainer and, in a product, a missing docs/product.md and a core lock from a dirty core;
    first, the alarm of a reopened withdrawn issue."""
    return (reopened_step(state) + tracker_warning_step(state) + bugs_step(state) + deferred_step(state)
            + decisions_step(state) + product_step(state) + core_lock_step(state))


def tracker_alarm_step(state: dict) -> list[dict]:
    """The alarms of the latest tracker-sync run, the first entry of `next` on every step: a person must act
    (core ADR-0081, FR-57). A run whose report cannot be read is named too: its alarms are unknown, never none."""
    tracker = state["github"].get("tracker")
    if not tracker:
        return []
    run = tracker.get("run") or {}
    where = f" (run {run.get('number')}: {run.get('url')})" if run else ""
    if tracker.get("alarms") is None:
        if not run:  # no workflow or no finished run: the bot has not run, so it raised nothing
            return []
        return [step("af-factory", f"tracker-sync's alarms are unknown{where}: {tracker.get('reason')}; check Jira "
                     "(python3 scripts/tracker_read.py check) or read the run")]
    alarms = tracker["alarms"]
    if not alarms:
        return []
    return [step("af-factory", f"alarm: tracker-sync reports {len(alarms)} alarm(s) a person must act on{where}; "
                 f"first: {alarms[0]} (core ADR-0081)")]


def develop_alarm_step(state: dict) -> list[dict]:
    """A red `develop`: an alarm, the first entry of `next` with the tracker's (core ADR-0099)."""
    develop = state["github"].get("develop") or {}
    if develop.get("checks") != "failure":
        return []
    return [step("af-factory", f"alarm: the checks of {process_rules.INTEGRATION} at {develop['sha']} fail "
                 f"({', '.join(develop['failed'])}); fix {process_rules.INTEGRATION} before new work (core ADR-0099)")]


def leading_alarms(state: dict) -> list[dict]:
    """The alarms that lead `next` on every step (core ADR-0081, FR-57, ADR-0099)."""
    return tracker_alarm_step(state) + develop_alarm_step(state)


def alarm_steps(state: dict) -> list[dict]:
    """The alarms a person must act on first: those leading `next` and a reopened withdrawn issue (core ADR-0082),
    which `next` names beside the next work on `develop`."""
    return leading_alarms(state) + reopened_step(state)


def tracker_warning_step(state: dict) -> list[dict]:
    """The warnings of the latest tracker-sync run: tickets nobody can take, unreadable registers (core FR-53)."""
    warnings = (state["github"].get("tracker") or {}).get("warnings") or []
    if not warnings:
        return []
    return [step("af-factory", f"tracker-sync warns about {len(warnings)} thing(s) in Jira; first: {warnings[0]} "
                 "(python3 scripts/tracker_read.py report)")]


def reopened_step(state: dict) -> list[dict]:
    """Withdrawn issues someone reopened: an alarm; the work stays withdrawn (core FR-51, ADR-0082)."""
    reopened = state["github"].get("reopened") or []
    if not reopened:
        return []
    names = ", ".join(f"#{issue['number']}" for issue in reopened)
    return [step("af-factory", f"alarm: withdrawn issue(s) {names} reopened; the work stays withdrawn (af-pr and "
                 "af-merge refuse it); a change of mind is a new intake – close the issue again as not planned "
                 "(core ADR-0082)")]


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


def collect(offline: bool, github: Callable[[dict, bool], dict] | None = None, synced: dict | None = None) -> dict:
    """The state document. `github` reads the GitHub part (default `read_github`); the dashboard's
    local mode passes a cached reader so `gh` runs at most once a minute (core ADR-0062). `synced` is the
    result of `sync()`, which only `main()` runs: without it the document says the sync did not run."""
    if not git_ok("rev-parse", "--is-inside-work-tree"):
        raise NotARepository("not a git repository")
    profile = read_profile()
    stage, roadmap, items = read_roadmap(profile)
    branch, context = read_branch()
    if branch["type"] == "hotfix":
        read_hotfix(branch, context, offline)
    github_facts = (github or read_github)(branch, offline)
    state = {
        "branch": branch,
        "decisions": read_decisions(),
        "feature": read_feature(branch, context),
        "github": github_facts,
        "profile": profile,
        "requirements": read_requirements(),
        "roadmap": roadmap,
        "schema": SCHEMA,
        "sources": read_sources(profile),
        "stage": stage,
        "sync": {**(synced or not_synced(offline)), "develop": develop_counts()},
        "work": read_work(github_facts),
    }
    state["setup"] = compute_setup(state)
    state["gates"] = compute_gates(state, items, context)
    state["step"], state["next"] = compute_step(state, context)
    # before any step, on every branch (core FR-57, ADR-0099); then the setup on develop or main (core ADR-0101)
    state["next"] = leading_alarms(state) + setup_step(state) + state["next"]
    return state


def text(state: dict) -> str:
    stage = state["stage"]["current"] or f"– ({state['stage']['reason']})"
    lines = [f"Profile: {state['profile']['kind']} {state['profile']['product'] or ''}".rstrip(),
             f"Stage: {stage}",
             f"Branch: {state['branch']['name'] or '(detached)'}",
             sync_line(state["sync"]),
             f"Step: {state['step']}"]
    lines += [f"Next: {entry['run']} – {entry['why']}" for entry in state["next"]]
    lines += setup_lines(state)
    lines += [f"Gate {entry['id']} (blocks {entry['blocks']}): {entry['reason']}" for entry in state["gates"]]
    github = state["github"]
    lines.append("GitHub: " + ("available" if github["available"] else f"unavailable ({github['reason']})"))
    return "\n".join(lines) + "\n"


def sync_line(synced: dict) -> str:
    fetch, forward, develop = synced["fetch"], synced["fast_forward"], synced.get("develop")
    if fetch["result"] == "skipped":
        line = f"Sync: skipped ({fetch['reason']})"
    elif fetch["result"] == "failed":
        line = f"Sync: the fetch failed ({fetch['reason']}); {process_rules.INTEGRATION} not moved"
    elif forward["result"] == "done":
        line = f"Sync: fetched origin; {process_rules.INTEGRATION} fast-forwarded ({forward['reason']})"
    elif forward["result"] == "up-to-date":
        line = f"Sync: fetched origin; {process_rules.INTEGRATION} is up to date" + (f" ({forward['reason']})" if forward["reason"] else "")
    else:
        line = f"Sync: fetched origin; {process_rules.INTEGRATION} not moved: {forward['reason']}"
    if develop and develop["behind"] and forward["result"] != "done":
        line += f"; {process_rules.INTEGRATION} is {develop['behind']} commit(s) behind origin/{process_rules.INTEGRATION}"
    return line


def brief(state: dict) -> str:
    """The analysis facts for the greeting (core ADR-0099, FR-59): only what changed or needs attention; the
    stage only when a gate that blocks it is closed, the epic only when an epic gate is closed."""
    lines = [sync_line(state["sync"])]
    alarms = alarm_steps(state)
    lines += [f"Alarm: {entry['why']}" for entry in alarms]
    develop = state["github"].get("develop") or {}
    if state["github"]["available"] and develop.get("checks") is None:
        lines.append(f"Develop checks: unknown ({develop.get('reason')})")
    work, github = state["work"], state["github"]
    branch = state["branch"]
    lines.append(f"Here: {branch['name'] or '(detached)'}, step {state['step']}"
                 + (f", {branch['uncommitted']} uncommitted change(s)" if branch["uncommitted"] else ""))
    trees = {tree["path"]: tree for tree in work["worktrees"]}
    for entry in work["branches"] or []:
        if entry["name"] == branch["name"]:
            continue
        facts = [f"ahead {entry['ahead']}, behind {entry['behind']} of {entry['base']}" if entry["base"] else "no base"]
        if entry["gone"]:
            facts.append("upstream gone")
        if entry["pull_request"]:
            facts.append(f"pull request #{entry['pull_request']}")
        tree = trees.get(entry["worktree"] or "")
        if tree:
            changes = f", {tree['uncommitted']} uncommitted" if tree["uncommitted"] else ""
            facts.append(f"worktree {tree['path']}{changes}")
        lines.append(f"Work: {entry['name']} – {'; '.join(facts)}")
    for tree in work["worktrees"]:
        if not tree["branch"] and not tree["current"]:
            lines.append(f"Work: worktree {tree['path']} – detached at {tree['head']}")
        if tree["prunable"]:
            lines.append(f"Work: worktree {tree['path']} – its directory is gone (git worktree prune)")
    for pull in work["pull_requests"] or []:
        facts = [pull["head"] or "?", f"checks {pull['checks']}"]
        if pull["draft"]:
            facts.append("draft")
        if pull["behind"]:
            facts.append(f"{pull['behind']} behind {pull['base']}")
        lines.append(f"Pull request: #{pull['number']} {pull['title']} ({', '.join(facts)})")
    for entry in work["cleanup"] or []:
        where = f"; worktree {entry['worktree']}" if entry["worktree"] else ""
        lines.append(f"Clean up: {entry['branch']} (#{entry['pull_request']} {entry['state']}{where}; "
                     "python3 scripts/clean_merged.py)")
    if work["reason"]:
        lines.append(f"Work not read: {work['reason']}")
    if github["open_bugs"]:
        lines.append(f"Bugs: {github['open_bugs']} open")
    if github["open_deferred"]:
        lines.append(f"Deferred findings: {github['open_deferred']} open issue(s)")
    pending = state["decisions"]["adrs"] + state["decisions"]["requirements"]
    if pending:
        lines.append(f"Decisions: {', '.join(pending)} proposed")
    lines += setup_lines(state)
    lines += [f"Gate {entry['id']} (blocks {entry['blocks']}): {entry['reason']}" for entry in state["gates"]]
    closed = {entry["id"]: entry["blocks"] for entry in state["gates"]}
    if STAGE_BLOCK in closed.values():
        stage = state["stage"]["current"] or f"– ({state['stage']['reason']})"
        lines.append(f"Stage: {stage} (a closed gate blocks the stage move)")
    epic = state["roadmap"]["epic"]
    if any(gate_id in closed for gate_id in EPIC_GATES):
        lines.append(f"Epic: {epic['id']} (#{epic['issue']})" if epic and epic["issue"] else
                     f"Epic: {epic['id'] if epic else 'none in Now'}")
    lines += [f"Next: {entry['run']} – {entry['why']}" for entry in state["next"] if entry not in alarms]
    if not github["available"]:
        lines.append(f"GitHub: unavailable ({github['reason']})")
    return "\n".join(lines) + "\n"


HOOK_FORMATS = ("claude", "copilot")
HOOK_HEADER = ("AI Factory state at the session start (read offline by the start hook; the first run of the "
               "af-factory router brings develop up to date and reads GitHub):")
STDIN_WAIT = 1.0  # seconds a start hook waits for its input on stdin


class HookArgumentError(Exception):
    """A command-line error while serving a start hook."""


class HookParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise HookArgumentError(message)


def build_parser(parser_class: type[argparse.ArgumentParser] = argparse.ArgumentParser) -> argparse.ArgumentParser:
    parser = parser_class(description=__doc__.splitlines()[0])
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true", help="print the state document (schema 3)")
    output.add_argument("--brief", action="store_true", help="print the analysis facts for the greeting (core ADR-0099)")
    parser.add_argument("--format", choices=HOOK_FORMATS,
                        help="print --brief as the start-hook output of this tool; never fails (core ADR-0090)")
    parser.add_argument("--offline", action="store_true", help="do not fetch, fast-forward or call gh")
    parser.add_argument("--root", type=Path, default=Path("."), help="repository root (default: .)")
    return parser


def hook_format(argv: list[str]) -> str | None:
    """The tool named by `--format`, "" for an unknown or missing value, None without `--format`."""
    for index, word in enumerate(argv):
        if word == "--format":
            value = argv[index + 1] if index + 1 < len(argv) else ""
        elif word.startswith("--format="):
            value = word.split("=", 1)[1]
        else:
            continue
        return value if value in HOOK_FORMATS else ""
    return None


def hook_input() -> dict:
    """The start hook's input object from stdin, or {} (a terminal, nothing within STDIN_WAIT, not JSON)."""
    try:
        if sys.stdin is None or sys.stdin.isatty():
            return {}
    except (OSError, ValueError):
        return {}
    box: list[str] = []
    reader = threading.Thread(target=lambda: box.append(sys.stdin.read()), daemon=True)
    reader.start()
    reader.join(STDIN_WAIT)
    try:
        data = json.loads(box[0]) if box and box[0].strip() else {}
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def hook_output(form: str, text: str) -> dict:
    if form == "claude":
        return {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}
    return {"additionalContext": text}


def hook_main(argv: list[str], form: str) -> int:
    """Serve a start hook (`--format`): valid output and exit 0 whatever happens (spec 464 FR-004, FR-005)."""
    if not form:
        print("{}")  # an unknown tool: the empty object is a valid no-op for both start hooks
        return 0
    if form == "copilot" and hook_input().get("source") == "resume":
        print("{}")  # a resumed session keeps its context (spec 464 research R3)
        return 0
    try:
        args = build_parser(HookParser).parse_args(argv)
        if args.json:
            raise HookArgumentError("--format cannot be combined with --json")
        text = f"{HOOK_HEADER}\n{brief(read_state(args.root, args.offline))}"
    except Exception as error:  # noqa: BLE001 – a start hook never fails a session (core ADR-0090)
        message = getattr(error, "strerror", None) or str(error) or type(error).__name__
        text = f"{HOOK_HEADER}\nState not read: {message}\n"
    print(json.dumps(hook_output(form, text), ensure_ascii=False))
    return 0


class CannotEnter(Exception):
    """The repository root given by --root cannot be entered."""


def read_state(root: Path, offline: bool) -> dict:
    """Enter the repository, sync it (core ADR-0099) and read its state: the command line's one path,
    shared by the plain run and the start hooks (raises CannotEnter when `root` cannot be entered)."""
    try:
        os.chdir(root)
    except OSError as error:
        raise CannotEnter(f"cannot enter {root}: {error.strerror}") from error
    synced = None
    if git_ok("rev-parse", "--is-inside-work-tree") and PROFILE.is_file():  # else collect() says why it stops
        synced = sync(offline)
    return collect(offline, synced=synced)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    form = hook_format(argv)
    if form is not None:
        return hook_main(argv, form)
    args = build_parser().parse_args(argv)
    try:
        state = read_state(args.root, args.offline)
    except (CannotEnter, NotARepository, process_rules.QuotedPath) as error:
        print(f"factory status: {error}", file=sys.stderr)
        return 2
    except FileNotFoundError as error:
        if error.filename != "git":
            raise
        print("factory status: git is not installed", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(state, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(brief(state) if args.brief else text(state), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
