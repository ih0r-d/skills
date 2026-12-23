"""Load a complete Factory from a caller-selected, protected local snapshot.

Use load_factory for validated configuration. Direct construction and dataclasses.replace
require exact field types, including tuples of immutable elements. They check representation
only and do not validate policy, normalize values or establish trust.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
import hashlib
import json
from pathlib import Path
import re

import yaml

from toolkit.teams.brief import CONTRACT
from toolkit.teams.contracts import load_contract, record
from toolkit.validation import FrontmatterLoader, YAML_TAG, read_mapping, read_string
from .policy import Names, Policy, _require_tuple, _require_type, local_path, names, resolve


_VERSION = 1


@dataclass(frozen=True, slots=True)
class Providers:
    scm: Names
    ci: Names
    dependency: Names

    def __post_init__(self):
        _require_tuple(str, self.scm, self.ci, self.dependency)


@dataclass(frozen=True, slots=True)
class Project:
    kind: str = field(default="Project", init=False)
    schema_version: int = field(default=_VERSION, init=False)
    id: str
    repository: str
    scm: str
    ci: str
    dependency: str
    policy: Policy

    def __post_init__(self):
        _require_type(str, self.id, self.repository, self.scm, self.ci, self.dependency)
        _require_type(Policy, self.policy)


@dataclass(frozen=True, slots=True)
class Team:
    kind: str = field(default="Team", init=False)
    schema_version: int = field(default=_VERSION, init=False)
    id: str
    roles: Names
    policy: Policy
    projects: tuple[Project, ...]

    def __post_init__(self):
        _require_type(str, self.id)
        _require_tuple(str, self.roles)
        _require_type(Policy, self.policy)
        _require_tuple(Project, self.projects)


@dataclass(frozen=True, slots=True)
class Factory:
    id: str
    providers: Providers
    policy: Policy
    teams: tuple[Team, ...]
    kind: str = field(default="Factory", init=False)
    schema_version: int = field(default=_VERSION, init=False)

    def __post_init__(self):
        _require_type(str, self.id)
        _require_type(Providers, self.providers)
        _require_type(Policy, self.policy)
        _require_tuple(Team, self.teams)

    @property
    def digest(self) -> str:
        payload = json.dumps(asdict(self), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class _Loader(FrontmatterLoader):
    depth = 0
    count = 0

    def compose_node(self, parent, index):
        self.count += 1
        self.depth += 1
        if self.depth > 16 or self.count > 2048:
            raise ValueError("YAML complexity limit exceeded")
        event = self.peek_event()
        if event.anchor is not None or event.tag is not None:
            raise ValueError("anchors, aliases and explicit tags forbidden")
        node = super().compose_node(parent, index)
        self.depth -= 1
        return node


def _decode(node):
    if isinstance(node, yaml.MappingNode):
        mapping = read_mapping(node, "configuration")
        if "<<" in mapping:
            raise ValueError("merge keys forbidden")
        return {key: _decode(value) for key, value in mapping.items()}
    if isinstance(node, yaml.SequenceNode):
        return [_decode(item) for item in node.value]
    if isinstance(node, yaml.ScalarNode) and node.tag == YAML_TAG + "int":
        if re.fullmatch(r"0|[1-9][0-9]{0,18}", node.value):
            return int(node.value)
        raise ValueError("expected unsigned decimal integer")
    return read_string(node, "configuration")


def _identifier(value, field):
    return names([value], field)[0]


_FIELDS = {
    Factory: {"providers", "teams"},
    Team: {"roles", "projects"},
    Project: {"repository", "scm", "ci", "dependency"},
}


class _Snapshot:
    def __init__(self, root: Path):
        if not isinstance(root, Path) or not root.is_absolute() or root.is_symlink() or not root.is_dir():
            raise ValueError("expected an absolute trusted configuration directory")
        self.root = root.resolve(strict=True)
        self.files = set()
        self.identities = set()
        self.repositories = set()

    def read(self, directory, reference, model):
        path = directory
        for part in local_path(reference).split("/"):
            path = path / part
            if path.is_symlink():
                raise ValueError(f"symlink forbidden: {path}")
        if not path.is_file() or not path.resolve(strict=True).is_relative_to(self.root):
            raise ValueError(f"missing or untrusted file: {path}")
        info = path.stat()
        key = (info.st_dev, info.st_ino)
        if key in self.files or info.st_nlink != 1:
            raise ValueError(f"cycle or ambiguous file ownership: {path}")
        if len(self.files) >= 128:
            raise ValueError("too many configuration files")
        self.files.add(key)
        with path.open("rb") as source:
            raw = source.read(65537)
        if len(raw) > 65536:
            raise ValueError(f"configuration too large: {path}")
        try:
            data = _decode(yaml.compose(raw.decode("utf-8"), Loader=_Loader))
            record(data, model.__name__, {"kind", "schema_version", "id", "policy"} | _FIELDS[model])
            if data["kind"] != model.__name__ or data["schema_version"] != _VERSION:
                raise ValueError("unsupported kind or version")
            identity = _identifier(data["id"], "id")
            if identity in self.identities:
                raise ValueError(f"duplicate identity {identity}")
            self.identities.add(identity)
        except (ValueError, yaml.YAMLError) as error:
            raise ValueError(f"invalid configuration {path}: {error}") from error
        return path.parent, data

    def project(self, directory, reference, parent, providers):
        _, data = self.read(directory, reference, Project)
        repository = _identifier(data["repository"], "repository")
        for descriptor in fields(providers):
            field = descriptor.name
            trusted = getattr(providers, field)
            if _identifier(data[field], field) not in trusted:
                raise ValueError(f"untrusted {field} provider")
        key = data["scm"], repository
        if key in self.repositories:
            raise ValueError("conflicting repository ownership")
        self.repositories.add(key)
        policy = resolve(data["policy"], parent)
        if not policy.ci_checks:
            raise ValueError("project requires CI checks")
        return Project(data["id"], repository, data["scm"], data["ci"], data["dependency"], policy)

    def team(self, directory, reference, parent, providers, known_roles):
        directory, data = self.read(directory, reference, Team)
        roles = names(data["roles"], "roles")
        if not roles or set(roles) - known_roles:
            raise ValueError("missing or unknown Change Delivery roles")
        policy = resolve(data["policy"], parent)
        projects = [self.project(directory, ref, policy, providers)
                    for ref in names(data["projects"], "projects", paths=True)]
        return Team(data["id"], roles, policy, tuple(sorted(projects, key=lambda item: item.id)))

    def factory(self, reference):
        directory, data = self.read(self.root, reference, Factory)
        registry = record(data["providers"], "providers", {"scm", "ci", "dependency"})
        providers = Providers(**{key: names(values, key) for key, values in registry.items()})
        policy = resolve(data["policy"])
        roles = set(load_contract(CONTRACT)["roles"])
        teams = [self.team(directory, ref, policy, providers, roles)
                 for ref in names(data["teams"], "teams", paths=True)]
        return Factory(data["id"], providers, policy, tuple(sorted(teams, key=lambda item: item.id)))


def load_factory(reference: str, *, trusted_root: Path) -> Factory:
    """Validate a Factory or raise ValueError.

    The caller must establish provenance and protect the snapshot and its ancestors
    against concurrent modification. Local checks cannot prove provenance, snapshot
    immutability or race-free filesystem containment.
    """
    try:
        return _Snapshot(trusted_root).factory(reference)
    except OSError as error:
        raise ValueError(f"cannot read configuration: {error}") from error
