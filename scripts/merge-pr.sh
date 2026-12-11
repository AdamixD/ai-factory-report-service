#!/usr/bin/env bash
# Merge train (ADR-0002): the only way to merge a pull request into develop or main.
#
#   scripts/merge-pr.sh <pr> [--release | --hotfix] [--dry-run] [--yes] [--max-rounds N]
#
# 1. refuse unless the pull request is open, not a draft and has an allowed base;
#    --hotfix (ADR-0065): head hotfix/<N>-<slug>, base main, title fix: #<N> ..., a merged
#    pull request into develop for issue N, and no develop commit that main lacks in the head;
#    a work-branch head <type>/<N>-<slug> (not develop, not sync/): refuse when the work on issue N
#    is withdrawn (scripts/ci/withdrawal_rules.py: closed as not planned, its row dropped on
#    develop, the withdrawal record, or its intake issue withdrawn; FR-51, ADR-0082)
# 2. refuse unless the tip of the base branch has green CI (an init commit with only dispatched
#    runs counts them, #320); a red develop takes a sync pull request that develop's
#    scripts/ci/sync_exemption.py finds exempt, when step 4 finds Core sync (#393, ADR-0077)
# 3. round: update the branch with the base tip if it is behind, wait for the checks
#    of that exact head, re-read base and head; repeat if either moved.
#    Into develop (and --hotfix) the update is local (scripts/update-pr-branch.sh), because
#    GitHub's server-side update ignores merge=union (ADR-0003). --release never updates develop
#    (#290, ADR-0066): main may be ahead only by commits that add nothing develop lacks. --release also
#    takes a release branch chore/<R>-release-vX.Y.Z (#635, core ADR-0111: develop's tip plus a merge of main
#    with develop's tree, from scripts/release.py release-branch), checked every round against the
#    tips of main and develop and never updated.
# 4. into develop: when the base has .github/workflows/core-sync.yml, refuse unless every
#    `Core sync` check run of the head comes from its pull_request_target run (ADR-0064); onto a
#    red develop (step 2) refuse without that workflow, and unless the merged head is still exempt
# 5. confirm (unless --yes), then merge only that head (--match-head-commit):
#    squash into develop and for --hotfix, merge commit for --release; a squash
#    commit's body is the pull request description without HTML comments, followed
#    by the branch commits' Co-Authored-By trailers (scripts/squash_body.py, FR-48)
#
# Contract: specs/001-merge-train/contracts/merge-pr-cli.md
# Exit codes: 0 merged / dry run ok, 1 refused, 2 checks failed,
#             3 update or merge failed, 4 too many rounds or timeout, 64 usage.
set -euo pipefail

POLL_SECONDS="${MERGE_PR_POLL_SECONDS:-10}"
TIMEOUT_SECONDS="${MERGE_PR_TIMEOUT_SECONDS:-1800}"
NO_CHECKS_GRACE_SECONDS="${MERGE_PR_NO_CHECKS_GRACE_SECONDS:-90}"

log() { echo "merge-pr: $*"; }
die() { local code="$1"; shift; echo "merge-pr: error: $*" >&2; exit "$code"; }
usage() {
  sed -n '2,30p' "$0" | sed 's/^# \{0,1\}//'
  exit 64
}

pr="" release=0 hotfix=0 dry_run=0 assume_yes=0 max_rounds=5
while [ $# -gt 0 ]; do
  case "$1" in
    --release) release=1 ;;
    --hotfix) hotfix=1 ;;
    --dry-run) dry_run=1 ;;
    --yes) assume_yes=1 ;;
    --max-rounds) shift; max_rounds="${1:-}" ;;
    -h|--help) usage ;;
    -*) echo "merge-pr: unknown option $1" >&2; usage ;;
    *) [ -z "$pr" ] || usage; pr="$1" ;;
  esac
  shift
done
[[ "$pr" =~ ^[0-9]+$ ]] || usage
[[ "$max_rounds" =~ ^[1-9][0-9]*$ ]] || usage
if [ "$release" -eq 1 ] && [ "$hotfix" -eq 1 ]; then
  echo "merge-pr: --release and --hotfix exclude each other" >&2
  usage
fi

