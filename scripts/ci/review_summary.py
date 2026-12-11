#!/usr/bin/env python3
"""Review summary: the review comment of a pull request (ADR-0041, ADR-0056, ADR-0071, ADR-0072, spec 091, spec 170, spec 355).

Renders the review of a pull request – the record specs/<feature>/review.md on the full path,
the review line of the description (environment variable PR_BODY) on the lean path – into one
comment marked `<!-- af-review -->`: the last round with its kind (`Kind: technical – …`, ADR-0071)
and scope (`Scope: narrow` after round 3),
its findings, the findings settled in earlier rounds and the findings moved to a Bug
(`bug: #<issue>: …`). The same inputs give the same text. With --post the
comment is created, or edited in place when the pull request already has one (`gh api`).

The heading is `AI review: <verdict>` of the last round (ADR-0072): `passed`, `passed with
remarks`, `blocked`, or `no round yet`; the gate line says "gate passed" or "gate failed".
The comment never says the change is approved, and it carries no ADR, FR or NFR IDs and no
justification of itself: it is written for the reader of the pull request.

Only a pull request into develop has a review record (FR-48, ADR-0041); a pull request into main
(--target-branch main) gets the heading `AI review: not needed` and one short line, with no gate
line (Bug #217, ADR-0065):
the hotfix line for a `hotfix/` head (--head-branch; the hotfix's second pull request, reviewed in
its pull request into develop), else the release line. So does a sync pull request from core that
scripts/ci/sync_exemption.py finds exempt (--head-branch; ADR-0064).

Usage: review_summary.py --base REV [--head REV] [--target-branch NAME] [--head-branch NAME]
                         [--gate success|failure|...]
                         [--repo OWNER/NAME] [--server-url URL] [--post --pr N]
Exit code 0 = ok, 1 = posting failed, 2 = usage or git error. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_review_record as record  # noqa: E402
import process_rules  # noqa: E402

MARKER = "<!-- af-review -->"
TITLE = "### AI review"
BOT = "github-actions[bot]"  # the author of the comment this job edits
HEADINGS = {"pass": "passed", "pass with remarks": "passed with remarks", "blocked": "blocked"}
NOT_NEEDED = f"{TITLE}: not needed"


def heading(verdict: str | None) -> str:
    """`### AI review: <state>` from the last round's verdict (ADR-0072)."""
    if verdict is None:
        return f"{TITLE}: no round yet"
    return f"{TITLE}: {HEADINGS.get(verdict, verdict)}"


def gate_line(gate: str) -> str:
    state = {"success": "gate passed", "failure": "gate failed"}.get(gate, f"gate {gate or 'not run'}")
    return f"CI `Review record`: **{state}**"


def severities(findings: list[record.Finding]) -> str:
    counts = {s: sum(f.severity == s for f in findings) for s in ("P0", "P1", "P2", "P3")}
    return ", ".join(f"{s} {n}" for s, n in counts.items() if n) or "no findings"


def rows_of(body: list[str]) -> tuple[list[str], list[list[str]]]:
    """Header and the well-formed rows of a round's table (right cell count, severity P0..P3)."""
    table = record.findings_table(body)
    if not table or record.columns(table[0]) is None:
        return [], []
    header, data = table
    sev = header.index("severity")
    return header, [cells for cells in data if len(cells) == len(header) and record.SEVERITY.match(cells[sev])]


def as_findings(header: list[str], rows: list[list[str]]) -> list[record.Finding]:
    sev, stat, ident = record.columns(header)
    return [record.Finding(cells[ident] if ident is not None else "", cells[sev], cells[stat]) for cells in rows]


def scope_of(line: str | None) -> str:
    """` · scope **narrow**` for a narrow round (ADR-0056), else nothing."""
    scope = (line or "").removeprefix("Scope:").strip()
    return f" · scope **{scope}**" if scope else ""


def kind_of(line: str | None) -> str:
    """` · technical (ci)` or ` · technical (base merge)` for a technical round (ADR-0071), else nothing."""
    match = record.KIND.match(line or "")
    return f" · technical ({match.group(1)})" if match else ""


def bugs_of(findings: list[record.Finding]) -> list[str]:
    """`#<issue> (<ID>)` of each P1 moved to a Bug (ADR-0056), in table order."""
    found = []
    for f in findings:
        bug = record.BUG_FORM.match(f.status)
        if bug and f.severity == "P1":
            found.append(f"#{bug.group(1)} ({f.ident})" if f.ident else f"#{bug.group(1)}")
    return found


