
#!/usr/bin/env python3
"""Manage the unified toolkit release version and compare Git baselines."""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from typing import Any

from toolkit import installer as skills

INCREMENTS = ("major", "minor", "patch")
WORKFLOW_ROOTS = ("agents", "workflows")
DISTRIBUTION_FILES = ("LICENSE", "NOTICE")


def increment(version: str, kind: str) -> str:
    parts = list(skills.version_parts(version))
    if kind not in INCREMENTS:
        raise skills.SkillError(f"Unknown increment {kind!r}")
    index = INCREMENTS.index(kind)
    parts[index] += 1
    parts[index + 1:] = [0] * (2 - index)
    return ".".join(map(str, parts))


def bump_catalog(catalog: dict[str, Any], args: argparse.Namespace) -> list[tuple[str, str, str]]:
    before = catalog["version"]
    after = increment(before, args.increment)
    catalog["version"] = after
    return [(catalog["name"], before, after)]


def apply_bump(args: argparse.Namespace) -> list[tuple[str, str, str]]:
    path = skills.CATALOG
    if args.dry_run:
        return bump_catalog(skills.read_catalog(), args)

    # The exclusively created sibling doubles as a lock for concurrent bump commands.
    staged = path.with_name(f".{path.name}.tmp")
    try:
        stream = staged.open("xb")
    except FileExistsError as error:
        raise skills.SkillError(f"Another bump may be in progress: {staged.name} already exists") from error
    try:
        with stream:
            original = path.read_bytes()
            catalog = skills.parse_catalog(original)
            changes = bump_catalog(catalog, args)
            data = json.dumps(catalog, ensure_ascii=False, indent=2) + "\n"
            stream.write(data.encode("utf-8"))
            staged.chmod(stat.S_IMODE(path.stat().st_mode))
        if path.read_bytes() != original:
            raise skills.SkillError("catalog.json changed during the bump. Recheck the catalog and retry.")
        staged.replace(path)
    except BaseException:
        staged.unlink(missing_ok=True)
        raise
    return changes


