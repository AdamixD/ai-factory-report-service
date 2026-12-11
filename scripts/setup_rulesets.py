#!/usr/bin/env python3
"""Protect `develop` and `main` with GitHub rulesets (core ADR-0089, spec 467).

Run by the repository administrator after the bootstrap push (the product's `docs/runbooks/bootstrap.md`,
step 6) and in core by the maintainer (`docs/runbooks/merge-train.md`, section Rulesets):

    uv run --no-project --with pyyaml==6.0.4 python scripts/setup_rulesets.py [--repo <owner>/<name>]
                                                                         [--dry-run] [--disable [develop|main]]

It creates, or updates in place, one ruleset per branch – `ai-factory: develop` and `ai-factory: main` –
active, without a bypass actor: no deletion, no force push, changes only through a pull request (no required
approvals; `develop` squash only, `main` merge commit and squash) and the required checks, strict "up to date"
on `develop` only (a release head may lack `main`'s tip, ADR-0066). No "restrict creations" and the checks are
not enforced on creation, so a bootstrap push still creates both branches (ADR-0042).

The required checks are derived from `.github/workflows/`: every job of every workflow triggered by
`pull_request` whose filters admit every pull request into the branch (ADR-0061: a job skipped by `if:`
reports and passes). A workflow with `paths:` or `paths-ignore:` under `on:`, or a job whose check name is not
known before it runs, is refused before any call to GitHub. A re-run with nothing changed changes nothing; a
re-run after a workflow added or removed a job updates the rulesets. `--disable` sets the enforcement of one
ruleset (or both) to disabled for the emergency step and changes nothing else; a plain run enables it again.
`--dry-run` only reads. On a plan without rulesets it says so and exits 0: the convention of ADR-0002 applies.

GitHub is called only through the administrator's signed-in `gh`; the script never handles a token.
Exit codes: 0 done, dry run or no rulesets on the plan; 1 GitHub refused or failed; 2 usage, PyYAML missing or
workflows refused (nothing written).
"""
from __future__ import annotations

import argparse
import itertools
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable

try:
    import yaml
except ImportError:  # core's scripts are standard library only; this one needs a YAML parser (spec 467, Q3)
    yaml = None

COMMAND = "uv run --no-project --with pyyaml==6.0.4 python scripts/setup_rulesets.py"
BRANCHES = ("develop", "main")
MERGE_METHODS = {"develop": ["squash"], "main": ["merge", "squash"]}
STRICT = {"develop": True, "main": False}  # main: the release head may lack main's tip (ADR-0066)
ACTIONS_APP = 15368  # the GitHub Actions app: only its check runs satisfy a required check
WORKFLOWS = Path(".github/workflows")
NEEDED_TYPES = {"opened", "synchronize"}  # a pull_request trigger without these misses new heads
GH_TIMEOUT = 60

Runner = Callable[[list[str], "str | None"], "tuple[int, str, str]"]


class Refused(Exception):
    """The workflows or the arguments do not allow a safe ruleset (exit 2, nothing written)."""


class Failed(Exception):
    """GitHub refused or failed, or `gh` is missing (exit 1)."""


class ApiError(Failed):
    def __init__(self, status: int | None, message: str) -> None:
        super().__init__(message)
        self.status = status


def ruleset_name(branch: str) -> str:
    return f"ai-factory: {branch}"


# --- the required checks -------------------------------------------------------------------------------------

def triggers(workflow: dict) -> dict:
    """`on:` as a mapping of event -> its filters (PyYAML reads a bare `on` key as True)."""
    on = workflow.get("on", workflow.get(True))
    if isinstance(on, str):
        return {on: None}
    if isinstance(on, list):
        return {event: None for event in on if isinstance(event, str)}
    return on if isinstance(on, dict) else {}


def pattern(glob: str) -> re.Pattern[str]:
    """GitHub's filter pattern: `**` any run, `*` any run without `/`, `?` and `+` quantify, `[...]` a class."""
    out, index = "", 0
    while index < len(glob):
        char = glob[index]
        if glob.startswith("**", index):
            out, index = out + ".*", index + 2
            continue
        if char == "*":
            out += "[^/]*"
        elif char in "?+":
            out += char
        elif char == "[":
            end = glob.find("]", index)
            if end == -1:
                out += re.escape(char)
            else:
                out, index = out + glob[index:end + 1], end + 1
                continue
        else:
            out += re.escape(char)
        index += 1
    return re.compile(out)


def matches(glob: str, name: str) -> bool:
    try:
        return pattern(glob).fullmatch(name) is not None
    except re.error:
        return glob == name


def as_list(value) -> list:
    if value is None:
        return []
    return [value] if isinstance(value, str) else list(value)


