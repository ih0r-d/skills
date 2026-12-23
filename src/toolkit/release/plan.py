"""Plan release targets from a committed catalog."""

from __future__ import annotations

from dataclasses import dataclass
import json
import re

from toolkit import packaging
from toolkit import versioning
from toolkit.installer import PRODUCT_NAME, SkillError, valid_name, version_parts

PREPARATION_HEADER = "<!-- release-preparation-v1 "
PLUGIN_MANIFEST = ".codex-plugin/plugin.json"
PREPARATION_FILES = ("CHANGELOG.md", "README.md", "catalog.json", PLUGIN_MANIFEST)


@dataclass(frozen=True)
class Target:
    skill: str | None
    version: str

    @property
    def tag(self) -> str:
        return f"{self.skill}/v{self.version}" if self.skill else f"v{self.version}"

    @property
    def directory(self) -> str:
        return f"skill-{self.skill}" if self.skill else "toolkit"

    @property
    def title(self) -> str:
        return f"{self.skill or PRODUCT_NAME} {self.version}"

    @property
    def zip_name(self) -> str:
        return f"{self.skill or PRODUCT_NAME}-{self.version}.zip"

    @property
    def filenames(self) -> set[str]:
        return {self.zip_name, packaging.MANIFEST, packaging.SUMS}


@dataclass(frozen=True)
class Plan:
    commit: str
    snapshot: versioning.Snapshot
    targets: list[Target]
    publish: bool = False


def plan_for_revision(revision: str, mode: str, names: list[str], all_skills: bool, publish: bool = False) -> Plan:
    if all_skills and names:
        raise SkillError("Choose either selected skills or all skills")
    commit, snapshot = versioning.baseline_snapshot(revision)
    if snapshot.catalog["version"] is None:
        raise SkillError("The release source must have a versioned catalog")
    selected = packaging.select_skills(mode, names, all_skills, snapshot.packages)
    targets = [Target(name, snapshot.packages[name].version) for name in selected]
    if mode in {"toolkit", "combined"}:
        targets.append(Target(None, snapshot.catalog["version"]))
    return Plan(commit, snapshot, targets, publish)


def target_from_tag(tag: str) -> Target | None:
    prefix, separator, suffix = tag.partition("/")
    skill = prefix if separator else None
    version = suffix if separator else prefix
    if (skill is not None and not valid_name(skill)) or not re.match(r"^v[0-9]", version):
        return None
    version = version[1:]
    try:
        version_parts(version)
    except ValueError as error:
        raise SkillError(f"Managed release tag {tag!r} must use a stable catalog version") from error
    return Target(skill, version)


def preparation_metadata(text: str) -> dict | None:
    markers = [line for line in text.splitlines() if line.startswith(PREPARATION_HEADER)]
    if not markers:
        return None
    try:
        if len(markers) != 1 or not markers[0].endswith(" -->"):
            raise ValueError("ambiguous preparation marker")
        data = json.loads(markers[0][len(PREPARATION_HEADER):-4])
        if set(data) != {"source", "versions", "baselines"} or not re.fullmatch(r"[0-9a-f]{40}", data["source"]):
            raise ValueError("invalid preparation source")
        if not data["versions"]:
            raise ValueError("empty release selection")
        for name, version in data["versions"].items():
            if not valid_name(name):
                raise ValueError("invalid component ID")
            version_parts(version)
        for tag, commit in data["baselines"].items():
            if target_from_tag(tag) is None or not re.fullmatch(r"[0-9a-f]{40}", commit):
                raise ValueError("invalid published baseline")
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise SkillError("Invalid release preparation metadata") from error
    return data


def verify_preparation_source(source: str, commit: str) -> None:
    parents = versioning.git("rev-list", "--parents", "-1", commit).decode().split()
    if len(parents) < 2 or parents[1] != source:
        raise SkillError("The release revision must have the reviewed preparation source as its first parent")
    paths = versioning.git("diff", "--name-only", "--no-renames", "-z", source, commit)
    delta = set(paths.decode().strip("\0").split("\0"))
    if "CHANGELOG.md" not in delta or delta - set(PREPARATION_FILES):
        raise SkillError("The release revision must contain only the prepared release changes over its source")


def verify_main_revision(commit: str, main_tip: str) -> None:
    revisions = versioning.git("rev-list", "--first-parent", main_tip).decode().splitlines()
    if commit not in revisions:
        raise SkillError("The release source must be reachable on the default branch's first-parent history")