def git(*args: str, input_data: bytes | None = None, overrides: dict[str, str] | None = None) -> bytes:
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "",
           **(overrides or {})}
    try:
        return subprocess.run(["git", *args], cwd=skills.REPOSITORY, env=env, check=True, input=input_data,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout
    except subprocess.CalledProcessError as error:
        raise skills.SkillError(os.fsdecode(error.stderr).strip() or "Git command failed") from error


@dataclass(frozen=True)
class Package:
    path: str
    version: str | None
    files: dict[str, tuple[str, str]]


@dataclass(frozen=True)
class Snapshot:
    catalog: dict[str, Any]
    packages: dict[str, Package]
    catalog_file: tuple[str, bytes] | None = None
    workflow_files: dict[str, tuple[str, str]] = field(default_factory=dict)
    distribution_files: dict[str, tuple[str, str]] = field(default_factory=dict)


def baseline_snapshot(revision: str) -> tuple[str, Snapshot]:
    try:
        commit = git("rev-parse", "--verify", "--end-of-options", f"{revision}^{{commit}}").decode().strip()
    except skills.SkillError as error:
        raise skills.SkillError(f"Cannot resolve baseline {revision!r}. Choose a local Git commit, branch, or tag.") from error
    try:
        catalog_bytes = git("show", f"{commit}:catalog.json")
        catalog = skills.parse_catalog(catalog_bytes, allow_legacy=True)
        tree = {}
        roots = ("catalog.json", "skills", *WORKFLOW_ROOTS, *DISTRIBUTION_FILES)
        for record in git("ls-tree", "-rz", commit, "--", *roots).split(b"\0"):
            if record:
                metadata, path = record.split(b"\t", 1)
                mode, _, oid = metadata.decode().split()
                name = os.fsdecode(path)
                if name.split("/", 1)[0] in DISTRIBUTION_FILES and ("/" in name or mode != "100644"):
                    raise skills.SkillError(f"Expected a regular non-executable distribution file: {name}")
                tree[name] = (mode, oid)
        catalog_mode = tree.get("catalog.json", (None, None))[0]
        if catalog_mode not in {"100644", "100755"}:
            raise skills.SkillError("Expected catalog.json to be a committed regular file")

        packages = {}
        for category, entry in skills.catalog_entries(catalog):
            name = entry["id"]
            path = f"skills/{category}/{name}"
            if f"{path}/SKILL.md" not in tree and catalog["version"] is None:
                path = f"skills/{name}"
            if f"{path}/SKILL.md" not in tree:
                raise skills.SkillError(f"catalog skill {name!r} has no tracked SKILL.md at {path}")
            prefix = path + "/"
            files = {file[len(prefix):]: data for file, data in tree.items() if file.startswith(prefix)}
            packages[name] = Package(path, entry.get("version", catalog["version"]), files)
    except skills.SkillError as error:
        raise skills.SkillError(f"Cannot read baseline {revision!r}: {error}") from error
    workflows = {path: entry for path, entry in tree.items() if path.split("/", 1)[0] in WORKFLOW_ROOTS}
    distribution = {name: tree[name] for name in DISTRIBUTION_FILES if name in tree}
    return commit, Snapshot(catalog, packages, (catalog_mode, catalog_bytes), workflows, distribution)


def validate_layout(catalog: dict[str, Any]) -> None:
    locations = skills.discover_skill_locations()
    complete = {path.name for path in locations if not skills.is_redirect(path)
                and (path / "SKILL.md").is_file() and not (path / "SKILL.md").is_symlink()}
    issues = skills.catalog_layout_issues(catalog, complete, locations)
    if issues:
        raise skills.SkillError("\n".join(issues))


def working_blob(file: Path, algorithm: str) -> tuple[str, str]:
    data = file.read_bytes()
    mode = "100755" if file.stat().st_mode & stat.S_IXUSR else "100644"
    digest = hashlib.new(algorithm, usedforsecurity=False)
    digest.update(f"blob {len(data)}\0".encode())
    digest.update(data)
    return mode, digest.hexdigest()


def working_files(directory: Path, algorithm: str) -> dict[str, tuple[str, str]]:
    files = {}
    for file in skills.tree_entries(directory):
        if file.is_file():
            files[file.relative_to(directory).as_posix()] = working_blob(file, algorithm)
    return files


def working_snapshot(catalog: dict[str, Any]) -> Snapshot:
    algorithm = git("rev-parse", "--show-object-format").decode().strip()
    packages = {}
    for category, entry in skills.catalog_entries(catalog):
        path = f"skills/{category}/{entry['id']}"
        files = working_files(skills.REPOSITORY / path, algorithm)
        packages[entry["id"]] = Package(path, catalog["version"], files)
    workflows = {}
    for name in WORKFLOW_ROOTS:
        directory = skills.REPOSITORY / name
        if directory.exists() or skills.is_redirect(directory):
            workflows.update({f"{name}/{path}": data for path, data in working_files(directory, algorithm).items()})
    distribution = {}
    for name in DISTRIBUTION_FILES:
        path = skills.REPOSITORY / name
        if skills.is_redirect(path) or (path.exists() and not path.is_file()):
            raise skills.SkillError(f"Expected a regular distribution file: {name}")
        if path.is_file():
            distribution[name] = working_blob(path, algorithm)
    return Snapshot(catalog, packages, workflow_files=workflows, distribution_files=distribution)


def version_change(before: str | None, after: str | None) -> dict[str, Any]:
    return {"before": before, "after": after,
            "changed": before != after if before is not None and after is not None else None}


def compare(commit: str, baseline: Snapshot, current: Snapshot) -> dict[str, Any]:
    changes = []
    for name in sorted(baseline.packages.keys() | current.packages.keys()):
        before = baseline.packages.get(name)
        after = current.packages.get(name)
        if before is None:
            status = "added"
        elif after is None:
            status = "removed"
        else:
            changed = before.files != after.files or baseline.distribution_files != current.distribution_files
            status = "modified" if changed else "unchanged"
        changes.append({"id": name, "status": status,
                        "version": version_change(before.version if before else None, after.version if after else None),
                        "path_before": before.path if before else None,
                        "path_after": after.path if after else None,
                        "relocated": bool(before and after and before.path != after.path)})
    return {"base": commit, "target": "working tree",
            "product_version": version_change(baseline.catalog["version"], current.catalog["version"]),
            "skills": changes}


def released_skill_issues(name: str, before: Package, after: Package) -> list[str]:
    if before.version is None:
        return [f"{name}: released baseline has no skill version metadata"]
    if skills.version_parts(after.version) < skills.version_parts(before.version):
        return [f"{name}: version regressed from {before.version} to {after.version}"]
    if before.version == after.version and before.files != after.files:
        return [f"{name}: package changed at already released version {after.version}"]
    return []


def released_toolkit_issues(baseline: Snapshot, current: Snapshot) -> list[str]:
    before = baseline.catalog["version"]
    after = current.catalog["version"]
    if before is None:
        return ["Toolkit baseline has no version metadata. Choose a versioned released revision."]

    issues = []
    if skills.version_parts(after) < skills.version_parts(before):
        issues.append(f"Toolkit version regressed from {before} to {after}")
    snapshot_changed = (baseline.catalog["categories"] != current.catalog["categories"]
                        or baseline.packages != current.packages
                        or baseline.workflow_files != current.workflow_files
                        or baseline.distribution_files != current.distribution_files)
    if before == after and snapshot_changed:
        issues.append(f"Toolkit catalog or package snapshot changed at already released version {after}")
    for name in sorted(baseline.packages.keys() & current.packages.keys()):
        issues.extend(released_skill_issues(name, baseline.packages[name], current.packages[name]))
    return issues


def check_released(toolkit_base: str, current: Snapshot) -> list[str]:
    baseline = baseline_snapshot(toolkit_base)[1]
    return [f"{toolkit_base}: {issue}" for issue in released_toolkit_issues(baseline, current)]


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("show", help="Print the current toolkit version")
    check = commands.add_parser("check", help="Validate catalog metadata and optionally check released baselines")
    check.add_argument("--rev", metavar="REV", help="Check a committed candidate instead of the working tree")
    check.add_argument("--toolkit-base", metavar="REV", help="Compare against an explicitly released toolkit revision")
    diff = commands.add_parser("diff", help="Compare a Git revision with the working tree")
    diff.add_argument("--base", required=True, metavar="REV")
    bump = commands.add_parser("bump", help="Increment explicitly selected versions")
    bump.add_argument("increment", choices=INCREMENTS)
    bump.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = create_parser().parse_args(argv)
    try:
        if args.command == "bump":
            prefix = "DRY RUN " if args.dry_run else ""
            for name, before, after in apply_bump(args):
                print(f"{prefix}{name}: {before} -> {after}")
            return 0

        candidate = None
        if args.command == "check" and args.rev is not None:
            _, candidate = baseline_snapshot(args.rev)
            if candidate.catalog["version"] is None:
                raise skills.SkillError("Candidate revision has no version metadata. Choose a versioned commit.")
        catalog = candidate.catalog if candidate is not None else skills.read_catalog()
        if args.command == "show":
            print(catalog["version"])
        else:
            if candidate is None:
                validate_layout(catalog)
            if args.command == "diff":
                commit, baseline = baseline_snapshot(args.base)
                print(json.dumps(compare(commit, baseline, working_snapshot(catalog)), indent=2))
            else:
                if args.toolkit_base is not None:
                    current = candidate if candidate is not None else working_snapshot(catalog)
                    issues = check_released(args.toolkit_base, current)
                    if issues:
                        print("\n".join(f"FAIL: {issue}" for issue in issues), file=sys.stderr)
                        return 1
                    print("PASS: catalog and explicit released baselines")
                else:
                    print("PASS: catalog versions and skill layout")
    except (skills.SkillError, OSError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