command -v gh >/dev/null || die 1 "GitHub CLI 'gh' is not installed"
command -v jq >/dev/null || die 1 "jq is not installed (the check-run filter, #227)"
repo="$(gh repo view --json nameWithOwner --jq .nameWithOwner)" || die 1 "cannot resolve the repository (gh auth status?)"

# --- GitHub reads ---------------------------------------------------------------
pr_field() { gh pr view "$pr" --repo "$repo" --json "$1" --jq ".$1"; }
branch_sha() { gh api "repos/$repo/commits/$1" --jq .sha; }
behind_by() { gh api "repos/$repo/compare/$1...$2" --jq .behind_by; }

# Check runs of a commit as "<status>\t<conclusion>\t<name>" lines (#227). Input: the commit's
# check runs; $wf: its workflow runs (`actions/runs?head_sha=`), which name the event and the file
# of each GitHub Actions check suite. A GitHub Actions check run counts only when its workflow run
# came from a `push`, `pull_request` or `pull_request_target` event: a manual `workflow_dispatch`, a
# `schedule` or a `release` run on the same commit does not (a dry run of product-sync.yml on
# develop, 2026-12-07). Of the runs of one check – same app, workflow file, event and name – only
# the newest (highest id) counts: a job rerun or a newer event of the same kind (an edited
# description re-runs the review workflow, ADR-0041) supersedes an older failed or cancelled run,
# while a check of the same name from another workflow or app still counts (spec 227). A check
# suite with no workflow run, or another app's check run, counts by app and name. $dispatch (the
# base branch only, #320, spec 327): a commit with no push, pull_request or pull_request_target run
# at all – the init commit, whose first push starts no workflow – counts its workflow_dispatch runs.
# Tested by scripts/tests/test_checks_state.sh.
# shellcheck disable=SC2016  # $wf, $suites and $c are jq variables
CHECK_RUNS_JQ='($wf.workflow_runs // [] | map({key: (.check_suite_id | tostring), value: {event, path: ((.path // "") | sub("@.*$"; ""))}}) | from_entries) as $suites | ($dispatch and ($wf.workflow_runs // [] | any(.event | IN("push", "pull_request", "pull_request_target")) | not)) as $only_dispatch | [.check_runs[] | . as $c | ($suites[($c.check_suite.id // "none") | tostring]) as $w | select(($c.app.slug // "none") != "github-actions" or $w == null or ($w.event | IN("push", "pull_request", "pull_request_target")) or ($only_dispatch and $w.event == "workflow_dispatch")) | {key: [($c.app.slug // "none"), ($w.path // ""), ($w.event // ""), $c.name], c: $c}] | group_by(.key)[] | max_by(.c.id).c | "\(.status)\t\(.conclusion // "none")\t\(.name)"'

# Summarise check runs of one commit: prints "none", "pending", "failure <names>" or "success".
# checks_state <sha> [base]: "base" allows the workflow_dispatch exception of CHECK_RUNS_JQ.
checks_state() {
  local sha="$1" dispatch=false lines failed="" pending=0 total=0 status conclusion name
  [ "${2:-}" != base ] || dispatch=true
  local checks runs
  checks="$(gh api "repos/$repo/commits/$sha/check-runs?per_page=100")"
  runs="$(gh api "repos/$repo/actions/runs?head_sha=$sha&per_page=100")"
  lines="$(jq -r --argjson wf "$runs" --argjson dispatch "$dispatch" "$CHECK_RUNS_JQ" <<< "$checks")"
  while IFS=$'\t' read -r status conclusion name; do
    [ -n "${status:-}" ] || continue
    total=$((total + 1))
    if [ "$status" != "completed" ]; then
      pending=$((pending + 1))
    else
      case "$conclusion" in
        success|skipped|neutral) ;;
        *) failed="$failed${failed:+, }$name ($conclusion)" ;;
      esac
    fi
  done <<< "$lines"
  if [ "$total" -eq 0 ]; then echo none
  elif [ -n "$failed" ]; then echo "failure $failed"
  elif [ "$pending" -gt 0 ]; then echo pending
  else echo success
  fi
}

