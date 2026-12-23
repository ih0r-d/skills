#!/usr/bin/env bash
set -euo pipefail

if (( $# > 1 )); then
  printf 'Usage: bash scripts/scan_secrets.sh [REV]\n' >&2
  exit 2
fi
if ! command -v gitleaks >/dev/null || [[ "$(gitleaks version)" != 8.30.0 ]]; then
  printf 'Install Gitleaks 8.30.0 and put it on PATH.\n' >&2
  exit 2
fi
if [[ "$(git rev-parse --is-shallow-repository)" != false ]]; then
  printf 'Secret scanning requires a complete Git history. Fetch the missing history first.\n' >&2
  exit 2
fi
revision=$(git rev-parse --verify --end-of-options "${1:-HEAD}^{commit}")
cd -- "$(git rev-parse --show-toplevel)"

# Use the pinned binary's built-in rules without ambient config or ignore files.
unset GITLEAKS_CONFIG
export GITLEAKS_CONFIG_TOML=$'[extend]\nuseDefault = true'
exec gitleaks git --redact=100 --no-banner --no-color --exit-code=3 \
  --ignore-gitleaks-allow --gitleaks-ignore-path=/dev/null \
  --log-opts="--diff-merges=first-parent $revision --" .
