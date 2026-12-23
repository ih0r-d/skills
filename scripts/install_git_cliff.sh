#!/usr/bin/env bash
# Install the pinned git-cliff build on the release workflow's Ubuntu runner.
set -euo pipefail

cd -- "${RUNNER_TEMP:?Expected GitHub Actions runner temporary directory}"
archive=git-cliff-2.14.2-x86_64-unknown-linux-gnu.tar.gz
curl --fail --silent --show-error --location --retry 2 --max-time 30 \
  --output "$archive" "https://github.com/orhun/git-cliff/releases/download/v2.14.2/$archive"
printf '%s  %s\n' 24f397c733add5390fdceee3a2088588ab0d5f944ce00d34cb7029b888cf2db4 "$archive" \
  | sha256sum --check --strict
tar -xzf "$archive" git-cliff-2.14.2/git-cliff
printf '%s\n' "$RUNNER_TEMP/git-cliff-2.14.2" >> "${GITHUB_PATH:?Expected GitHub Actions PATH file}"