# The source of `Core sync` (ADR-0064, spec 266, #268 R4-1): the sync exemption is safe only when
# `Core sync` runs as on the base branch. When the base has CORE_SYNC_WORKFLOW, every check run named
# `Core sync` on the head must come from the GitHub Actions app in a `pull_request_target` run of that
# file, and there must be one; a job of that name in a head-run workflow, or another app's check
# run, does not count. Prints "ok", "absent" (the base has no such workflow) or "refused <reason>".
# Tested by scripts/tests/test_merge_pr_core_sync.sh.
CORE_SYNC_WORKFLOW=".github/workflows/core-sync.yml"
core_sync_source() {
  local sha="$1" out runs id app suite event path bad=""
  if ! out="$(gh api "repos/$repo/contents/$CORE_SYNC_WORKFLOW?ref=$base" --jq .type 2>&1)"; then
    case "$out" in *"HTTP 404"*) echo absent; return ;; esac
    echo "refused cannot read whether $base has $CORE_SYNC_WORKFLOW: ${out//$'\n'/ }"
    return
  fi
  runs="$(gh api "repos/$repo/commits/$sha/check-runs?check_name=Core%20sync&per_page=100" \
    --jq '.check_runs[] | select(.name == "Core sync") | "\(.id)\t\(.app.slug // "none")\t\(.check_suite.id // "none")"')" \
    || { echo "refused cannot read the Core sync check runs of ${sha:0:7}"; return; }
  if [ -z "$runs" ]; then
    echo "refused no Core sync check run on ${sha:0:7}, but $base has $CORE_SYNC_WORKFLOW$(event_policy_note)"
    return
  fi
  while IFS=$'\t' read -r id app suite; do
    [ -n "${id:-}" ] || continue
    if [ "$app" != github-actions ]; then
      bad="$bad${bad:+; }check run $id is from the app $app"
      continue
    fi
    out="$(gh api "repos/$repo/actions/runs?check_suite_id=$suite&per_page=1" \
      --jq '.workflow_runs[] | "\(.event)\t\(.path)"')" \
      || { bad="$bad${bad:+; }check run $id: cannot read its workflow run"; continue; }
    IFS=$'\t' read -r event path <<< "$out"
    if [ "${event:-}" != pull_request_target ] || [ "${path%%@*}" != "$CORE_SYNC_WORKFLOW" ]; then
      bad="$bad${bad:+; }check run $id is from ${event:-no workflow run} ${path:-}"
    fi
  done <<< "$runs"
  if [ -n "$bad" ]; then
    echo "refused Core sync must come only from a pull_request_target run of $CORE_SYNC_WORKFLOW (ADR-0064): $bad"
  else
    echo ok
  fi
}

# The sync exemption of a red base (#393, ADR-0077): a file core manages can turn a product's develop
# red (v0.3.0's image smoke, #382), and the fix reaches the product only through the sync pull
# request, so refusing that pull request would lock develop. Into develop, a head branch
# sync/<issue>-core-vX.Y.Z whose diff the helper scripts/ci/sync_exemption.py, as it is on the base,
# finds exempt (only files sync owns, the lock at the branch's tag) may merge onto a red base; its head
# must still be green, and step 4 then requires Core sync from the base's core-sync.yml, which proves
# those files are core's at that tag. Prints "exempt <reason>" or "not <reason>".
# Tested by scripts/tests/test_merge_pr_sync_red_base.sh.
SYNC_BRANCH_RE='^sync/[1-9][0-9]*-core-v[0-9]+\.[0-9]+\.[0-9]+$'  # process_rules.py SYNC_BRANCH
SYNC_HELPER="scripts/ci/sync_exemption.py"
sync_exemption_of() { # sync_exemption_of <head sha>
  local sha="$1" dir out exempt reason
  if [ "$release" -eq 1 ] || [ "$hotfix" -eq 1 ] || [ "$base" != develop ]; then
    echo "not only a pull request into develop can be a sync pull request"; return
  fi
  [[ "$head" =~ $SYNC_BRANCH_RE ]] || { echo "not $head is not sync/<issue>-core-vX.Y.Z"; return; }
  git fetch -q "$remote" "+refs/heads/$base:refs/remotes/$remote/$base" "+refs/heads/$head:refs/remotes/$remote/$head" \
    2>/dev/null || { echo "not cannot fetch $base and $head from $remote"; return; }
  git cat-file -e "$sha^{commit}" 2>/dev/null || { echo "not ${sha:0:7} is not in this clone after the fetch"; return; }
  dir="$(mktemp -d)"
  if ! git show "$remote/$base:$SYNC_HELPER" > "$dir/sync_exemption.py" 2>/dev/null; then
    out="no helper"
  elif ! out="$(python3 -B "$dir/sync_exemption.py" --base "$remote/$base" --head "$sha" --head-branch "$head" 2>&1)"; then
    out="failed: ${out//$'\n'/ }"
  fi
  rm -rf "$dir"
  case "$out" in
    "no helper") echo "not $base has no $SYNC_HELPER"; return ;;
    failed:*) echo "not $SYNC_HELPER $out"; return ;;
  esac
  exempt="$(sed -n 's/^exempt=//p' <<< "$out")"
  reason="$(sed -n 's/^reason=//p' <<< "$out")"
  if [ "$exempt" = true ]; then echo "exempt $reason"; else echo "not ${reason:-$SYNC_HELPER gave no decision}"; fi
}

