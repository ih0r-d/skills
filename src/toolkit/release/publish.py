"""Prepare and optionally publish a verified release bundle in GitHub Actions."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import dataclass, field
import hashlib
import os
from pathlib import Path
import re
import sys
import tempfile
import time

from . import changelog
from toolkit import packaging
from . import candidate as release_candidate
from toolkit import versioning
from .github import GitHub, GitHubError, RETRY_DELAYS, SHA
from .plan import Plan, Target, plan_for_revision, target_from_tag, verify_main_revision
from toolkit.installer import SkillError, version_parts

ASSETS = "assets"
NOTES = "notes.md"
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
MARKER = re.compile(r"<!-- engineering-agent-skills-release ([0-9a-f]{40}) (sha256:[0-9a-f]{64}) -->")


@dataclass(frozen=True)
class Published:
    commit: str
    snapshot: versioning.Snapshot


@dataclass
class History:
    releases: dict[str, dict]
    toolkit: Published | None
    skills: dict[str, Published]
    published: dict[str, Published] = field(default_factory=dict)


def flag(env: dict[str, str], name: str) -> bool:
    value = env.get(name, "false")
    if value not in {"true", "false"}:
        raise SkillError(f"{name} must be a boolean")
    return value == "true"


def csv(value: str, label: str) -> list[str]:
    entries = [entry.strip() for entry in value.split(",")] if value.strip() else []
    if "" in entries or len(entries) != len(set(entries)):
        raise SkillError(f"{label} must be a comma-separated list without empty or duplicate entries")
    return entries


def plan_from_env(env: dict[str, str]) -> Plan:
    revision = env.get("RELEASE_REVISION") or env.get("GITHUB_SHA", "")
    if not SHA.fullmatch(revision):
        raise SkillError("Select a full lowercase Git commit SHA or use the dispatch commit")
    mode = env.get("RELEASE_MODE", "toolkit")
    names = csv(env.get("RELEASE_SKILLS", ""), "Skills")
    all_skills = flag(env, "RELEASE_ALL_SKILLS")
    publish = flag(env, "RELEASE_PUBLISH")
    if mode != "toolkit" or names or all_skills:
        raise SkillError("New releases use one unified toolkit version and the v<VERSION> tag")
    plan = plan_for_revision(revision, "toolkit", [], False, publish)
    recovery_ids(env, {target.tag for target in plan.targets})
    return plan


def recovery_ids(env: dict[str, str], approved: set[str]) -> dict[str, int]:
    result = {}
    for entry in csv(env.get("RELEASE_RECOVER_DRAFTS", ""), "Draft recovery IDs"):
        tag, _, release_id = entry.partition("=")
        if tag not in approved or tag in result or not re.fullmatch(r"[1-9][0-9]{0,17}", release_id):
            raise SkillError("Draft recovery IDs must use approved tag=ID pairs with positive numeric IDs")
        result[tag] = int(release_id)
    if len(result) != len(set(result.values())):
        raise SkillError("Each draft recovery ID must be used at most once")
    return result


def asset_digests(records: list[dict]) -> dict[str, tuple[int, str]]:
    result = {}
    for asset in records:
        name, digest, size = (asset.get(key) for key in ("name", "digest", "size"))
        if (not isinstance(name, str) or name in result or not isinstance(digest, str)
                or not DIGEST.fullmatch(digest) or type(size) is not int or size < 0
                or asset.get("state") != "uploaded"):
            raise SkillError("GitHub returned an incomplete, failed, or duplicate release asset")
        result[name] = size, digest
    return result


def marker(body: str, tag: str) -> tuple[str, str]:
    match = MARKER.fullmatch(body.split("\n", 1)[0]) if isinstance(body, str) else None
    if not match:
        raise SkillError(f"Release {tag} has no verified source and checksum marker")
    return match[1], match[2]


def released_history(remote: GitHub) -> History:
    history = History({}, None, {})
    snapshots: dict[str, versioning.Snapshot] = {}
    seen_versions: dict[tuple[str, str], versioning.Package] = {}
    for record in sorted(remote.releases(), key=lambda item: item.get("tag_name") or ""):
        tag = record.get("tag_name")
        if not isinstance(tag, str) or not tag:
            raise SkillError("GitHub returned a release without a tag")
        target = target_from_tag(tag)
        if target is None:
            continue
        if tag in history.releases or type(record.get("draft")) is not bool:
            raise SkillError(f"Invalid or duplicate release record for {tag}")
        history.releases[tag] = record
        if record["draft"]:
            continue
        if record.get("prerelease") is not False or not record.get("published_at"):
            raise SkillError(f"Invalid published release metadata for {tag}")
        commit, digest = marker(record.get("body"), tag)
        if remote.tag_commit(tag) != commit:
            raise SkillError(f"Published release tag {tag} no longer resolves to its recorded commit")
        assets = asset_digests(remote.assets(record["id"]))
        if set(assets) != target.filenames or assets[packaging.SUMS][1] != digest:
            raise SkillError(f"Incomplete or conflicting assets for published release {tag}")
        if commit not in snapshots:
            _, snapshots[commit] = versioning.baseline_snapshot(commit)
        snapshot = snapshots[commit]
        published = Published(commit, snapshot)
        included = snapshot.packages
        if target.skill is None:
            if snapshot.catalog["version"] != target.version:
                raise SkillError(f"Toolkit version in {tag} disagrees with its committed catalog")
            if (history.toolkit is None or version_parts(target.version)
                    > version_parts(history.toolkit.snapshot.catalog["version"])):
                history.toolkit = published
        else:
            if target.skill not in included or included[target.skill].version != target.version:
                raise SkillError(f"Skill version in {tag} disagrees with its committed catalog")
            included = {target.skill: included[target.skill]}
        history.published[tag] = published
        for name, package in included.items():
            previous = seen_versions.setdefault((name, package.version), package)
            if previous.files != package.files:
                raise SkillError(f"Published history reused {name} {package.version} with different contents")
            latest = history.skills.get(name)
            if latest is None or version_parts(package.version) > version_parts(latest.snapshot.packages[name].version):
                history.skills[name] = published
    return history


def check_plan(plan: Plan, history: History, tag_commit: Callable[[str], str | None],
               *, require_tags: bool = False) -> None:
    toolkit = any(target.skill is None for target in plan.targets)
    issues = []
    if toolkit and history.toolkit is not None:
        issues.extend(versioning.released_toolkit_issues(history.toolkit.snapshot, plan.snapshot))
    included = plan.snapshot.packages.keys() if toolkit else {target.skill for target in plan.targets}
    for name in sorted(included & history.skills.keys()):
        baseline = history.skills[name].snapshot.packages[name]
        issues.extend(versioning.released_skill_issues(name, baseline, plan.snapshot.packages[name]))
    for target in plan.targets:
        commit = tag_commit(target.tag)
        if commit is None and (require_tags or target.tag in history.releases):
            issues.append(f"Expected existing approved tag {target.tag}")
        elif commit is not None and commit != plan.commit:
            issues.append(f"Tag {target.tag} already points to a different commit")
    if issues:
        raise SkillError("\n".join(dict.fromkeys(issues)))


def file_digest(path: Path) -> tuple[int, str]:
    data = path.read_bytes()
    return len(data), "sha256:" + hashlib.sha256(data).hexdigest()


def published_before(target: Target, commit: str, history: History) -> Published | None:
    ancestors = set(versioning.git("rev-list", commit).decode().splitlines())
    candidates = []
    for tag, published in history.published.items():
        earlier = target_from_tag(tag)
        if (earlier.skill == target.skill and published.commit in ancestors
                and version_parts(earlier.version) < version_parts(target.version)):
            candidates.append((version_parts(earlier.version), published))
    return max(candidates, key=lambda entry: entry[0])[1] if candidates else None


def release_notes(plan: Plan, target: Target, history: History, sums: Path,
                  prepared: release_candidate.Candidate | None = None) -> str:
    lines = [f"<!-- engineering-agent-skills-release {plan.commit} {file_digest(sums)[1]} -->", "",
             f"# {target.title}", "", f"Source commit `{plan.commit}`.", ""]
    lines.extend(["", "## Changes", ""])
    if prepared:
        lines.append(prepared.changes[target.tag])
    else:
        lines.append(release_candidate.changes_for(target, plan.commit, plan.snapshot, history))
    lines.extend(["", "## Verify the artifacts", "",
                  "Download the ZIP, `manifest.json`, and `SHA256SUMS` into one directory. Run "
                  "`sha256sum --check SHA256SUMS` (Linux) or `shasum -a 256 -c SHA256SUMS` (macOS).",
                  f"From a checkout with the release commit, run `task package:verify -- --rev {plan.commit} --output DIR`.",
                  "Check GitHub provenance separately where available.", ""])
    return "\n".join(lines)


def prepare(plan: Plan, remote: GitHub, output: Path) -> None:
    history = released_history(remote)
    prepared = release_candidate.verify(plan, history, regenerate=True)
    check_plan(plan, history, lambda tag: remote.tag_commit(tag, annotated=True), require_tags=plan.publish)
    notes_history = release_candidate.frozen_history(prepared, history) if prepared else history
    if output.exists():
        raise SkillError("Choose a new output directory for the release bundle")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".release-") as temporary:
        stage = Path(temporary) / "bundle"
        for target in plan.targets:
            directory = stage / target.directory
            assets = directory / ASSETS
            batch = packaging.plan(plan.commit, "skills" if target.skill else "toolkit",
                                   [target.skill] if target.skill else [])
            packaging.build_batch(batch, assets)
            packaging.verify_batch(assets, plan.commit)
            notes = release_notes(plan, target, notes_history, assets / packaging.SUMS, prepared)
            (directory / NOTES).write_text(notes, encoding="utf-8")
        stage.rename(output)


def step_summary(lines: list[str]) -> None:
    if destination := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(destination).open("a", encoding="utf-8") as stream:
            stream.write("\n".join(lines) + "\n")


def bundle_summary(plan: Plan, directory: Path, status: str) -> None:
    mode = ("combined" if any(target.skill for target in plan.targets) else "toolkit"
            ) if any(target.skill is None for target in plan.targets) else "skills"
    lines = ["## Release bundle", "", f"Mode: **{mode}**. Source: `{plan.commit}`.", "", status, "",
             "| Release tag | Version | ZIP size (bytes) | SHA-256 |",
             "| --- | --- | --- | --- |"]
    for target in plan.targets:
        path = directory / target.directory / ASSETS / target.zip_name
        size, digest = file_digest(path)
        lines.append(f"| `{target.tag}` | {target.version} | {size} | `{digest}` |")
    lines.extend(["", "Each target includes release notes, a manifest, and SHA256SUMS."])
    step_summary(lines)


def bundle_files(plan: Plan, output: Path) -> dict[Target, dict[str, tuple[int, str]]]:
    result = {}
    if output.is_symlink() or not output.is_dir() or {entry.name for entry in output.iterdir()} != {
            target.directory for target in plan.targets}:
        raise SkillError("Release bundle does not match the selected targets")
    for target in plan.targets:
        directory = output / target.directory
        assets, notes = directory / ASSETS, directory / NOTES
        if (directory.is_symlink() or not directory.is_dir() or {item.name for item in directory.iterdir()}
                != {ASSETS, NOTES} or assets.is_symlink() or notes.is_symlink() or not notes.is_file()):
            raise SkillError(f"Unexpected bundle layout for {target.tag}")
        batch = packaging.verify_batch(assets, plan.commit)
        if (len(batch.artifacts) != 1 or batch.artifacts[0].skill_id != target.skill
                or batch.artifacts[0].filename != target.zip_name):
            raise SkillError(f"Batch does not match release {target.tag}")
        result[target] = {name: file_digest(assets / name) for name in sorted(target.filenames)}
        if marker(notes.read_text(encoding="utf-8"), target.tag) != (plan.commit, result[target][packaging.SUMS][1]):
            raise SkillError(f"Release notes do not match the verified bundle for {target.tag}")
    return result


def authorize(plan: Plan, env: dict[str, str], remote: GitHub) -> str:
    if (not plan.publish or env.get("RELEASE_PUBLICATION_ENABLED") != "true"
            or env.get("GITHUB_ACTIONS") != "true" or env.get("GITHUB_EVENT_NAME") != "workflow_dispatch"):
        raise SkillError("Publication requires an authorized manual run and the enabled repository gate")
    if not remote.has_release_reviewers():
        raise SkillError("Configure required reviewers on the release-publication environment")
    branch, tip, protected = remote.default_branch()
    workflow = env.get("GITHUB_SHA", "")
    if (branch != "main" or not protected or env.get("GITHUB_REF") != f"refs/heads/{branch}"
            or not SHA.fullmatch(workflow)):
        raise SkillError("Dispatch publication from the protected default branch")
    for commit in {plan.commit, workflow}:
        try:
            verify_main_revision(commit, tip)
        except SkillError as error:
            raise SkillError("The source and workflow must be reachable from the protected default branch tip") from error
    return branch


def verify_prepared_bundle(plan: Plan, history: History, output: Path) -> release_candidate.Candidate:
    prepared = release_candidate.verify(plan, history)
    if prepared:
        frozen = release_candidate.frozen_history(prepared, history)
        for target in plan.targets:
            directory = output / target.directory
            expected = release_notes(plan, target, frozen, directory / ASSETS / packaging.SUMS, prepared)
            if (directory / NOTES).read_text(encoding="utf-8") != expected:
                raise SkillError(f"Release notes for {target.tag} disagree with the prepared changelog")
    return prepared


def check_note_body(record: dict, notes: Path, tag: str) -> None:
    if record["body"].strip() != notes.read_text(encoding="utf-8").strip():
        raise SkillError(f"Release notes for {tag} differ from the prepared changelog. Existing release preserved.")


def inspect_release_metadata(record: dict, target: Target, commit: str,
                             expected: dict[str, tuple[int, str]]) -> None:
    if (type(record.get("id")) is not int or record["id"] <= 0
            or record.get("tag_name") != target.tag or type(record.get("draft")) is not bool
            or record.get("prerelease") is not False
            or marker(record.get("body"), target.tag) != (commit, expected[packaging.SUMS][1])):
        raise SkillError(f"Release {target.tag} does not match this verified bundle")


def inspect_release(record: dict, target: Target, commit: str, expected: dict[str, tuple[int, str]],
                    remote: GitHub) -> set[str]:
    inspect_release_metadata(record, target, commit, expected)
    files = asset_digests(remote.assets(record["id"]))
    if any(expected.get(name) != value for name, value in files.items()):
        raise SkillError(f"Conflicting release assets for {target.tag}. Existing assets are preserved.")
    missing = expected.keys() - files.keys()
    if missing and not record["draft"]:
        raise SkillError(f"Published release {target.tag} has missing assets")
    return missing


def create_draft(remote: GitHub, target: Target, commit: str, notes: Path) -> dict:
    try:
        record = remote.create_draft(target.tag, commit, target.title, notes)
    except GitHubError as error:
        if not error.transient and error.status != 422:
            raise
        # The server may have created the draft even when the response was lost.
        # Reconcile by reading only. Never replay a draft creation POST.
        for delay in (*RETRY_DELAYS, None):
            matches = [record for record in remote.releases() if record.get("tag_name") == target.tag]
            if len(matches) > 1:
                raise SkillError(f"Multiple releases match {target.tag}. Inspect them before retrying.") from error
            if matches:
                return matches[0]
            if delay is not None:
                time.sleep(delay)
        raise SkillError(f"Draft creation outcome is unknown for {target.tag}. "
                         "Inspect GitHub Releases and supply its release ID if present before retrying.") from error
    if (not isinstance(record, dict) or type(record.get("id")) is not int
            or record.get("tag_name") != target.tag or record.get("draft") is not True):
        raise SkillError(f"Unexpected draft creation response for {target.tag}. Inspect it before retrying.")
    print(f"Created draft {target.tag} (release ID {record['id']})", flush=True)
    return record


def wait_for_assets(remote: GitHub, target: Target, plan: Plan, expected: dict[str, tuple[int, str]],
                    release_id: int, required: set[str]) -> dict:
    for delay in (*RETRY_DELAYS, None):
        record = remote.release(release_id)
        if not (inspect_release(record, target, plan.commit, expected, remote) & required):
            return record
        if delay is not None:
            time.sleep(delay)
    raise SkillError(f"Release {target.tag} (ID {release_id}) is missing verified assets. Inspect it before retrying.")


def publish(plan: Plan, remote: GitHub, output: Path, env: dict[str, str]) -> None:
    branch = authorize(plan, env, remote)
    remote.require_source_ci(plan.commit)
    expected = bundle_files(plan, output)
    history = released_history(remote)
    prepared = verify_prepared_bundle(plan, history, output)
    check_plan(plan, history, lambda tag: remote.tag_commit(tag, annotated=True))
    for target in plan.targets:
        remote.ensure_annotated_tag(target.tag, plan.commit, f"{target.tag}\n")
    check_plan(plan, history, lambda tag: remote.tag_commit(tag, annotated=True), require_tags=True)

    # Inspect every existing release before creating or changing any draft.
    pending = {}
    recovery = recovery_ids(env, {target.tag for target in plan.targets})
    for target in plan.targets:
        record = history.releases.get(target.tag)
        if target.tag in recovery:
            release_id = recovery[target.tag]
            if record is not None and record["id"] != release_id:
                raise SkillError(f"Recovery ID conflicts with the listed release for {target.tag}")
            record = remote.release(release_id)
        if record is not None:
            inspect_release(record, target, plan.commit, expected[target], remote)
            if prepared:
                check_note_body(record, output / target.directory / NOTES, target.tag)
        if record is None or record["draft"]:
            pending[target] = record

    staged = {}
    for target, record in pending.items():
        directory = output / target.directory
        if remote.tag_commit(target.tag, annotated=True) != plan.commit:
            raise SkillError(f"Approved tag {target.tag} changed before draft preparation")
        if record is None:
            record = create_draft(remote, target, plan.commit, directory / NOTES)
            inspect_release_metadata(record, target, plan.commit, expected[target])
        record = remote.release(record["id"])
        missing = inspect_release(record, target, plan.commit, expected[target], remote)
        if prepared:
            check_note_body(record, directory / NOTES, target.tag)
        if not record["draft"]:
            continue
        release_id = record["id"]
        print(f"Staging {target.tag} (release ID {release_id}, {len(missing)} missing assets)", flush=True)
        for name in sorted(missing):
            try:
                remote.upload(release_id, directory / ASSETS / name)
            except GitHubError as error:
                if not error.transient and error.status != 422:
                    raise
                wait_for_assets(remote, target, plan, expected[target], release_id, {name})
        staged[target] = release_id

    # Verify every draft is complete before making any release public.
    for target, release_id in staged.items():
        wait_for_assets(remote, target, plan, expected[target], release_id, target.filenames)
    for target, release_id in staged.items():
        current = remote.release(release_id)
        if remote.tag_commit(target.tag, annotated=True) != plan.commit:
            raise SkillError(f"Approved tag {target.tag} changed before publication")
        if inspect_release(current, target, plan.commit, expected[target], remote):
            raise SkillError(f"Draft release {target.tag} changed before publication")
        if prepared:
            check_note_body(current, output / target.directory / NOTES, target.tag)
        if current["draft"]:
            print(f"Publishing {target.tag} (release ID {release_id})", flush=True)
            try:
                final = remote.publish(release_id, latest=target.skill is None, branch=branch)
            except GitHubError as error:
                if not error.transient:
                    raise
                final = remote.release(release_id)
            if final.get("draft") is not False or final.get("id") != release_id or final.get("tag_name") != target.tag:
                raise SkillError(f"Could not confirm publication of {target.tag} (ID {release_id}). Inspect it before retrying.")
            inspect_release(final, target, plan.commit, expected[target], remote)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("resolve", help="Resolve the selected commit and validate workflow inputs")
    for command in ("prepare", "verify", "publish"):
        subcommand = commands.add_parser(command)
        subcommand.add_argument("bundle", type=Path)
    args = parser.parse_args()
    try:
        env = dict(os.environ)
        plan = plan_from_env(env)
        if args.command == "resolve":
            if env.get("GITHUB_ACTIONS") == "true":
                remote = GitHub(env.get("GITHUB_REPOSITORY", ""), env.get("GH_TOKEN", ""))
                verify_release_source(plan, remote)
                remote.require_source_ci(plan.commit)
            print(plan.commit)
        elif args.command == "verify":
            bundle_files(plan, args.bundle)
            print(f"Verified {len(plan.targets)} release batches from {plan.commit}")
        else:
            remote = GitHub(env.get("GITHUB_REPOSITORY", ""), env.get("GH_TOKEN", ""))
            if args.command == "prepare":
                verify_release_source(plan, remote)
                directory = packaging.output_directory(args.bundle)
                prepare(plan, remote, directory)
                print(f"Prepared {', '.join(target.tag for target in plan.targets)} from {plan.commit}")
                bundle_summary(plan, directory, "Artifact and preparation verification passed. No releases changed.")
            else:
                publish(plan, remote, args.bundle, env)
                print(f"Publication complete for {', '.join(target.tag for target in plan.targets)}")
                bundle_summary(plan, args.bundle, "Publication complete. Existing matching releases were preserved.")
    except (SkillError, OSError, ValueError, RuntimeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        step_summary(["Release stopped. Check the job log, tags, and draft state before retrying."])
        return 2
    except (KeyError, TypeError, AttributeError):
        print("ERROR: Incomplete GitHub release or repository metadata", file=sys.stderr)
        step_summary(["Release stopped because GitHub metadata could not be verified. Inspect the run before retrying."])
        return 2
    return 0


def verify_release_source(plan: Plan, remote: GitHub) -> None:
    branch, tip, protected = remote.default_branch()
    if branch != "main" or not protected:
        raise SkillError("The release source must belong to the protected default branch main")
    verify_main_revision(plan.commit, tip)


if __name__ == "__main__":
    sys.exit(main())