def table(header: list[str], rows: list[list[str]]) -> list[str]:
    return (["| " + " | ".join(h.capitalize() for h in header) + " |", "|" + "---|" * len(header)]
            + ["| " + " | ".join(cells) + " |" for cells in rows])


def render_full(path: str, text: str, gate: str, link: str) -> str:
    rounds = record.rounds(text)
    if not rounds:
        return "\n".join([MARKER, heading(None), "", gate_line(gate), "", f"`{path}` has no review round yet.", ""])
    last = rounds[-1]
    header, data = rows_of(last.body)
    findings = as_findings(header, data) if header else []
    verdict = last.lines.get("Verdict", "Verdict: –").removeprefix("Verdict:").strip()
    reviewers = last.lines.get("Reviewers", "Reviewers: –, –").removeprefix("Reviewers:").strip()
    mode, _, model = reviewers.partition(",")
    axis_col = header.index("axis") if "axis" in header else None
    out = [MARKER, heading(verdict), "", gate_line(gate), "",
           f"Record: [`{path}`]({link}) · round {last.number} at `{last.sha}`{kind_of(last.lines.get('Kind'))}"
           f"{scope_of(last.lines.get('Scope'))}"
           f" · verdict **{verdict}**", ""]
    if last.lines.get("Escalated"):
        out += [f"> {last.lines['Escalated']}", ""]
    out += ["| Axis | Mode | Model (declared) | Verdict | Findings |", "|---|---|---|---|---|"]
    for axis in sorted(record.axes_of(last.lines.get("Axes"))):
        mine = [f for f, cells in zip(findings, data) if axis_col is not None and cells[axis_col] == axis]
        out.append(f"| {axis} | {mode.strip() or '–'} | {model.strip() or '–'} | {record.expected_verdict(mine)} | {severities(mine)} |")
    out.append("")
    if data:
        out += [f"#### Findings of round {last.number}", "", *table(header, data), ""]
    tables = [rows_of(r.body) for r in rounds]
    bugs = [b for h, rows in tables if h for b in bugs_of(as_findings(h, rows))]
    if bugs:
        out += [f"Moved to bugs: {', '.join(bugs)}", ""]
    settled: list[tuple[list[str], list[list[str]]]] = []  # one table per header shape, in round order
    for h, rows in tables[:-1]:
        stat = h.index("status") if h else 0
        keep = [cells for cells in rows if cells[stat].startswith(("overridden:", "deferred:", "bug:"))]
        if keep and settled and settled[-1][0] == h:
            settled[-1][1].extend(keep)
        elif keep:
            settled.append((h, keep))
    if settled:
        out += ["#### Overridden, deferred or moved to a bug in earlier rounds", ""]
        for h, rows in settled:
            out += [*table(h, rows), ""]
    if len(rounds) > 1:
        out += [f"<details><summary>Earlier rounds ({len(rounds) - 1})</summary>", ""]
        for r, (h, rows) in zip(rounds[:-1], tables):
            earlier = as_findings(h, rows) if h else []
            v = r.lines.get("Verdict", "Verdict: –").removeprefix("Verdict:").strip()
            out.append(f"- Round {r.number} at `{r.sha}`{kind_of(r.lines.get('Kind'))}: {v} ({severities(earlier)})")
        out += ["", "</details>", ""]
    return "\n".join(out)


def render_lean(body: str | None, gate: str) -> str:
    lines = record.LEAN_REVIEW.findall(body or "")
    out = [MARKER, heading(lines[-1][2] if lines else None), "", gate_line(gate), ""]
    if lines:
        number, sha, verdict = lines[-1]
        scope = re.search(r"^(Scope: narrow)\s*$", body or "", re.M)
        out += [f"Record: the pull request description (lean path) · round {number} at `{sha}`"
                f"{scope_of(scope.group(1) if scope else None)} · verdict **{verdict}**", ""]
        header, rows = rows_of((body or "").splitlines())
        bugs = bugs_of(as_findings(header, rows) if header else [])
        if bugs:
            out += [f"Moved to bugs: {', '.join(bugs)}", ""]
    else:
        out += ["Record: the pull request description has no review line yet (lean path).", ""]
    return "\n".join(out)


