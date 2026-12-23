"""Render and validate the release candidate recorded in CHANGELOG.md."""

from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib
import json
import re

from . import changelog
from toolkit import documentation as generate_readme
from toolkit import versioning
from .plan import (
    PLUGIN_MANIFEST, Plan, PREPARATION_HEADER, Target, preparation_metadata, target_from_tag, verify_preparation_source,
)
from toolkit.installer import SkillError, unique_catalog_keys, version_parts

EMPTY = "No user-facing changes in this release."
HEADING = re.compile(r"^## (\S+)$", re.MULTILINE)


@dataclass(frozen=True)
class Candidate:
    source: str
    versions: dict[str, str]  # toolkit or skill ID -> target version
    baselines: dict[str, str]  # published tag -> verified source
    changes: dict[str, str]   # prepared tag -> release-note changes

    @property
    def targets(self) -> list[Target]:
        return [Target(None if name == "toolkit" else name, version)
                for name, version in sorted(self.versions.items(), key=lambda item: (item[0] == "toolkit", item[0]))]

    @property
    def commit_message(self) -> str:
        tags = [target.tag for target in self.targets]
        toolkit = next((target.tag for target in self.targets if target.skill is None), None)
        identity = toolkit or (tags[0] if len(tags) == 1 else "skills " + ", ".join(tags))
        title = f"chore(release): prepare {identity}"
        if len(title) > 256:
            digest = hashlib.sha256("\n".join(tags).encode()).hexdigest()[:16]
            return f"chore(release): prepare {len(tags)} skills ({digest})"
        return title


def source_file(commit: str, name: str) -> str:
    return versioning.git("show", f"{commit}:{name}").decode("utf-8")


def sections(text: str) -> dict[str, str]:
    headings = list(HEADING.finditer(text))
    result = {}
    for index, heading in enumerate(headings):
        tag = heading[1]
        if (tag != "Unreleased" and target_from_tag(tag) is None) or tag in result:
            raise SkillError("Invalid or duplicated release changelog heading")
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        result[tag] = text[heading.end():end].strip()
    return result


def unreleased_notes(text: str) -> str | None:
    if not re.search(r"^## Unreleased$", text, re.MULTILINE):
        return None
    notes = sections(text)["Unreleased"]
    entries = []
    for line in notes.splitlines():
        if line.startswith("- ") and line[2:].strip():
            entries.append(line[2:].strip())
        elif line.startswith("  ") and entries and line.strip():
            entries[-1] += " " + line.strip()
        else:
            raise SkillError("Use a flat list of user-facing bullets in the Unreleased changelog section")
    normalized = {" ".join(entry.split()).casefold() for entry in entries}
    if not normalized or len(normalized) != len(entries):
        raise SkillError("Unreleased changelog entries must be nonempty and unique")
    return notes


def read_candidate(text: str, *, allow_unreleased: bool = False) -> Candidate | None:
    data = preparation_metadata(text)
    if data is None:
        return None
    try:
        candidate = Candidate(**data, changes={})
        blocks = sections(text)
        expected = {target.tag for target in candidate.targets}
        allowed = expected | candidate.baselines.keys()
        if allow_unreleased:
            allowed.add("Unreleased")
        required = expected | {tag for tag in candidate.baselines if target_from_tag(tag).skill is None}
        if not required <= blocks.keys() or not blocks.keys() <= allowed or expected & candidate.baselines.keys():
            raise ValueError("changelog entries do not match preparation metadata")
        for target in candidate.targets:
            changes = blocks[target.tag]
            if not changes:
                raise ValueError(f"missing prepared entry for {target.tag}")
            candidate.changes[target.tag] = changes
        return candidate
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise SkillError("Invalid release preparation metadata or changelog entries") from error


def require_published_preparation(candidate: Candidate, history) -> None:
    if any(target.tag not in history.published for target in candidate.targets):
        raise SkillError("Main already contains an unfinished release preparation. "
                         "Resume that release or revert its preparation through a pull request.")


def proposed_snapshot(snapshot: versioning.Snapshot, versions: dict[str, str]) -> versioning.Snapshot:
    catalog = json.loads(json.dumps(snapshot.catalog))
    packages = dict(snapshot.packages)
    for name, version in versions.items():
        if name != "toolkit":
            raise SkillError("Unified releases can only change the toolkit version")
        entry = catalog
        if version_parts(version) < version_parts(entry["version"]):
            raise SkillError(f"{name}: target {version} downgrades {entry['version']}")
        entry["version"] = version
        packages = {key: replace(package, version=version) for key, package in packages.items()}
    return replace(snapshot, catalog=catalog, packages=packages, catalog_file=None)


