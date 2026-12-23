"""Read-only maintenance ports. Adapters establish provenance outside these value types."""

from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from .configuration import Project
from .policy import _require_tuple, _require_type


class Failure(Enum):
    UNSUPPORTED = "unsupported"
    MISSING_CAPABILITY = "missing-capability"
    UNAVAILABLE = "unavailable"
    AUTHENTICATION = "authentication"
    FORBIDDEN = "forbidden"
    NOT_FOUND = "not-found"
    STALE = "stale"
    CONFLICT = "conflict"
    RATE_LIMITED = "rate-limited"
    TRANSIENT = "transient"
    PERMANENT = "permanent"
    AMBIGUOUS = "ambiguous"
    UNKNOWN = "unknown"


class ProviderError(Exception):
    """Adapters translate failures to fixed codes and suppress raw exception chains."""

    def __init__(self, reason: Failure):
        _require_type(Failure, reason)
        self.reason = reason
        super().__init__(reason.value)


class Category(Enum):
    SCM = "scm"
    CI = "ci"
    DEPENDENCY = "dependency"


class Capability(Enum):
    CANDIDATES = "candidates"
    CHANGED_FILES = "changed-files"
    CHECKS = "checks"


class Operation(Enum):
    DEPENDENCY_UPDATE = "dependency-update"
    LOCKFILE_REFRESH = "lockfile-refresh"


def _text(*values):
    _require_type(str, *values)
    if any(not value.strip() for value in values):
        raise ValueError("expected nonempty provider field")


@dataclass(frozen=True, slots=True)
class ProviderId:
    category: Category
    name: str

    def __post_init__(self):
        _require_type(Category, self.category)
        _text(self.name)

    def require(self, category: Category):
        if self.category is not category:
            raise ValueError("wrong provider category")


@dataclass(frozen=True, slots=True)
class RepositoryId:
    scm: ProviderId
    uid: str

    def __post_init__(self):
        _require_type(ProviderId, self.scm)
        self.scm.require(Category.SCM)
        _text(self.uid)


@dataclass(frozen=True, slots=True)
class CandidateId:
    repository: RepositoryId
    uid: str

    def __post_init__(self):
        _require_type(RepositoryId, self.repository)
        _text(self.uid)


@dataclass(frozen=True, slots=True)
class Revision:
    """Opaque immutable object ID within the candidate's repository."""

    uid: str

    def __post_init__(self):
        _text(self.uid)


@dataclass(frozen=True, slots=True)
class Snapshot:
    candidate: CandidateId
    base: Revision
    head: Revision

    def __post_init__(self):
        _require_type(CandidateId, self.candidate)
        _require_type(Revision, self.base, self.head)


class Lifecycle(Enum):
    OPEN = "open"
    CLOSED = "closed"
    MERGED = "merged"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Candidate:
    snapshot: Snapshot
    state: Lifecycle

    def __post_init__(self):
        _require_type(Snapshot, self.snapshot)
        _require_type(Lifecycle, self.state)


class Status(Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    UNKNOWN = "unknown"


class Conclusion(Enum):
    SUCCESS = "success"
    FAILURE = "failure"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class CheckId:
    ci: ProviderId
    workflow: str
    uid: str

    def __post_init__(self):
        _require_type(ProviderId, self.ci)
        self.ci.require(Category.CI)
        _text(self.workflow, self.uid)


@dataclass(frozen=True, slots=True)
class Observation:
    snapshot: Snapshot
    check: CheckId
    execution: str
    tested: Revision
    status: Status
    conclusion: Conclusion | None
    evidence: tuple[str, ...] = ()

    def __post_init__(self):
        _require_type(Snapshot, self.snapshot)
        _require_type(CheckId, self.check)
        _require_type(Revision, self.tested)
        _require_type(Status, self.status)
        if self.conclusion is not None:
            _require_type(Conclusion, self.conclusion)
        _require_tuple(str, self.evidence)
        _text(self.execution, *self.evidence)


def checks_pass(snapshot: Snapshot, required: tuple[CheckId, ...],
                observations: tuple[Observation, ...]) -> bool:
    """Evaluate a complete response for exactly the requested checks, without choosing a rerun."""
    _require_type(Snapshot, snapshot)
    _require_tuple(CheckId, required)
    _require_tuple(Observation, observations)
    remaining = set(required)
    if not remaining or len(remaining) != len(required):
        return False
    for item in observations:
        if (item.snapshot != snapshot or item.tested != snapshot.head or item.check not in remaining
                or item.status is not Status.COMPLETED or item.conclusion is not Conclusion.SUCCESS):
            return False
        remaining.remove(item.check)
    return not remaining


class Provenance(Enum):
    VERIFIED_PROVIDER = "verified-provider"
    UNTRUSTED = "untrusted"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Maintenance:
    provider: ProviderId
    snapshot: Snapshot
    operation: Operation
    provenance: Provenance
    dependency_or_group: str | None = None
    current: str | None = None
    proposed: str | None = None

    def __post_init__(self):
        _require_type(ProviderId, self.provider)
        self.provider.require(Category.DEPENDENCY)
        _require_type(Snapshot, self.snapshot)
        _require_type(Provenance, self.provenance)
        if type(self.operation) is not Operation:
            raise ProviderError(Failure.UNSUPPORTED)
        _text(*(v for v in (self.dependency_or_group, self.current, self.proposed) if v is not None))


class _Provider(Protocol):
    @property
    def identity(self) -> ProviderId: ...


class SCM(_Provider, Protocol):
    @property
    def capabilities(self) -> frozenset[Capability]: ...

    def resolve(self, locator: str) -> RepositoryId: ...

    def candidates(self, repository: RepositoryId) -> tuple[CandidateId, ...]: ...

    def current(self, candidate: CandidateId) -> Candidate: ...

    def changed_paths(self, snapshot: Snapshot) -> tuple[str, ...]:
        """Return every affected path including deleted paths and both sides of renames."""
        ...


class CI(_Provider, Protocol):
    @property
    def capabilities(self) -> frozenset[Capability]: ...

    def observe(self, snapshot: Snapshot, required: tuple[CheckId, ...]) -> tuple[Observation, ...]:
        """Return all requested observations with actual tested revisions or fail on partial retrieval."""
        ...


class Dependency(_Provider, Protocol):
    @property
    def capabilities(self) -> frozenset[Operation]: ...

    def describe(self, snapshot: Snapshot) -> Maintenance: ...


@dataclass(frozen=True, slots=True)
class Ports:
    """Explicit dependencies for one project. Validate declarations before using a port."""

    scm: SCM
    ci: CI
    dependency: Dependency

    def require(self, project: Project, operation: Operation) -> None:
        if type(operation) is not Operation:
            raise ProviderError(Failure.UNSUPPORTED)
        for port, category, name, needed in (
            (self.scm, Category.SCM, project.scm, {Capability.CANDIDATES, Capability.CHANGED_FILES}),
            (self.ci, Category.CI, project.ci, {Capability.CHECKS}),
            (self.dependency, Category.DEPENDENCY, project.dependency, {operation}),
        ):
            if port.identity != ProviderId(category, name):
                raise ValueError("configured provider mismatch")
            if not needed.issubset(port.capabilities):
                raise ProviderError(Failure.MISSING_CAPABILITY)