def admits(filters: dict, branch: str) -> bool:
    """Whether a pull_request trigger's branch filters admit pull requests into `branch` (later `!` wins)."""
    if "branches" in filters:
        admitted = False
        for glob in as_list(filters["branches"]):
            glob = str(glob)
            if glob.startswith("!"):
                admitted = admitted and not matches(glob[1:], branch)
            elif matches(glob, branch):
                admitted = True
        return admitted
    return not any(matches(str(glob), branch) for glob in as_list(filters.get("branches-ignore")))


def job_checks(source: str, job_id: str, job, refusals: list[str]) -> list[str]:
    """The check names a job reports, as GitHub names them; a refusal when they are not known before the run."""
    where = f"{source}: job {job_id}"
    if not isinstance(job, dict):
        refusals.append(f"{where} is not a mapping")
        return []
    if "uses" in job:
        refusals.append(f"{where} calls a reusable workflow: its checks are named at run time")
        return []
    name = job.get("name", job_id)
    if not isinstance(name, (str, int, float)) or "${{" in str(name):
        refusals.append(f"{where} has a name computed at run time")
        return []
    name = str(name)
    matrix = (job.get("strategy") or {}).get("matrix") if isinstance(job.get("strategy"), dict) else None
    if matrix is None:
        return [name]
    fixed = isinstance(matrix, dict) and all(
        key not in ("include", "exclude") and isinstance(values, list) and values
        and all(isinstance(value, (str, int, float)) and not isinstance(value, bool) and "${{" not in str(value)
                for value in values)
        for key, values in matrix.items())
    if not fixed:
        refusals.append(f"{where} has a matrix that is not fixed lists of values (include, exclude, expressions)")
        return []
    return [f"{name} ({', '.join(str(value) for value in combination)})"
            for combination in itertools.product(*matrix.values())]


def derive(directory: Path) -> tuple[dict[str, list[str]], list[str]]:
    """Required check names per branch, and notes; raises Refused with every refusal found."""
    checks: dict[str, set[str]] = {branch: set() for branch in BRANCHES}
    notes: list[str] = []
    refusals: list[str] = []
    files = sorted(list(directory.glob("*.yml")) + list(directory.glob("*.yaml"))) if directory.is_dir() else []
    for path in files:
        source = path.as_posix()
        try:
            workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (yaml.YAMLError, OSError, UnicodeDecodeError) as error:
            refusals.append(f"{source} cannot be read as YAML: {error}")
            continue
        if not isinstance(workflow, dict):
            refusals.append(f"{source} is not a workflow mapping")
            continue
        events = triggers(workflow)
        filtered = sorted(event for event, filters in events.items()
                          if isinstance(filters, dict) and ("paths" in filters or "paths-ignore" in filters))
        if filtered:  # ADR-0061: CI skips inside jobs, never by a path filter under `on:`
            refusals.append(f"{source} has paths: or paths-ignore: under on: ({', '.join(filtered)}); "
                            "a required check from it may never report (ADR-0061)")
            continue
        if "pull_request" not in events:
            continue
        filters = events["pull_request"] if isinstance(events["pull_request"], dict) else {}
        types = as_list(filters.get("types"))
        if types and not NEEDED_TYPES <= set(types):
            notes.append(f"{source}: pull_request types leave out opened or synchronize; its jobs are not required")
            continue
        admitted = [branch for branch in BRANCHES if admits(filters, branch)]
        names: list[str] = []
        for job_id, job in (workflow.get("jobs") or {}).items():
            names.extend(job_checks(source, str(job_id), job, refusals))
        for branch in admitted:
            checks[branch].update(names)
    if refusals:
        raise Refused("the rulesets would require checks that may never report:\n  " + "\n  ".join(refusals))
    return {branch: sorted(names) for branch, names in checks.items()}, notes


# --- the rulesets -------------------------------------------------------------------------------------------

def desired(branch: str, checks: list[str], enforcement: str = "active") -> dict:
    """The ruleset of ADR-0089 for one branch (specs/467-rulesets/data-model.md)."""
    rules: list[dict] = [
        {"type": "deletion"},
        {"type": "non_fast_forward"},
        {"type": "pull_request", "parameters": {
            "allowed_merge_methods": MERGE_METHODS[branch],
            "dismiss_stale_reviews_on_push": False,
            "require_code_owner_review": False,
            "require_last_push_approval": False,
            "required_approving_review_count": 0,
            "required_review_thread_resolution": False,
        }},
    ]
    if checks:  # an empty list is not sent: the pull request rule still holds
        rules.append({"type": "required_status_checks", "parameters": {
            "do_not_enforce_on_create": True,
            "required_status_checks": [{"context": name, "integration_id": ACTIONS_APP} for name in checks],
            "strict_required_status_checks_policy": STRICT[branch],
        }})
    return {
        "name": ruleset_name(branch),
        "target": "branch",
        "enforcement": enforcement,
        "bypass_actors": [],
        "conditions": {"ref_name": {"include": [f"refs/heads/{branch}"], "exclude": []}},
        "rules": rules,
    }