# Why `Core sync` may not have started (#307, spec 327): GitHub blocks `pull_request_target` on a
# public repository that has no Actions event policy, and any active event rule that omits it blocks
# it too. Prints "" when the policies allow the event, else a note naming the policy to create and
# the runbook; a read that fails says so. Only the message changes: the refusal stays (ADR-0064).
POLICY_RUNBOOK="ai-factory-core docs/runbooks/product-sync.md section 4, Core sync on a public repository"  # a core file: the note runs in products
POLICY_API_VERSION="2026-03-10"
event_policy_note() {
  local ids id visibility rules allowed="" blocked=""
  if ! ids="$(gh api -H "X-GitHub-Api-Version: $POLICY_API_VERSION" "repos/$repo/actions/policies?has_parents=true" \
      --jq '.policies[] | select(.enforcement == "active") | .id' 2>/dev/null)"; then
    echo "; the Actions policies of $repo could not be read: check that one allows pull_request_target ($POLICY_RUNBOOK)"
    return
  fi
  for id in $ids; do
    if ! rules="$(gh api -H "X-GitHub-Api-Version: $POLICY_API_VERSION" "repos/$repo/actions/policies/$id" \
        --jq '[.rules[]? | select(.type == "restrict_action_events") | (.parameters.allowed_events // []) | index("pull_request_target") != null] | map(tostring) | join(" ")' 2>/dev/null)"; then
      echo "; the Actions policy $id of $repo could not be read: check that it allows pull_request_target ($POLICY_RUNBOOK)"
      return
    fi
    case " $rules " in *" false "*) blocked="$blocked${blocked:+, }$id" ;; esac
    case " $rules " in *" true "*) allowed=1 ;; esac
  done
  if [ -n "$blocked" ]; then
    echo "; the Actions policy $blocked of $repo does not allow pull_request_target: add it to the policy's events ($POLICY_RUNBOOK)"
  elif [ -z "$allowed" ]; then
    if ! visibility="$(gh api "repos/$repo" --jq .visibility 2>/dev/null)" || [ -z "$visibility" ]; then
      echo "; the visibility of $repo could not be read, and no Actions policy allows pull_request_target, which GitHub blocks on public repositories by default ($POLICY_RUNBOOK)"
    elif [ "$visibility" != private ] && [ "$visibility" != internal ]; then
      echo "; $repo has no Actions policy that allows pull_request_target, which GitHub blocks on public repositories by default: create one ($POLICY_RUNBOOK)"
    fi
  fi
}

