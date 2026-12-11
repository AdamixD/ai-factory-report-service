#!/usr/bin/env bash
# ai-factory extension: create the work branch <type>/<issue>-<slug> and name
# the spec directory specs/<issue, 3 digits>-<slug> (constitution, "Branching
# and Delivery"; ADR-0004), then claim the issue for the person running it
# (`gh issue edit <issue> --add-assignee @me`; core ADR-0109): the claim is what
# shows the work as In Progress in Jira. A claim that cannot be made (no gh, not
# signed in, refused) is a warning: the branch stays and the script exits 0.
#
# Usage: create-feature-branch.sh --type <type> --issue <number> --short-name <slug>
#                                 [--base <branch>] [--json] [--dry-run]
#
# Exit codes: 0 ok (the claim made or warned about), 1 refused (invalid input,
# existing branch or spec directory, git failure), 2 usage error.
set -euo pipefail

# The types and the base per type are scripts/ci/process_rules.py's CREATED_TYPES and
# branch_base (bash cannot import Python); scripts/tests/test_process_rules.py fails
# when they differ. No `sync`: product sync creates sync/<issue>-core-vX.Y.Z (ADR-0064).
TYPES="feat fix chore docs refactor spike hotfix"
TYPE="" ISSUE="" SLUG="" BASE="" JSON=false DRY_RUN=false

usage() {
    sed -n '/^# Usage:/{N;p;}' "$0" | sed 's/^# //' >&2
    exit 2
}

while [ $# -gt 0 ]; do
    case "$1" in
        --type) [ $# -ge 2 ] || usage; TYPE="$2"; shift ;;
        --issue) [ $# -ge 2 ] || usage; ISSUE="${2#\#}"; shift ;;
        --short-name) [ $# -ge 2 ] || usage; SLUG="$2"; shift ;;
        --base) [ $# -ge 2 ] || usage; BASE="$2"; shift ;;
        --json) JSON=true ;;
        --dry-run) DRY_RUN=true ;;
        -h|--help) usage ;;
        *) echo "Error: unknown argument: $1" >&2; usage ;;
    esac
    shift
done

fail() { echo "Error: $*" >&2; exit 1; }

[ -n "$TYPE" ] && [ -n "$ISSUE" ] && [ -n "$SLUG" ] || usage
case " $TYPES " in
    *" $TYPE "*) ;;
    *) fail "type '$TYPE' is not one of: $TYPES" ;;
esac
[[ "$ISSUE" =~ ^[1-9][0-9]*$ ]] || fail "issue must be a positive GitHub issue number, got '$ISSUE'"
[ "$ISSUE" -le 999999 ] || fail "issue number '$ISSUE' is out of range"

SLUG=$(printf '%s' "$SLUG" | LC_ALL=C tr '[:upper:]' '[:lower:]' \
    | LC_ALL=C sed -e 's/[^a-z0-9]/-/g' -e 's/--*/-/g' -e 's/^-//' -e 's/-$//')
[ -n "$SLUG" ] || fail "short name is empty after cleaning"

if [ -z "$BASE" ]; then
    if [ "$TYPE" = hotfix ]; then BASE=main; else BASE=develop; fi
fi

BRANCH_NAME="$TYPE/$ISSUE-$SLUG"
FEATURE_NUM=$(printf '%03d' "$ISSUE")
FEATURE_DIR="specs/$FEATURE_NUM-$SLUG"

git rev-parse --is-inside-work-tree >/dev/null 2>&1 || fail "not inside a git repository"
ROOT=$(git rev-parse --show-toplevel)
cd "$ROOT"

git check-ref-format --branch "$BRANCH_NAME" >/dev/null 2>&1 || fail "invalid branch name '$BRANCH_NAME'"
for existing in specs/"$FEATURE_NUM"-*; do
    [ -e "$existing" ] && fail "a spec directory for issue #$ISSUE already exists: $existing"
done
if git show-ref --verify --quiet "refs/heads/$BRANCH_NAME"; then
    fail "branch '$BRANCH_NAME' already exists"
fi
git rev-parse --verify --quiet "refs/heads/$BASE" >/dev/null || fail "base branch '$BASE' does not exist locally"

CLAIMED=false
if [ "$DRY_RUN" = false ]; then
    git switch --quiet --create "$BRANCH_NAME" "$BASE" || fail "could not create '$BRANCH_NAME' from '$BASE'"
    claim_error=""
    if ! command -v gh >/dev/null 2>&1; then
        claim_error="gh is not installed"
    elif ! claim_out=$(gh issue edit "$ISSUE" --add-assignee @me 2>&1 </dev/null); then
        claim_error=$(printf '%s\n' "$claim_out" | sed -n '/[^[:space:]]/{p;q;}')
        [ -n "$claim_error" ] || claim_error="gh exited with an error"
    fi
    if [ -z "$claim_error" ]; then
        CLAIMED=true
    else
        echo "Warning: branch $BRANCH_NAME is created, but issue #$ISSUE is not claimed: $claim_error." \
            "Claim it with: gh issue edit $ISSUE --add-assignee @me" >&2
    fi
fi

if [ "$JSON" = true ]; then
    printf '{"BRANCH_NAME":"%s","FEATURE_NUM":"%s","SPECIFY_FEATURE_DIRECTORY":"%s","BASE":"%s","DRY_RUN":%s,"CLAIMED":%s}\n' \
        "$BRANCH_NAME" "$FEATURE_NUM" "$FEATURE_DIR" "$BASE" "$DRY_RUN" "$CLAIMED"
else
    echo "BRANCH_NAME: $BRANCH_NAME"
    echo "FEATURE_NUM: $FEATURE_NUM"
    echo "SPECIFY_FEATURE_DIRECTORY: $FEATURE_DIR"
    echo "BASE: $BASE"
    if [ "$CLAIMED" = true ]; then echo "CLAIMED: @me"; else echo "CLAIMED: no"; fi
fi