def status_checks(parameters: dict) -> list[tuple[str, int | None]]:
    return sorted((entry.get("context"), entry.get("integration_id"))
                  for entry in parameters.get("required_status_checks") or [])


def differences(current: dict, wanted: dict) -> list[str]:
    """What differs in the fields the script writes; fields GitHub adds or defaults are ignored."""
    changed = []
    for field in ("target", "enforcement"):
        if current.get(field) != wanted[field]:
            changed.append(f"{field} {current.get(field)} -> {wanted[field]}")
    if current.get("bypass_actors"):
        changed.append("bypass actors removed")
    refs = (current.get("conditions") or {}).get("ref_name") or {}
    wanted_refs = wanted["conditions"]["ref_name"]
    if sorted(refs.get("include") or []) != wanted_refs["include"] or sorted(refs.get("exclude") or []):
        changed.append("target branch")
    found = {rule.get("type"): rule.get("parameters") or {} for rule in current.get("rules") or []}
    wanted_rules = {rule["type"]: rule.get("parameters") or {} for rule in wanted["rules"]}
    for kind in sorted(set(found) - set(wanted_rules)):
        changed.append(f"rule {kind} removed")
    for kind, parameters in wanted_rules.items():
        if kind not in found:
            changed.append(f"rule {kind} added")
            continue
        have = found[kind]
        for key, value in parameters.items():
            if key == "required_status_checks":
                before = {name for name, _ in status_checks(have)}
                after = {entry["context"] for entry in value}
                if status_checks(have) != status_checks(parameters):
                    delta = [f"+{name}" for name in sorted(after - before)] + [f"-{name}" for name in sorted(before - after)]
                    changed.append(f"required checks ({', '.join(delta) or 'app'})")
            elif key == "allowed_merge_methods":
                if sorted(have.get(key) or []) != sorted(value):
                    changed.append(f"merge methods {sorted(have.get(key) or [])} -> {sorted(value)}")
            elif have.get(key) != value:
                changed.append(f"{kind}.{key} {have.get(key)} -> {value}")
    return changed


def covers(ruleset: dict, branch: str, default: str | None) -> bool:
    """Whether a ruleset's branch condition takes `branch` (`~DEFAULT_BRANCH` only the default branch).

    Only for the note about other rulesets: it matches patterns (`refs/heads/*`) and the `~` names in
    `exclude` too. The setup list's `rulesets` step (`factory_status.py`, spec 513) decides on exact refs,
    which is all the two rulesets written here use, so both read them alike."""
    refs = (ruleset.get("conditions") or {}).get("ref_name") or {}
    ref = f"refs/heads/{branch}"

    def named(glob: str) -> bool:
        return glob == "~ALL" or (glob == "~DEFAULT_BRANCH" and branch == default) or (
            glob.startswith("refs/") and matches(glob, ref))
    return not any(named(glob) for glob in refs.get("exclude") or []) and any(
        named(glob) for glob in refs.get("include") or [])


# --- GitHub through gh ----------------------------------------------------------------------------------------

def run_gh(args: list[str], stdin: str | None = None) -> tuple[int, str, str]:
    try:
        done = subprocess.run(["gh", *args], input=stdin, capture_output=True, text=True, timeout=GH_TIMEOUT)
    except FileNotFoundError:
        raise Failed("gh is not installed: https://cli.github.com, then `gh auth login`") from None
    except subprocess.TimeoutExpired:
        raise Failed(f"gh {' '.join(args[:3])} did not answer in {GH_TIMEOUT} s") from None
    return done.returncode, done.stdout, done.stderr


class GitHub:
    def __init__(self, runner: Runner, dry_run: bool) -> None:
        self.runner, self.dry_run = runner, dry_run

    def gh(self, args: list[str], body: dict | None = None):
        code, out, err = self.runner(args, None if body is None else json.dumps(body, sort_keys=True))
        if code != 0:
            message = (err or out).strip() or f"gh exited {code}"
            status = re.search(r"\(HTTP (\d{3})\)", message)
            raise ApiError(int(status.group(1)) if status else None, message)
        return json.loads(out) if out.strip() else None

    def api(self, method: str, path: str, body: dict | None = None):
        if method != "GET" and self.dry_run:
            raise AssertionError("a dry run never writes")  # guarded by the callers; kept as a last fence
        args = ["api", "-X", method, "-H", "Accept: application/vnd.github+json", path]
        if body is not None:
            args += ["--input", "-"]
        return self.gh(args, body)


def no_rulesets(error: ApiError, private: bool) -> bool:
    """The plan offers no rulesets (ADR-0002 recorded the 403 on GitHub Free; spec 513 reads 403/404 so too)."""
    if error.status == 403 and "upgrade" in str(error).lower():
        return True
    return private and error.status in (403, 404)


