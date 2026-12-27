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
from toolkit.teams.contracts import load_contract
from toolkit.validation import FrontmatterLoader, YAML_TAG, read_mapping, read_string
from .policy import Names, Policy, _require_tuple, _require_type, local_path, resolve
from .schema import VERSION, validate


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
    schema_version: int = field(default=VERSION, init=False)
    id: str
    repository: str
    scm: str
    ci: str
    dependency: str
    policy: Policy
    execution: str = "manual"
    checkout: str = ""
    checks: tuple[Names, ...] = ()
    accounting: str = "total"
    delivery: str = "inspect"

    def __post_init__(self):
        _require_type(str, self.id, self.repository, self.scm, self.ci, self.dependency, self.execution,
                      self.checkout)
        _require_tuple(tuple, self.checks)
        _require_tuple(str, *self.checks)
        _require_type(Policy, self.policy)


@dataclass(frozen=True, slots=True)
class Team:
    kind: str = field(default="Team", init=False)
    schema_version: int = field(default=VERSION, init=False)
    id: str
    roles: Names
    policy: Policy
    projects: tuple[Project, ...]
    client: str = ""
    verifier: str = ""
    model: str = ""
    reasoning_effort: str = ""

    def __post_init__(self):
        _require_type(str, self.id)
        _require_type(str, self.client, self.verifier, self.model, self.reasoning_effort)
        _require_tuple(str, self.roles)
        _require_type(Policy, self.policy)
        _require_tuple(Project, self.projects)


@dataclass(frozen=True, slots=True)
class Factory:
    id: str
    providers: Providers
    policy: Policy
    teams: tuple[Team, ...]
    isolation: str = "system"
    kind: str = field(default="Factory", init=False)
    schema_version: int = field(default=VERSION, init=False)

    def __post_init__(self):
        _require_type(str, self.id)
        _require_type(str, self.isolation)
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


class _Snapshot:
    def __init__(self, root: Path):
        if not isinstance(root, Path) or not root.is_absolute() or root.is_symlink() or not root.is_dir():
            raise ValueError("expected an absolute trusted configuration directory")
        self.root = root.resolve(strict=True)
        self.files = set()
        self.identities = set()
        self.repositories = set()
        self.checkouts = set()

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
            validate(data, model.__name__)
            identity = data["id"]
            if identity in self.identities:
                raise ValueError("duplicate identity")
            self.identities.add(identity)
        except yaml.YAMLError as error:
            issue = ("expected a single document" if isinstance(error, yaml.composer.ComposerError)
                     else "error while parsing YAML")
            raise ValueError(f"invalid configuration {path}: {issue}") from None
        except ValueError as error:
            issue = str(error)
            if issue.startswith("Duplicate key"):
                issue = "Duplicate key"
            raise ValueError(f"invalid configuration {path}: {issue}") from None
        return path.parent, data

    def project(self, directory, reference, parent, providers):
        _, data = self.read(directory, reference, Project)
        repository = data["repository"]
        for descriptor in fields(providers):
            field = descriptor.name
            trusted = getattr(providers, field)
            if data[field] not in trusted:
                raise ValueError(f"untrusted {field} provider")
        key = data["scm"], repository
        if key in self.repositories:
            raise ValueError("conflicting repository ownership")
        self.repositories.add(key)
        policy = resolve(data["policy"], parent)
        if not policy.ci_checks:
            raise ValueError("project requires CI checks")
        checkout = data.get("checkout", "")
        commands = data.get("checks", {})
        if checkout or commands:
            if (not checkout or set(commands) != set(policy.ci_checks)
                    or (data["scm"], data["ci"], data["dependency"]) != ("git", "local", "none")):
                raise ValueError("local projects require checkout, git/local/none and all configured checks")
            if (str(Path(checkout).resolve()) != checkout or checkout in self.checkouts
                    or self.root.is_relative_to(checkout) or Path(checkout).is_relative_to(self.root)):
                raise ValueError("expected unique canonical checkout outside configuration ancestry")
            self.checkouts.add(checkout)
            for argv in commands.values():
                if not Path(argv[0]).is_absolute() or any(chr(0) in arg for arg in argv):
                    raise ValueError("checks require absolute executable paths and literal arguments")
        return Project(data["id"], repository, data["scm"], data["ci"], data["dependency"], policy,
                       data.get("execution", "manual"), checkout,
                       tuple((key, *commands[key]) for key in sorted(commands)),
                       data.get("accounting", "total"), data.get("delivery", "inspect"))

    def team(self, directory, reference, parent, providers, known_roles):
        directory, data = self.read(directory, reference, Team)
        roles = tuple(sorted(data["roles"]))
        if set(roles) - known_roles:
            raise ValueError("missing or unknown Change Delivery roles")
        policy = resolve(data["policy"], parent)
        projects = [self.project(directory, ref, policy, providers)
                    for ref in sorted(data["projects"])]
        client, verifier = data.get("client", ""), data.get("verifier", "")
        if verifier and not client:
            raise ValueError("verifier requires client")
        required = {"lead", "implementer"}
        if verifier:
            required.add("verifier")
        if client and not required <= set(roles):
            raise ValueError("missing local execution roles")
        for project in projects:
            if not project.checkout:
                continue
            p = project.policy
            needed = {"fresh-session", "structured-response", "workspace-write"}
            if verifier:
                needed.add("read-only")
            if "codex" in (client, verifier):
                needed.update(("sandbox", "shell"))
            if "claude" in (client, verifier):
                needed.add("json-schema")
            needed.update(k for k in ("model", "reasoning_effort") if k in data)
            if missing := needed.difference(p.capabilities):
                raise ValueError(f"{project.id}: {client} {verifier} requires capabilities {sorted(missing)}")
            if (not client or "engineering" not in p.operations
                    or p.max_attempts < 1 + bool(verifier) or not p.max_tokens or not p.scope):
                raise ValueError("insufficient local execution permissions or budget")
            if p.verification != ("independent-verification",) or p.evidence != ("revision-report",):
                raise ValueError("unsupported local verification or evidence requirement")
        return Team(data["id"], roles, policy, tuple(sorted(projects, key=lambda item: item.id)),
                    client, verifier, data.get("model", ""), data.get("reasoning_effort", ""))

    def factory(self, reference):
        directory, data = self.read(self.root, reference, Factory)
        registry = data["providers"]
        providers = Providers(**{key: tuple(sorted(values)) for key, values in registry.items()})
        policy = resolve(data["policy"])
        roles = set(load_contract(CONTRACT)["roles"])
        teams = [self.team(directory, ref, policy, providers, roles)
                 for ref in sorted(data["teams"])]
        for team in teams:
            for project in team.projects:
                for _, executable, *_ in project.checks:
                    path = Path(executable).resolve()
                    if path.is_relative_to(self.root) or any(path.is_relative_to(p) for p in self.checkouts):
                        raise ValueError("check executable must be independent of projects and state")
        return Factory(data["id"], providers, policy, tuple(sorted(teams, key=lambda item: item.id)),
                       data.get("isolation", "system"))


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
