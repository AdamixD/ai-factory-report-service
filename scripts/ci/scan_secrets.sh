#!/usr/bin/env bash
# Scan the commits of a CI event for secret values with gitleaks (CI `Secrets`, GR-SEC-001,
# ADR-0057). Run from the repository root by the job; managed into products.
#
# Environment:
#   GITLEAKS    path to the pinned gitleaks binary (required)
#   EVENT       github.event_name
#   BASE_SHA    pull request base, HEAD_SHA pull request head
#   BEFORE      push: the previous tip, GITHUB_SHA push: the new tip
#
# Rules: the default rules of gitleaks with the allowlist of `.gitleaks.toml` (managed by core,
# core ADR-0067); the scan refuses to run without that file.
#
# Range: a pull request scans base..head; a push scans before..sha; a new branch (before
# all zeros), a `before` missing from the history and a manual run scan the whole history.
# Values are redacted. Exit code 0 = no finding, 1 = a finding or an error.
set -euo pipefail

gitleaks="${GITLEAKS:?GITLEAKS must name the gitleaks binary}"
event="${EVENT:-}"
before="${BEFORE:-}"
range=""
if [ "$event" = pull_request ]; then
  range="${BASE_SHA:?BASE_SHA is required for a pull request}..${HEAD_SHA:?HEAD_SHA is required for a pull request}"
elif [ "$event" = push ] && [[ ! "$before" =~ ^0*$ ]] && git cat-file -e "$before^{commit}" 2>/dev/null; then
  range="$before..${GITHUB_SHA:?GITHUB_SHA is required for a push}"
fi

config=.gitleaks.toml
if [ ! -f "$config" ]; then
  echo "::error::$config is missing: it is a managed file of ai-factory-core (core ADR-0067); restore it with a core sync"
  exit 1
fi
args=(--config="$config")
if [ -n "$range" ]; then
  args+=(--log-opts="$range")
fi
echo "Scanning ${range:-the whole history}."
if ! "$gitleaks" git --no-banner --no-color --redact --verbose "${args[@]}" .; then
  echo "::error::GR-SEC-001 – a secret value is committed: revoke and rotate it first (GR-SEC-003), then remove it from the branch"
  exit 1
fi