# --- the run --------------------------------------------------------------------------------------------------

def parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="setup_rulesets.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("--repo", help="<owner>/<name>; default: the repository of the working directory")
    parser.add_argument("--dry-run", action="store_true", help="only read and print what would change")
    parser.add_argument("--disable", nargs="?", const="both", choices=(*BRANCHES, "both"),
                        help="emergency: disable the ruleset of one branch (both without a branch)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None, runner: Runner = run_gh, root: Path = Path(".")) -> int:
    try:
        args = parse(argv)
    except SystemExit as stop:
        return 2 if stop.code else 0
    try:
        return run(args, GitHub(runner, args.dry_run), root)
    except Refused as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    except Failed as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


def run(args: argparse.Namespace, github: GitHub, root: Path) -> int:
    checks: dict[str, list[str]] = {}
    if not args.disable:  # the workflows first: a refusal stops before any call to GitHub
        if yaml is None:
            print(f"PyYAML is missing; run:\n  {COMMAND}{' --dry-run' if args.dry_run else ''}", file=sys.stderr)
            return 2
        checks, notes = derive(root / WORKFLOWS)
        print(f"required checks read from {WORKFLOWS.as_posix()}/ of the working tree "
              "(run this on an up-to-date develop):")
        for branch in BRANCHES:
            names = ", ".join(checks[branch]) or "none: no workflow reports on every pull request into it"
            print(f"required checks on {branch} ({len(checks[branch])}): {names}")
        for note in notes:
            print(f"note: {note}")
    view = github.gh(["repo", "view", *([args.repo] if args.repo else []),
                      "--json", "nameWithOwner,isPrivate,defaultBranchRef"])
    repo, private = view["nameWithOwner"], bool(view.get("isPrivate"))
    default = (view.get("defaultBranchRef") or {}).get("name")
    try:
        listed = github.api("GET", f"repos/{repo}/rulesets?includes_parents=true") or []
    except ApiError as error:
        if no_rulesets(error, private):
            print(f"{repo}: the plan offers no rulesets ({error}); the convention of ADR-0002 applies "
                  "(merge train, pre-push hook, CI Through a pull request)")
            return 0
        raise
    ours: dict[str, dict] = {}
    for entry in listed:
        if entry.get("target", "branch") != "branch":
            continue
        own = entry.get("source_type", "Repository") == "Repository"
        branch = next((b for b in BRANCHES if entry.get("name") == ruleset_name(b)), None)
        if own and branch:
            ours[branch] = github.api("GET", f"repos/{repo}/rulesets/{entry['id']}")
        elif entry.get("enforcement") == "active":
            detail = entry if "conditions" in entry else github.api("GET", f"repos/{repo}/rulesets/{entry['id']}")
            covered = [b for b in BRANCHES if covers(detail, b, default)]
            if covered:
                print(f"note: ruleset {entry.get('name')} ({entry.get('id')}) also applies to "
                      f"{' and '.join(covered)}; left as it is")
    if args.disable:
        return disable(args, github, repo, ours)
    for branch in BRANCHES:
        wanted = desired(branch, checks[branch])
        name = wanted["name"]
        if branch not in ours:
            print(f"{name}: create")
            if args.dry_run:
                print(json.dumps(wanted, indent=2))
            else:
                github.api("POST", f"repos/{repo}/rulesets", wanted)
            continue
        changed = differences(ours[branch], wanted)
        if not changed:
            print(f"{name}: unchanged")
            continue
        print(f"{name}: update ({'; '.join(changed)})")
        if args.dry_run:
            print(json.dumps(wanted, indent=2))
        else:
            github.api("PUT", f"repos/{repo}/rulesets/{ours[branch]['id']}", wanted)
    if args.dry_run:
        print("dry run: nothing was changed")
    return 0


def disable(args: argparse.Namespace, github: GitHub, repo: str, ours: dict[str, dict]) -> int:
    branches = BRANCHES if args.disable == "both" else (args.disable,)
    missing = [ruleset_name(branch) for branch in branches if branch not in ours]
    if missing:
        raise Failed(f"no ruleset {' or '.join(missing)} to disable in {repo}")
    for branch in branches:
        name = ruleset_name(branch)
        if ours[branch].get("enforcement") == "disabled":
            print(f"{name}: unchanged (already disabled)")
            continue
        print(f"{name}: disable")
        if not args.dry_run:
            github.api("PUT", f"repos/{repo}/rulesets/{ours[branch]['id']}", {"enforcement": "disabled"})
    print("enable again with a plain run once the emergency is over, and record the end in its issue "
          "(docs/runbooks/merge-train.md, section Rulesets)" if not args.dry_run else "dry run: nothing was changed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