def release_metadata_files(candidate: Candidate, snapshot: versioning.Snapshot) -> dict[str, str]:
    if "LICENSE" not in snapshot.distribution_files:
        raise SkillError("Release preparation requires a committed LICENSE")
    if not versioning.git("ls-tree", candidate.source, "--", PLUGIN_MANIFEST).startswith(b"100644 blob "):
        raise SkillError(f"Expected a regular {PLUGIN_MANIFEST} in the release source")
    plugin = json.loads(source_file(candidate.source, PLUGIN_MANIFEST), object_pairs_hook=unique_catalog_keys)
    if not isinstance(plugin, dict) or not isinstance(plugin.get("version"), str):
        raise SkillError(f"Missing or invalid version in {PLUGIN_MANIFEST}")
    plugin["version"] = snapshot.catalog["version"]
    readme = source_file(candidate.source, "README.md")
    start = readme.index(generate_readme.BEGIN) + len(generate_readme.BEGIN)
    end = readme.index(generate_readme.END)
    block = readme[start:end]
    original = versioning.baseline_snapshot(candidate.source)[1]
    old_version = generate_readme.development_version(original.catalog)
    if block.count(old_version) != 1:
        raise SkillError("Regenerate the README catalog on main before preparing the release")
    catalog = (original.catalog_file[1].decode("utf-8") if original.catalog == snapshot.catalog else
               json.dumps(snapshot.catalog, ensure_ascii=False, indent=2) + "\n")
    return {"catalog.json": catalog,
            PLUGIN_MANIFEST: json.dumps(plugin, ensure_ascii=False, indent=2) + "\n",
            "README.md": readme[:start] + block.replace(old_version, generate_readme.development_version(
                snapshot.catalog)) + readme[end:]}


def frozen_history(candidate: Candidate, history):
    from .publish import History

    ancestors = set(versioning.git("rev-list", candidate.source).decode().splitlines())
    expected = {tag for tag, record in history.published.items() if record.commit in ancestors}
    if expected != candidate.baselines.keys():
        raise SkillError("Prepared changelog does not cover the verified published baselines at its source")
    published = {}
    for tag, commit in candidate.baselines.items():
        record = history.published.get(tag)
        if record is None or record.commit != commit or commit not in ancestors:
            raise SkillError(f"Could not verify prepared published baseline {tag} at {commit}")
        published[tag] = record
    return History({}, None, {}, published)


def changes_for(target: Target, source: str, snapshot: versioning.Snapshot, history, *,
                notes: str | None = None) -> str:
    from .publish import published_before

    baseline = published_before(target, source, history)
    changes = notes or changelog.render_changes(
        source, baseline.commit if baseline else None, skill=target.skill,
        path=snapshot.packages[target.skill].path if target.skill else "")
    sections = [changes] if changes else []
    if baseline and target.skill is None:
        before, after = baseline.snapshot.packages.keys(), snapshot.packages.keys()
        for title, names in (("Added skills", after - before), ("Removed skills", before - after)):
            if names:
                sections.append(f"### {title}\n\n" + "\n".join(f"- `{name}`" for name in sorted(names)))
    return "\n\n".join(sections) or EMPTY


def render(candidate: Candidate, snapshot: versioning.Snapshot, history) -> str:
    history = frozen_history(candidate, history)
    source = source_file(candidate.source, "CHANGELOG.md")
    notes = unreleased_notes(source)
    historical = {tag: changes for tag, changes in sections(source).items()
                  if tag != "Unreleased" and target_from_tag(tag).skill is None}
    published = {tag for tag in history.published if target_from_tag(tag).skill is None}
    if historical.keys() != published:
        raise SkillError("Toolkit changelog sections at the preparation source must match verified published releases")
    metadata = json.dumps({"source": candidate.source, "versions": candidate.versions,
                           "baselines": candidate.baselines}, sort_keys=True, separators=(",", ":"))
    lines = ["# Changelog", "", f"{PREPARATION_HEADER}{metadata} -->", "",
             "This file records concise, user-facing toolkit changes by release.", ""]
    for target in candidate.targets:
        changes = changes_for(target, candidate.source, snapshot, history,
                              notes=notes if target.skill is None else None)
        lines.extend([f"## {target.tag}", "", changes, ""])
    for tag, changes in historical.items():
        lines.extend([f"## {tag}", "", changes, ""])
    return "\n".join(lines)


def verify(plan: Plan, history, *, regenerate: bool = False) -> Candidate:
    text = source_file(plan.commit, "CHANGELOG.md")
    candidate = read_candidate(text)
    if candidate is None:
        raise SkillError("The selected revision has no merged release preparation metadata")
    if set(plan.targets) != set(candidate.targets):
        raise SkillError("The publication scope and catalog versions must match the prepared release exactly")
    verify_preparation_source(candidate.source, plan.commit)
    _, base = versioning.baseline_snapshot(candidate.source)
    expected = proposed_snapshot(base, candidate.versions)
    if plan.snapshot.catalog != expected.catalog:
        raise SkillError("Catalog changes disagree with the prepared version selection")
    for name, content in (release_metadata_files(candidate, expected) | {"CHANGELOG.md": text}).items():
        if not versioning.git("ls-tree", plan.commit, "--", name).startswith(b"100644 blob ") or (
                source_file(plan.commit, name) != content):
            raise SkillError(f"{name} does not match the prepared release")
    frozen_history(candidate, history)
    if regenerate and text != render(candidate, expected, history):
        raise SkillError("Prepared changelog does not match its verified history")
    return candidate
