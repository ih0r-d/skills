#!/usr/bin/env bash
set -euo pipefail

cd -- "$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
runner=(uv run --project tests/specification --locked --no-python-downloads)

case "${1:-}" in
  platform)
    python3 -B tooling/skills.py validate
    python3 -B -m unittest discover -s tests -v
    bash scripts/check.sh syntax
    ;;
  syntax)
    for script in scripts/*.sh; do
      bash -n "$script"
    done
    sh -n evals/fixtures/shell/print-path.sh
    ;;
  spec)
    PYTHONPATH="$PWD/src" "${runner[@]}" python -B -m toolkit.validation --spec
    "${runner[@]}" python -B -m unittest discover -s tests/specification -v
    ;;
  quality)
    shellcheck scripts/*.sh
    actionlint
    zizmor --offline --collect=all .
    ;;
  docs)
    PYTHONPATH="$PWD/src" "${runner[@]}" python -B -m toolkit.documentation --check
    lychee --offline --include-fragments --no-progress --exclude-path 'evals/promptfoo/node_modules/' \
      './*.md' './docs/**/*.md' './skills/**/*.md' './evals/**/*.md' './templates/**/*.md' \
      './agents/**/*.md' './workflows/**/*.md'
    ;;
  *)
    printf 'Usage: bash scripts/check.sh {platform|syntax|spec|quality|docs}\n' >&2
    exit 2
    ;;
esac