# Wait until all check runs of a commit complete. Returns 0 green, 2 red, 4 timeout or no checks.
wait_for_checks() { # wait_for_checks <sha> <label> [base]
  local sha="$1" label="$2" kind="${3:-}" waited=0 state
  while :; do
    state="$(checks_state "$sha" "$kind")"
    case "$state" in
      success) log "$label ${sha:0:7}: checks green"; return 0 ;;
      failure*) echo "merge-pr: $label ${sha:0:7}: ${state#failure }" >&2; return 2 ;;
      none)
        if [ "$waited" -ge "$NO_CHECKS_GRACE_SECONDS" ]; then
          echo "merge-pr: $label ${sha:0:7}: no checks after ${waited}s (did CI run?)" >&2
          return 4
        fi ;;
    esac
    if [ "$waited" -ge "$TIMEOUT_SECONDS" ]; then
      echo "merge-pr: $label ${sha:0:7}: checks still $state after ${waited}s" >&2
      return 4
    fi
    log "$label ${sha:0:7}: checks $state, waiting ${POLL_SECONDS}s"
    sleep "$POLL_SECONDS"
    waited=$((waited + POLL_SECONDS))
  done
}

# --- 1. validate the pull request ---------------------------------------------------
info="$(gh pr view "$pr" --repo "$repo" \
  --json state,isDraft,baseRefName,headRefName,isCrossRepository,title \
  --jq '[.state, (.isDraft|tostring), .baseRefName, .headRefName, (.isCrossRepository|tostring), .title] | join("\t")')" \
  || die 1 "pull request #$pr not found in $repo"
IFS=$'\t' read -r state is_draft base head cross title <<< "$info"

log "#$pr \"$title\" ($head -> $base) in $repo"
[ "$state" = "OPEN" ] || die 1 "#$pr is $state, not OPEN"
[ "$is_draft" = "false" ] || die 1 "#$pr is a draft"
[ "$cross" = "false" ] || die 1 "#$pr comes from a fork; not supported"
release_branch=0
if [ "$release" -eq 1 ]; then
  [ "$base" = "main" ] || die 1 "--release is only for develop -> main or chore/<R>-release-vX.Y.Z -> main, got $head -> $base"
  if [ "$head" != "develop" ]; then
    # The release branch (#635, core ADR-0111); its name is the release-prep branch's (process_rules.py RELEASE_BRANCH).
    [[ "$head" =~ ^chore/([1-9][0-9]*)-release-v([0-9]+\.[0-9]+\.[0-9]+)$ ]] \
      || die 1 "--release is only for develop -> main or chore/<R>-release-vX.Y.Z -> main, got $head -> $base"
    [ "$title" = "chore(release): #${BASH_REMATCH[1]} v${BASH_REMATCH[2]}" ] \
      || die 1 "the release branch $head is titled 'chore(release): #${BASH_REMATCH[1]} v${BASH_REMATCH[2]}', got '$title' (#635)"
    release_branch=1
  fi
  method="--merge" method_name="merge commit"
elif [ "$hotfix" -eq 1 ]; then
  [[ "$head" =~ ^hotfix/([1-9][0-9]*)- ]] && [ "$base" = "main" ] \
    || die 1 "--hotfix is only for hotfix/<N>-<slug> -> main, got $head -> $base (ADR-0065)"
  issue="${BASH_REMATCH[1]}"
  title_re="^fix(\([a-z0-9][a-z0-9-]*\))?!?: #$issue [^[:space:]]"
  [[ "$title" =~ $title_re ]] || die 1 "a hotfix into main is titled 'fix: #$issue <description>', got '$title' (ADR-0065)"
  method="--squash" method_name="squash"
else
  [ "$base" != "main" ] || die 1 "a pull request into main needs --release (develop -> main) or --hotfix (hotfix/<N>-<slug> -> main, ADR-0065)"
  [ "$base" = "develop" ] || die 1 "base must be develop (or main with --release or --hotfix), got $base"
  method="--squash" method_name="squash"
fi
# Every mode reads git: the local update (ADR-0003), the hotfix's develop check (ADR-0065) and the
# release's content check (#290) need this clone and a remote that points at $repo.
remote=""
for r in $(git remote); do
  url="$(git remote get-url "$r")"
  case "$url" in *"$repo"|*"$repo.git"|*"$repo/") remote="$r"; break ;; esac
