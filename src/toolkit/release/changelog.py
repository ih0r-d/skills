"""Render explicit, published-baseline ranges with git-cliff."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from toolkit import installer as skills
from .github import GitHub
from toolkit.installer import SkillError
from toolkit.versioning import git

CONFIG = skills.REPOSITORY / "cliff.toml"

GITHUB_ORIGIN = re.compile(r"(?:git@github\.com:|ssh://git@github\.com/|https://github\.com/)"
                           r"([A-Za-z0-9-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?")


def github_repository() -> str:
    urls = [git("remote", "get-url", *args, "--all", "origin").decode().splitlines()
            for args in ((), ("--push",))]
    matches = [GITHUB_ORIGIN.fullmatch(value[0]) if len(value) == 1 else None for value in urls]
    if not all(matches) or matches[0][1].lower() != matches[1][1].lower():
        raise SkillError("Configure one GitHub repository as both the fetch and push URL for origin")
    return matches[0][1]


def skill_paths(revision_range: str, skill: str, current_path: str) -> set[str]:
    paths = {current_path}
    # A relocation touches SKILL.md even when its bytes are unchanged. Finding
    # these paths also covers intermediate category locations and the flat layout.
    files = git("log", "--full-history", "--no-renames", "--format=", "--name-only", "-z", revision_range,
                "--", f":(glob)skills/*/{skill}/SKILL.md", f":(literal)skills/{skill}/SKILL.md")
    paths.update(os.fsdecode(path).removesuffix("/SKILL.md") for path in files.split(b"\0") if path)
    return paths


def render_changes(commit: str, base: str | None, *, skill: str | None = None, path: str = "") -> str:
    if base == commit:
        return ""
    revision_range = f"{base}..{commit}" if base else commit
    command = ["git-cliff", "--repository", str(skills.REPOSITORY),
               "--offline", "--no-exec", "--strip", "all"]
    if skill:
        for directory in sorted(skill_paths(revision_range, skill, path)):
            command.extend(["--include-path", directory + "/**"])
    # Exclude ambient git-cliff overrides and credentials from changelog rendering.
    env = {key: value for key, value in os.environ.items()
           if not key.startswith("GIT_CLIFF") and not key.endswith("_TOKEN")}
    try:
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / CONFIG.name
            config.write_bytes(git("show", f"{commit}:{CONFIG.name}"))
            result = subprocess.run([*command, "--config", str(config), "--", revision_range],
                                    cwd=skills.REPOSITORY, env=env,
                                    capture_output=True, check=True, text=True, timeout=60)
    except FileNotFoundError as error:
        raise SkillError("Install git-cliff 2.14.2 to generate changelogs and prepare release notes") from error
    except subprocess.SubprocessError as error:
        raise SkillError(f"git-cliff could not render the selected history {revision_range}") from error
    return result.stdout.strip()


def main() -> int:
    from .publish import released_history
    from .candidate import read_candidate, render, require_published_preparation, source_file, unreleased_notes
    from toolkit.versioning import baseline_snapshot

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rev", required=True, help="Committed changelog or release candidate to verify")
    parser.add_argument("--check", action="store_true", help="Verify CHANGELOG.md without writing it")
    args = parser.parse_args()
    try:
        revision = git("rev-parse", "--verify", "--end-of-options", f"{args.rev}^{{commit}}").decode().strip()
        text = source_file(revision, "CHANGELOG.md")
        notes = unreleased_notes(text)
        if prepared := read_candidate(text, allow_unreleased=notes is not None):
            remote = GitHub(github_repository(), os.environ.get("GH_TOKEN", ""), public=True)
            history = released_history(remote)
            if notes is None:
                text = render(prepared, baseline_snapshot(revision)[1], history)
            else:
                require_published_preparation(prepared, history)
        output = skills.REPOSITORY / "CHANGELOG.md"
        if args.check:
            if output.read_text(encoding="utf-8") != text:
                raise SkillError("CHANGELOG.md differs from the expected changelog for the selected revision")
            print("PASS: CHANGELOG.md matches the selected revision")
        else:
            existing_notes = unreleased_notes(output.read_text(encoding="utf-8")) if output.exists() else None
            if existing_notes and existing_notes != unreleased_notes(text):
                raise SkillError("Preserve the working changelog's Unreleased notes before regenerating history")
            output.write_text(text, encoding="utf-8")
            print("Wrote CHANGELOG.md for the selected revision")
    except (SkillError, OSError, KeyError, TypeError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
