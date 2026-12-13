#!/usr/bin/env bash
set -euo pipefail

cd -- "$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
runner=(uv run --project tooling/spec --locked --no-python-downloads)

case "${1:-}" in
  platform)
    python3 -B tooling/skills.py validate
    python3 -B -m unittest discover -s tests -v
    bash tooling/check.sh syntax
    ;;
  syntax)
    for script in tooling/*.sh scripts/*.sh; do
      bash -n "$script"
    done
    sh -n evals/fixtures/shell/print-path.sh
    ;;
  spec)
    "${runner[@]}" python -B tooling/validate_yaml.py --spec
    "${runner[@]}" python -B -m unittest discover -s tests/specification -v
    ;;
  quality)
    shellcheck tooling/*.sh scripts/*.sh
    actionlint
    zizmor --offline --collect=all .
    ;;
  docs)
    "${runner[@]}" python -B tooling/generate_readme.py --check
    lychee --offline --include-fragments --no-progress \
      './*.md' './docs/**/*.md' './skills/**/*.md' './evals/**/*.md' './templates/**/*.md' \
      './agents/**/*.md' './workflows/**/*.md'
    ;;
  *)
    printf 'Usage: bash tooling/check.sh {platform|syntax|spec|quality|docs}\n' >&2
    exit 2
    ;;
esac