done
[ -n "$remote" ] || die 1 "no git remote points at $repo; run the train from a clone of it"
# Withdrawn work never merges (FR-51, ADR-0082): this stops a parallel session that finishes a pull
# request for work withdrawn in the meantime. The roadmap row is read on develop, never on the head.
if [[ "$head" =~ ^([a-z]+)/([1-9][0-9]*)- ]] && [ "${BASH_REMATCH[1]}" != "sync" ]; then
  work_issue="${BASH_REMATCH[2]}"
  git fetch -q "$remote" "+refs/heads/develop:refs/remotes/$remote/develop" 2>/dev/null \
    || log "cannot fetch develop from $remote: the roadmap row is read from the last fetched $remote/develop"
  rc=0
  withdrawn="$(python3 -B "$(cd "$(dirname "$0")" && pwd)/ci/withdrawal_rules.py" check --repo "$repo" \
    --issue "$work_issue" --roadmap-ref "$remote/develop")" || rc=$?
  case "$rc" in
    0) ;;
    1) die 1 "${withdrawn}; the work is withdrawn, so #$pr is not merged (ADR-0082)" ;;
    *) die 1 "cannot read whether the work on issue #$work_issue is withdrawn (see the error above)" ;;
  esac
fi
if [ "$release" -eq 0 ]; then
  update_script="$(cd "$(dirname "$0")" && pwd)/update-pr-branch.sh"
  [ -x "$update_script" ] || die 1 "missing $update_script"
  update_name="local merge via $remote, scripts/update-pr-branch.sh"
fi

# --release (#290, ADR-0066): the train never updates develop with main, because only a merged pull
# request may move develop (GR-GIT-004). Main is ahead of develop after every release by its
# release merge commit (develop takes squash commits); scripts/ci/check_base_is_current.py, the
# check of CI `Base is current`, accepts it when it adds nothing develop lacks (GR-GIT-005).
# A release branch (#635) is checked every round: it must contain main's and develop's tips, carry develop's
# tree, and main must add nothing develop lacks (the provenance proof); the train never updates it.
release_current() {
  git fetch -q "$remote" "+refs/heads/main:refs/remotes/$remote/main" "+refs/heads/develop:refs/remotes/$remote/develop" \
    || die 1 "cannot fetch main and develop from $remote"
  git cat-file -e "$2^{commit}" 2>/dev/null || git fetch -q "$remote" "+refs/heads/$head:refs/remotes/$remote/$head" \
    || die 1 "cannot fetch $head from $remote"
  python3 -B "$(cd "$(dirname "$0")" && pwd)/ci/check_base_is_current.py" \
    --base-ref main --head-ref "$head" --base "$1" --head "$2" --pr "$pr" --develop "$remote/develop"
}
develop_tip() { git rev-parse -q --verify "refs/remotes/$remote/develop" 2>/dev/null || true; }
if [ "$hotfix" -eq 1 ]; then
  # ADR-0006, ADR-0065: the change reaches develop first, through fix/<N>-<slug> (any head of issue N
  # counts); the rule is scripts/ci/process_rules.py's, which the router shares.
  rc=0
  found="$(python3 -B "$(cd "$(dirname "$0")" && pwd)/ci/process_rules.py" develop-pr --repo "$repo" --issue "$issue")" || rc=$?
  case "$rc" in
    0) ;;
    1) die 1 "no merged pull request into develop for issue #$issue: merge fix/$issue-<slug> into develop first (ADR-0006, ADR-0065)" ;;
    *) die 1 "cannot read the merged pull requests into develop (see the error above)" ;;
  esac
  develop_pr="#${found%%$'\t'*} (${found#*$'\t'})"
  log "hotfix: issue #$issue reached develop in $develop_pr"
  # The hotfix branch never takes develop: a commit of develop that main lacks must not reach main.
  git fetch -q "$remote" "+refs/heads/main:refs/remotes/$remote/main" "+refs/heads/develop:refs/remotes/$remote/develop" \
    "+refs/heads/$head:refs/remotes/$remote/$head" || die 1 "cannot fetch main, develop and $head from $remote"
  shared="$(comm -12 <(git rev-list "$remote/$head" "^$remote/main" | sort) \
    <(git rev-list "$remote/develop" "^$remote/main" | sort))"
  shared="${shared%%$'\n'*}"
  [ -z "$shared" ] || die 1 "$head contains develop (commit ${shared:0:7} is on develop, not on main); develop belongs on fix/$issue-<slug>, not on the hotfix branch (ADR-0065)"