RELEASE = process_rules.PRODUCTION  # the merge train merges only into develop and main (ADR-0002)
RELEASE_LINE = ("Release pull request into main: no review round; each change was reviewed in its own "
                "pull request into develop.")

HOTFIX_LINE = ("Hotfix pull request into main: no review round; the change was reviewed in its pull request "
               "into develop.")

SYNC_LINE = "Sync pull request from core: no review round; the synced files were reviewed in core."


def render(base: str, head: str, gate: str, repo: str, server: str, body: str | None,
           target: str | None = None, head_branch: str = "") -> str:
    if target == RELEASE:
        parsed = process_rules.parse_branch(head_branch)
        line = HOTFIX_LINE if parsed and parsed[0] == "hotfix" else RELEASE_LINE
        return "\n".join([MARKER, NOT_NEEDED, "", line, ""])
    if process_rules.skip_reason(base, head, target or process_rules.INTEGRATION, head_branch) == process_rules.SYNC_REASON:
        return "\n".join([MARKER, NOT_NEEDED, "", SYNC_LINE, ""])
    merge_base = record.git("merge-base", base, head).strip()
    directories = record.new_spec_dirs(merge_base, head)
    if not directories:
        return render_lean(body, gate)
    head_sha = record.git("rev-parse", head).strip()
    parts = []
    for directory in directories:
        path = f"{directory}/{record.RECORD}"
        text = record.git("show", f"{head}:{path}") if record.succeeds("cat-file", "-e", f"{head}:{path}") else ""
        parts.append(render_full(path, text, gate, f"{server}/{repo}/blob/{head_sha}/{path}"))
    return parts[0] if len(parts) == 1 else MARKER + "\n" + "\n".join(p.removeprefix(MARKER + "\n") for p in parts)


def post(repo: str, pr: int, text: str) -> None:
    listing = subprocess.run(["gh", "api", "--paginate", f"repos/{repo}/issues/{pr}/comments", "--jq",
                              f'.[] | select(.user.login == "{BOT}" and (.body | startswith("{MARKER}"))) | .id'],
                             check=True, capture_output=True, text=True).stdout.split()
    payload = json.dumps({"body": text})
    if listing:
        args = ["gh", "api", "--method", "PATCH", f"repos/{repo}/issues/comments/{listing[0]}", "--input", "-"]
    else:
        args = ["gh", "api", "--method", "POST", f"repos/{repo}/issues/{pr}/comments", "--input", "-"]
    subprocess.run(args, input=payload, check=True, capture_output=True, text=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", required=True, help="base revision, e.g. origin/develop")
    parser.add_argument("--head", default="HEAD", help="head revision (default HEAD)")
    parser.add_argument("--target-branch", default=process_rules.INTEGRATION,
                        help="branch the pull request merges into (default develop; main gets the short comment)")
    parser.add_argument("--head-branch", default="", help="pull request branch (an exempt sync pull request, ADR-0064)")
    parser.add_argument("--gate", default="", help="result of the Review record job (success, failure, ...)")
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""), help="OWNER/NAME")
    parser.add_argument("--server-url", default=os.environ.get("GITHUB_SERVER_URL", "https://github.com"))
    parser.add_argument("--post", action="store_true", help="create or edit the comment with gh")
    parser.add_argument("--pr", type=int, help="pull request number (with --post)")
    args = parser.parse_args(argv)
    if args.post and not (args.pr and args.repo):
        parser.error("--post needs --pr and --repo")
    try:
        text = render(args.base, args.head, args.gate, args.repo, args.server_url, os.environ.get(record.BODY_VARIABLE),
                      args.target_branch, args.head_branch)
    except subprocess.CalledProcessError as exc:
        print(f"Review summary: git {' '.join(exc.cmd[1:])} failed: {exc.stderr.strip()}", file=sys.stderr)
        return 2
    except process_rules.QuotedPath as exc:
        print(f"Review summary: {exc}", file=sys.stderr)
        return 2
    if not args.post:
        print(text, end="")
        return 0
    try:
        post(args.repo, args.pr, text)
    except subprocess.CalledProcessError as exc:
        print(f"Review summary: gh failed: {exc.stderr.strip()}", file=sys.stderr)
        return 1
    print(f"Review summary: posted on #{args.pr}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
