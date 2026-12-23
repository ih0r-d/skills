#!/usr/bin/env python3
"""Build and verify portable skill archives from a committed Git revision."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import io
import json
from pathlib import Path
import stat
import sys
import tempfile
import unicodedata
from typing import Any
from zipfile import BadZipFile, LargeZipFile, ZIP_STORED, ZipFile, ZipInfo

from toolkit import installer as skills
from toolkit import versioning

MODES = ("toolkit", "skills", "combined")
DIST = skills.REPOSITORY / "dist"
MANIFEST = "manifest.json"
SUMS = "SHA256SUMS"
ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)
FILE_MODES = {"100644": stat.S_IFREG | 0o644, "100755": stat.S_IFREG | 0o755}
WINDOWS_DEVICES = {"aux", "con", "nul", "prn", *(f"{port}{n}" for port in ("com", "lpt") for n in "123456789¹²³")}

# Each member records its Unix file mode and exact Git blob bytes.
Entries = dict[str, tuple[int, bytes]]


@dataclass(frozen=True)
class Artifact:
    filename: str
    skill_id: str | None
    entries: Entries


@dataclass(frozen=True)
class Batch:
    metadata: dict[str, Any]
    artifacts: list[Artifact]


def validate_member_names(names: list[str]) -> None:
    files: set[str] = set()
    prefixes: dict[str, str] = {}
    directories: set[str] = set()
    for name in names:
        parts = name.split("/")
        if (any(part in {"", ".", ".."} or part.casefold() == ".git" or part.endswith((".", " "))
                or part.split(".", 1)[0].rstrip().casefold() in WINDOWS_DEVICES for part in parts)
                or any(ch in name for ch in '\\:<>"|?*')
                or any(ord(ch) < 32 or ord(ch) == 127 for ch in name)):
            raise skills.SkillError(f"Unsafe archive path {name!r}")
        if name in files:
            raise skills.SkillError(f"Duplicate ZIP entry {name!r}")
        files.add(name)
        for index in range(1, len(parts) + 1):
            prefix = "/".join(parts[:index])
            key = unicodedata.normalize("NFC", prefix).casefold()
            if prefixes.setdefault(key, prefix) != prefix:
                raise skills.SkillError(f"Archive paths collide: {prefix!r} and {prefixes[key]!r}")
            if index < len(parts):
                directories.add(prefix)
    if files & directories:
        raise skills.SkillError(f"Archive path is both a file and directory: {min(files & directories)!r}")


def select_skills(mode: str, names: list[str], all_skills: bool,
                  packages: dict[str, versioning.Package]) -> list[str]:
    if mode not in MODES:
        raise skills.SkillError(f"Unknown packaging mode {mode!r}")
    if mode == "toolkit":
        if names or all_skills:
            raise skills.SkillError("Use combined mode to include standalone skills with the toolkit")
        return []
    selected = sorted(packages) if all_skills else sorted(names)
    if not selected:
        raise skills.SkillError("Select standalone packages using --skill ID or --all-skills")
    if len(set(selected)) != len(selected):
        raise skills.SkillError("Specify each skill only once")
    unknown = sorted(set(selected) - packages.keys())
    if unknown:
        raise skills.SkillError(f"Unknown skill IDs: {', '.join(repr(name) for name in unknown)}")
    return selected


def blob_entries(files: dict[str, tuple[str, str]], blobs: dict[str, bytes], prefix: str = "") -> Entries:
    entries = {}
    for path, (mode, oid) in sorted(files.items()):
        if mode not in FILE_MODES:
            raise skills.SkillError(f"Unsupported Git mode {mode} for {prefix}{path}")
        if oid not in blobs:
            blobs[oid] = versioning.git("cat-file", "blob", oid)
        entries[path] = (FILE_MODES[mode], blobs[oid])
    return entries


def package_entries(packages: dict[str, versioning.Package], included: list[str]) -> dict[str, Entries]:
    entries = {}
    blobs: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="skill-package-") as temporary:
        for name in included:
            package = packages[name]
            validate_member_names(list(package.files))
            directory = Path(temporary) / name
            files = blob_entries(package.files, blobs, package.path + "/")
            for path, (_, data) in files.items():
                target = directory / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            issues = skills.validate_skill(directory)
            if issues:
                raise skills.SkillError("Invalid committed skill package: " + "\n".join(issues))
            entries[name] = files
    return entries


def plan(revision: str, mode: str, names: list[str], all_skills: bool = False) -> Batch:
    commit, snapshot = versioning.baseline_snapshot(revision)
    version = snapshot.catalog["version"]
    if version is None or snapshot.catalog_file is None:
        raise skills.SkillError("Source revision has no version metadata. Choose a commit with a versioned catalog.")
    packages = snapshot.packages
    selected = select_skills(mode, names, all_skills, packages)
    toolkit = mode in {"toolkit", "combined"}
    included = sorted(packages) if toolkit else selected
    metadata = {"product": snapshot.catalog["name"], "mode": mode, "source_revision": commit}
    if toolkit:
        metadata["toolkit_version"] = version
    metadata["skills"] = {name: packages[name].version for name in included}
    entries = package_entries(packages, included)
    distribution = blob_entries(snapshot.distribution_files, {})
    for path, (_, data) in distribution.items():
        if not data.strip():
            raise skills.SkillError(f"Empty distribution file: {path}")

    artifacts = []
    if toolkit:
        catalog_mode, catalog_data = snapshot.catalog_file
        catalog = {"catalog.json": (FILE_MODES[catalog_mode], catalog_data)}
        files = {f"{packages[name].path}/{path}": entry
                 for name in included for path, entry in entries[name].items()}
        for root in versioning.WORKFLOW_ROOTS:
            if root in snapshot.workflow_files:
                raise skills.SkillError(f"Expected {root}/ to be a committed directory")
        workflow_files = blob_entries(snapshot.workflow_files, {})
        payload = catalog | files | workflow_files | distribution
        artifacts.append(Artifact(f"{metadata['product']}-{version}.zip", None, payload))
    for name in selected:
        validate_member_names([*entries[name], *distribution])
        files = {f"{name}/{path}": entry for path, entry in (entries[name] | distribution).items()}
        artifacts.append(Artifact(f"{name}-{packages[name].version}.zip", name, files))
    validate_member_names([artifact.filename for artifact in artifacts])
    for artifact in artifacts:
        validate_member_names(list(artifact.entries))
    return Batch(metadata, sorted(artifacts, key=lambda artifact: artifact.filename))


def archive_bytes(entries: Entries) -> bytes:
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", allowZip64=False) as archive:
        for path, (mode, contents) in sorted(entries.items()):
            member = ZipInfo(path, ZIP_TIMESTAMP)
            member.create_system = 3  # Unix modes regardless of the build host.
            member.external_attr = mode << 16
            member.compress_type = ZIP_STORED
            archive.writestr(member, contents)
    return buffer.getvalue()


def metadata_files(batch: Batch, archives: dict[str, bytes]) -> dict[str, bytes]:
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in archives.items()}
    records = [{"filename": item.filename, "skill_id": item.skill_id,
                "size": len(archives[item.filename]), "sha256": hashes[item.filename]}
               for item in batch.artifacts]
    manifest = (json.dumps({**batch.metadata, "artifacts": records}, ensure_ascii=False, indent=2) + "\n").encode()
    hashes[MANIFEST] = hashlib.sha256(manifest).hexdigest()
    sums = "".join(f"{hashes[name]}  {name}\n" for name in sorted(hashes)).encode()
    return {MANIFEST: manifest, SUMS: sums}


def output_directory(path: Path) -> Path:
    if path.is_symlink():
        raise skills.SkillError(f"Output must be a real directory: {path}")
    path = path.resolve()
    root = skills.REPOSITORY.resolve()
    source_directories = ("skills", ".git", *versioning.WORKFLOW_ROOTS)
    if root.is_relative_to(path) or any(path.is_relative_to(root / name) for name in source_directories):
        raise skills.SkillError("Choose a dedicated output directory outside the source packages and Git metadata")
    if path.exists() and not path.is_dir():
        raise skills.SkillError(f"Output must be a directory: {path}")
    return path


def check_output_files(directory: Path, names: set[str]) -> None:
    actual = {file.name for file in directory.iterdir()}
    if names != actual:
        missing = sorted(names - actual)
        unexpected = sorted(actual - names)
        raise skills.SkillError(f"Output file set does not match the batch. Missing: {missing}; unexpected: {unexpected}")
    for name in sorted(names):
        file = directory / name
        if file.is_symlink() or not file.is_file():
            raise skills.SkillError(f"Expected a regular output file: {name}")


def write_batch(output: Path, files: dict[str, bytes]) -> None:
    if output.exists() and any(output.iterdir()):
        check_output_files(output, set(files))
        if any((output / name).read_bytes() != data for name, data in files.items()):
            raise skills.SkillError("Output already contains different artifacts or metadata. Choose an empty directory.")
        return
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".skill-package-") as temporary:
        staged = Path(temporary) / "batch"
        staged.mkdir()
        for name, data in files.items():
            (staged / name).write_bytes(data)
        # Rename within the output filesystem. A concurrent nonempty batch cannot be replaced.
        staged.rename(output)


def build_batch(batch: Batch, output: Path) -> None:
    archives = {artifact.filename: archive_bytes(artifact.entries) for artifact in batch.artifacts}
    write_batch(output, {**archives, **metadata_files(batch, archives)})


def read_manifest(output: Path) -> dict[str, Any]:
    path = output / MANIFEST
    if path.is_symlink() or not path.is_file():
        raise skills.SkillError(f"Expected a regular {MANIFEST} in the output directory")
    try:
        manifest = json.loads(path.read_bytes().decode("utf-8"), object_pairs_hook=skills.unique_catalog_keys)
    except ValueError as error:
        raise skills.SkillError(f"Invalid {MANIFEST}: {error}") from error
    if not isinstance(manifest, dict) or not isinstance(manifest.get("source_revision"), str):
        raise skills.SkillError(f"Invalid {MANIFEST}: missing source revision")
    return manifest


def verify_archive(artifact: Artifact, contents: bytes) -> None:
    try:
        with ZipFile(io.BytesIO(contents)) as archive:
            members = archive.infolist()
            names = [member.orig_filename for member in members]
            validate_member_names(names)
            missing = sorted(artifact.entries.keys() - set(names))
            unexpected = sorted(set(names) - artifact.entries.keys())
            if missing or unexpected:
                raise skills.SkillError(f"Missing entries: {missing}; unexpected entries: {unexpected}")
            for member in members:
                mode, data = artifact.entries[member.orig_filename]
                if member.create_system != 3 or member.external_attr >> 16 != mode:
                    raise skills.SkillError(f"Unexpected file mode for {member.orig_filename!r}")
                if (member.compress_type != ZIP_STORED or member.file_size != len(data)
                        or member.compress_size != len(data) or member.flag_bits & 1):
                    raise skills.SkillError(f"Unexpected size or ZIP encoding for {member.orig_filename!r}")
                if archive.read(member) != data:
                    raise skills.SkillError(f"Contents differ from Git for {member.orig_filename!r}")
        if contents != archive_bytes(artifact.entries):
            raise skills.SkillError("ZIP metadata or file order differs from the canonical build")
    except (BadZipFile, skills.SkillError, RuntimeError, UnicodeError) as error:
        raise skills.SkillError(f"{artifact.filename}: {error}") from error


def verify_batch(output: Path, revision: str) -> Batch:
    manifest = read_manifest(output)
    records = manifest.get("artifacts")
    if not isinstance(records, list) or any(not isinstance(item, dict) or
            (item.get("skill_id") is not None and not isinstance(item["skill_id"], str)) for item in records):
        raise skills.SkillError(f"Invalid artifact records in {MANIFEST}")
    names = [item["skill_id"] for item in records if item.get("skill_id") is not None]
    batch = plan(revision, manifest.get("mode"), names)
    if manifest["source_revision"] != batch.metadata["source_revision"]:
        raise skills.SkillError("Manifest source revision does not match --rev")
    check_output_files(output, {MANIFEST, SUMS, *(artifact.filename for artifact in batch.artifacts)})

    archives = {}
    for artifact in batch.artifacts:
        data = (output / artifact.filename).read_bytes()
        verify_archive(artifact, data)
        archives[artifact.filename] = data
    for name, data in metadata_files(batch, archives).items():
        if (output / name).read_bytes() != data:
            raise skills.SkillError(f"{name} does not match the verified artifacts and source revision")
    return batch


def clean(output: Path) -> None:
    if not output.exists() or not any(output.iterdir()):
        return
    # Delete only the regular files in an intact generated batch, never a directory tree.
    batch = verify_batch(output, read_manifest(output)["source_revision"])
    for name in [*(artifact.filename for artifact in batch.artifacts), SUMS, MANIFEST]:
        (output / name).unlink()


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="package_skills.py", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build", help="Generate an immutable output batch")
    build.add_argument("mode", choices=MODES)
    selection = build.add_mutually_exclusive_group()
    selection.add_argument("--skill", action="append", default=[], metavar="ID", help="Repeat to select several skills")
    selection.add_argument("--all-skills", action="store_true", help="Select every standalone skill archive")
    verify = commands.add_parser("verify", help="Verify a complete output batch against Git")
    cleanup = commands.add_parser("clean", help="Remove an intact generated batch")
    for command in (build, verify):
        command.add_argument("--rev", required=True, metavar="REV", help="Explicit local source commit or ref")
    for command in (build, verify, cleanup):
        command.add_argument("--output", type=Path, default=DIST, metavar="DIR", help="Batch directory (default: dist/)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = create_parser().parse_args(argv)
    try:
        output = output_directory(args.output)
        if args.command == "build":
            batch = plan(args.rev, args.mode, args.skill, args.all_skills)
            build_batch(batch, output)
            print(f"Built {len(batch.artifacts)} archives in {output}")
        elif args.command == "verify":
            batch = verify_batch(output, args.rev)
            print(f"Verified {len(batch.artifacts)} archives from {batch.metadata['source_revision']}")
        else:
            clean(output)
            print(f"Clean: {output}")
    except (skills.SkillError, OSError, ValueError, RuntimeError, LargeZipFile) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