fi

# --- 2. the base branch must be green -----------------------------------------------
base_sha="$(branch_sha "$base")"
sync_red_base=0
red_base_exemption() { # decides the sync exemption of a red base (#393) or refuses
  local exemption
  if ! [[ "$head" =~ $SYNC_BRANCH_RE ]]; then die 1 "$base is not green; fix $base before merging anything"; fi
  exemption="$(sync_exemption_of "$(pr_field headRefOid)")"
  case "$exemption" in
    exempt\ *) sync_red_base=1
      log "$base is red, but #$pr is a sync pull request (${exemption#exempt }): the sync exemption takes it onto the red base when its head is green and Core sync comes from $base's $CORE_SYNC_WORKFLOW (#393, ADR-0077)" ;;
    *) die 1 "$base is not green; fix $base before merging anything (no sync exemption: ${exemption#not })" ;;
  esac
}
if [ "$dry_run" -eq 1 ]; then
  state="$(checks_state "$base_sha" base)"
  log "dry run: $base ${base_sha:0:7}: checks $state"
  case "$state" in
    failure*) [[ ! "$head" =~ $SYNC_BRANCH_RE ]] \
      || log "dry run: sync exemption of the red base: $(sync_exemption_of "$(pr_field headRefOid)")" ;;
  esac
else
  rc=0; wait_for_checks "$base_sha" "$base" base || rc=$?
  case "$rc" in
    0) ;;
    2) red_base_exemption ;;
    *) die 1 "$base is not green; fix $base before merging anything" ;;
  esac
fi

# --- 3. rounds: update, wait, verify ------------------------------------------------
round=1
while :; do
  [ "$round" -le "$max_rounds" ] || die 4 "$base kept moving; stopped after $max_rounds rounds"
  head_sha="$(pr_field headRefOid)"
  behind="$(behind_by "$base_sha" "$head_sha")"
  log "round $round: $base ${base_sha:0:7}, head ${head_sha:0:7}, behind by $behind"
  if [ "$release" -eq 1 ] && { [ "$behind" -gt 0 ] || [ "$release_branch" -eq 1 ]; }; then
    rc=0; current="$(release_current "$base_sha" "$head_sha")" || rc=$?
    case "$rc" in
      0) log "$current"; log "merging without an update (#290)" ;;
      1) current="${current#::error::}"
         if [[ "$title" =~ ^chore\(release\):\ \#([0-9]+)\ v([0-9]+\.[0-9]+\.[0-9]+)$ ]]; then
           current="${current//<R>/${BASH_REMATCH[1]}}"; current="${current//<X.Y.Z>/${BASH_REMATCH[2]}}"
         fi
         die 1 "$current" ;;
      *) die 1 "cannot compare main and develop (see the error above)" ;;
    esac
    behind=0
    checked_develop="$(develop_tip)"
  fi

  if [ "$dry_run" -eq 1 ]; then
    if [ "$behind" -gt 0 ]; then
      log "dry run: would update $head with $base ($update_name) and wait for checks"
    else
      log "dry run: head checks $(checks_state "$head_sha")"
    fi
    [ "$base" != "develop" ] || log "dry run: Core sync source: $(core_sync_source "$head_sha")"
    log "dry run: would ask for confirmation, then: gh pr merge $pr $method --match-head-commit <head>$([ "$release" -eq 0 ] && echo " --body-file <description without HTML comments>")"
    log "dry run: no changes made"
    exit 0
  fi

  if [ "$behind" -gt 0 ]; then
    log "updating $head with $base ($update_name)"
    "$update_script" "$remote" "$base" "$head" --expect-base "$base_sha" --expect-head "$head_sha" >/dev/null \
      || die 3 "could not update $head (conflict, or a branch moved); see the error above"
    for _ in 1 2 3 4 5 6; do
      new_sha="$(pr_field headRefOid)"
      [ "$new_sha" = "$head_sha" ] || break
      sleep 2
    done
    [ "$new_sha" != "$head_sha" ] || die 3 "head did not change after the update"
    head_sha="$new_sha"
    log "head is now ${head_sha:0:7}"
  fi

  rc=0; wait_for_checks "$head_sha" "head" || rc=$?
  case "$rc" in
    0) ;;
    2) die 2 "checks failed on ${head_sha:0:7}; not merging" ;;
    *) die 4 "checks did not finish on ${head_sha:0:7}" ;;
  esac

  now_base="$(branch_sha "$base")"
  now_head="$(pr_field headRefOid)"
  now_develop="${checked_develop:-}"
  if [ "$release_branch" -eq 1 ]; then  # a release branch carries develop's tip: develop must not move (#635)
    now_develop="$(branch_sha develop)"
  fi
  if [ "$now_base" != "$base_sha" ] || [ "$now_head" != "$head_sha" ] || [ "$now_develop" != "${checked_develop:-}" ]; then
    log "$base, develop or head moved while waiting; starting a new round"
    base_sha="$now_base"
    round=$((round + 1))
    continue
  fi
  break
done

# --- 4. Core sync from the base branch (pull requests into develop, ADR-0064) ------------
if [ "$base" = "develop" ]; then
  core_sync="$(core_sync_source "$head_sha")"
  case "$core_sync" in
    ok) log "Core sync of ${head_sha:0:7} comes from the base's $CORE_SYNC_WORKFLOW" ;;
    absent) [ "$sync_red_base" -eq 0 ] \
      || die 1 "$base is red and has no $CORE_SYNC_WORKFLOW: the sync exemption needs Core sync (#393, ADR-0077); not merging" ;;
    *) die 1 "${core_sync#refused }; not merging" ;;
  esac
  if [ "$sync_red_base" -eq 1 ]; then  # the head the train merges, after any update (#393)
    exemption="$(sync_exemption_of "$head_sha")"
    case "$exemption" in
      exempt\ *) log "the sync exemption holds for ${head_sha:0:7}" ;;
      *) die 1 "$base is not green, and the sync exemption no longer holds for ${head_sha:0:7}: ${exemption#not }; not merging" ;;
    esac
  fi
fi

# --- 5. confirm and merge -------------------------------------------------------------
if [ "$assume_yes" -ne 1 ]; then
  [ -t 0 ] || die 1 "no terminal to confirm; re-run with --yes after the maintainer confirmed"
  printf 'merge-pr: merge #%s into %s (%s) at %s? [y/N] ' "$pr" "$base" "$method_name" "${head_sha:0:7}"
  read -r answer
  case "$answer" in y|Y|yes|YES) ;; *) die 1 "not confirmed; nothing merged" ;; esac
fi

log "merging #$pr ($method_name) at ${head_sha:0:7}"
body_args=()
if [ "$release" -eq 0 ]; then
  body_file="$(mktemp)" trailers_file="$(mktemp)"
  trap 'rm -f "$body_file" "$trailers_file"' EXIT
  # the branch commits' messages: their Co-Authored-By trailers go into the squash body (ADR-0018)
  gh pr view "$pr" --repo "$repo" --json commits --jq '.commits[].messageBody' > "$trailers_file" \
    || die 3 "could not read the commits of #$pr for the squash commit body"
  gh pr view "$pr" --repo "$repo" --json body --jq .body \
    | python3 "$(cd "$(dirname "$0")" && pwd)/squash_body.py" --trailers-from "$trailers_file" > "$body_file" \
    || die 3 "could not prepare the squash commit body"
  body_args=(--body-file "$body_file")
fi
gh pr merge "$pr" --repo "$repo" "$method" --match-head-commit "$head_sha" \
  --subject "$title (#$pr)" ${body_args[@]+"${body_args[@]}"} \
  || die 3 "merge rejected (head changed or GitHub refused); run again"
log "merged #$pr into $base; locally: git switch $base && git pull --ff-only"
if [ "$release" -eq 1 ]; then
  # FR-32, ADR-0060: the tag and the GitHub Release follow on the maintainer's one yes.
  version="$(printf '%s' "$title" | sed -nE 's/^chore\(release\): #[0-9]+ v([0-9]+\.[0-9]+\.[0-9]+)$/\1/p')"
  log "next, on the maintainer's yes: scripts/release.py publish --version ${version:-<X.Y.Z>} (docs/runbooks/release.md)"
fi
