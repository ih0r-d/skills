"""Single-host Factory ledger. Only trusted controller code supplies SQL and paths."""

from contextlib import closing, contextmanager, ExitStack
import os
from pathlib import Path
import sqlite3
import stat


VERSION = 1
_TIMEOUT = 5
_DATABASE = "controller.sqlite3"

# STRICT ANY preserves input storage class so numeric text and floats cannot
# silently become integers. sqlite3 converts Python bool before SQLite sees it.
_SCHEMA = """
CREATE TABLE operations (
    operation_id TEXT PRIMARY KEY,
    scm_provider TEXT NOT NULL,
    repository_id TEXT NOT NULL,
    candidate_id TEXT NOT NULL,
    base_oid TEXT NOT NULL,
    head_oid TEXT NOT NULL,
    operation_kind TEXT NOT NULL CHECK(operation_kind IN ('dependency-update','lockfile-refresh')),
    project_id TEXT NOT NULL,
    factory_digest TEXT NOT NULL,
    assignment_digest TEXT NOT NULL,
    assignment_ref TEXT NOT NULL,
    max_attempts ANY NOT NULL CHECK(typeof(max_attempts)='integer' AND max_attempts>=0),
    max_tokens ANY NOT NULL CHECK(typeof(max_tokens)='integer' AND max_tokens>=0),
    phase TEXT NOT NULL CHECK(phase IN
        ('admitted','reserved','dispatching','awaiting_decision','blocked','uncertain','reviewed','stale')),
    trace_digest TEXT NOT NULL,
    trace_length ANY NOT NULL CHECK(typeof(trace_length)='integer' AND trace_length>0),
    implementation_oid TEXT,
    generation ANY NOT NULL DEFAULT 0 CHECK(typeof(generation)='integer' AND generation>=0),
    UNIQUE(scm_provider,repository_id,candidate_id,base_oid,head_oid,operation_kind)
) STRICT;
CREATE UNIQUE INDEX unresolved_candidate ON operations(scm_provider,repository_id,candidate_id)
    WHERE phase NOT IN ('reviewed','stale');

CREATE TABLE approvals (
    approval_id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL REFERENCES operations,
    purpose TEXT NOT NULL CHECK(purpose IN ('admission','delegation','transition','resolution')),
    issuer_id TEXT NOT NULL,
    scope_digest TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    valid_from ANY NOT NULL CHECK(typeof(valid_from)='integer' AND valid_from>=0),
    valid_until ANY NOT NULL CHECK(typeof(valid_until)='integer' AND valid_until>valid_from),
    revoked_at ANY CHECK(revoked_at IS NULL OR (typeof(revoked_at)='integer' AND revoked_at>=0)),
    evidence_ref TEXT NOT NULL,
    evidence_digest TEXT NOT NULL,
    UNIQUE(operation_id,approval_id,subject_id)
) STRICT;

CREATE TABLE attempts (
    attempt_id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL REFERENCES operations,
    approval_id TEXT NOT NULL UNIQUE,
    slice_id TEXT NOT NULL,
    teams_state TEXT NOT NULL CHECK(teams_state IN ('execute','verify')),
    ordinal ANY NOT NULL CHECK(typeof(ordinal)='integer' AND ordinal>0),
    prefix_digest TEXT NOT NULL,
    brief_digest TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('reserved','dispatching','settled','interrupted','uncertain')),
    reserved_tokens ANY NOT NULL CHECK(typeof(reserved_tokens)='integer' AND reserved_tokens>0),
    actual_tokens ANY CHECK(actual_tokens IS NULL OR (typeof(actual_tokens)='integer' AND actual_tokens>=0)),
    external_id TEXT,
    idempotency_key TEXT,
    outcome_digest TEXT,
    CHECK(status!='settled' OR (actual_tokens IS NOT NULL AND outcome_digest IS NOT NULL)),
    UNIQUE(operation_id,attempt_id),
    UNIQUE(operation_id,slice_id,teams_state,ordinal),
    FOREIGN KEY(operation_id,approval_id,attempt_id) REFERENCES approvals(operation_id,approval_id,subject_id)
) STRICT;
CREATE UNIQUE INDEX pending_attempt ON attempts(operation_id) WHERE status!='settled';

CREATE TABLE transitions (
    operation_id TEXT NOT NULL REFERENCES operations,
    sequence ANY NOT NULL CHECK(typeof(sequence)='integer' AND sequence>0),
    proposal_id TEXT NOT NULL UNIQUE,
    attempt_id TEXT UNIQUE,
    approval_id TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL CHECK(kind IN ('handoff','before_dispatch','interruption','resume')),
    prefix_digest TEXT NOT NULL,
    result_digest TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('intended','recorded')),
    evidence_ref TEXT NOT NULL,
    PRIMARY KEY(operation_id,sequence),
    CHECK((attempt_id IS NULL) = (kind IN ('before_dispatch','resume'))),
    FOREIGN KEY(operation_id,attempt_id) REFERENCES attempts(operation_id,attempt_id),
    FOREIGN KEY(operation_id,approval_id,proposal_id) REFERENCES approvals(operation_id,approval_id,subject_id)
) STRICT;

CREATE TABLE evidence (
    evidence_id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL REFERENCES operations,
    attempt_id TEXT,
    kind TEXT NOT NULL,
    object_ref TEXT NOT NULL,
    content_digest TEXT NOT NULL,
    manifest_ref TEXT NOT NULL,
    FOREIGN KEY(operation_id,attempt_id) REFERENCES attempts(operation_id,attempt_id)
) STRICT;

CREATE TABLE budget_accounts (
    account_id TEXT PRIMARY KEY,
    scope TEXT NOT NULL CHECK(scope IN ('factory','team','project')),
    scope_id TEXT NOT NULL,
    max_attempts ANY NOT NULL CHECK(typeof(max_attempts)='integer' AND max_attempts>=0),
    max_tokens ANY NOT NULL CHECK(typeof(max_tokens)='integer' AND max_tokens>=0)
) STRICT;

CREATE TABLE reservation_allocations (
    operation_id TEXT NOT NULL,
    attempt_id TEXT NOT NULL,
    account_id TEXT NOT NULL REFERENCES budget_accounts,
    PRIMARY KEY(attempt_id,account_id),
    FOREIGN KEY(operation_id,attempt_id) REFERENCES attempts(operation_id,attempt_id)
) STRICT;
"""


class StorageError(RuntimeError):
    """Storage cannot safely be used."""


class Busy(StorageError):
    """The ledger could not be locked within the configured timeout."""


@contextmanager
def _errors():
    try:
        yield
    except sqlite3.IntegrityError:
        raise
    except sqlite3.Error as exc:
        if getattr(exc, "sqlite_errorcode", 0) & 255 in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise Busy("controller database busy") from exc
        raise StorageError("controller database failure") from exc
    except OSError as exc:
        raise StorageError("unsafe or inaccessible storage") from exc


def _private(path, directory=False):
    info = path.lstat()
    mode = stat.S_IFDIR | 0o700 if directory else stat.S_IFREG | 0o600
    if info.st_uid != os.geteuid() or info.st_mode != mode or (not directory and info.st_nlink != 1):
        raise StorageError("unsafe storage owner, type, links or permissions")


def _reject_repository(path):
    if (os.path.lexists(path / ".git")
            or ((path / "HEAD").is_file() and (path / "objects").is_dir())):
        raise StorageError("repository cannot contain storage")


def _paths(root, workspaces):
    if os.name != "posix" or sqlite3.sqlite_version_info < (3, 37):
        raise StorageError("POSIX and SQLite 3.37+ required")
    if root.anchor != "/" or ".." in root.parts or root == Path("/"):
        raise StorageError("absolute local state directory required")
    if type(workspaces) is not tuple or root.name == ".git":
        raise StorageError("invalid storage boundary")
    for workspace in workspaces:
        workspace = workspace.resolve(strict=True)
        if (not workspace.is_dir() or root.is_relative_to(workspace) or workspace.is_relative_to(root)
                or any(workspace.samefile(parent) for parent in root.parents)
                or (os.path.lexists(root) and any(
                    root.samefile(path) for path in (workspace, *workspace.parents)))):
            raise StorageError("workspace overlaps storage")
    for parent in reversed(root.parents):
        info = parent.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid not in (0, os.geteuid())
                or (info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX)):
            raise StorageError("untrusted storage parent")
        _reject_repository(parent)


def _files(root):
    _private(root, True)
    _reject_repository(root)
    _private(root / "evidence", True)
    database = root / _DATABASE
    _private(database)
    for suffix in ("-wal", "-shm", "-journal"):
        path = root / (_DATABASE + suffix)
        if os.path.lexists(path):
            _private(path)
    return database


def _validate(db):
    if db.execute("PRAGMA user_version").fetchone() != (VERSION,):
        raise StorageError("unsupported storage schema")
    if db.execute("PRAGMA journal_mode").fetchone() != ("wal",):
        raise StorageError("WAL required")
    query = "SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name"
    with closing(sqlite3.connect(":memory:")) as reference:
        reference.executescript(_SCHEMA)
        if db.execute(query).fetchall() != reference.execute(query).fetchall():
            raise StorageError("unexpected storage schema")
    if (db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
            or db.execute("PRAGMA foreign_key_check").fetchone() is not None):
        raise StorageError("inconsistent storage")


@contextmanager
def _connection(database):
    # Authorization runs at prepare time. Never reuse an internal statement in Store.execute.
    with closing(sqlite3.connect(database.as_uri() + "?mode=rw", uri=True, timeout=_TIMEOUT,
                                 isolation_level=None, cached_statements=0)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        for setting, expected in (("trusted_schema", 0), ("foreign_keys", 1), ("synchronous", 2),
                                  ("busy_timeout", _TIMEOUT * 1000)):
            if db.execute("PRAGMA " + setting).fetchone() != (expected,):
                raise StorageError("unsupported connection configuration")
        yield db


def initialize(root: Path, *, workspaces: tuple[Path, ...]):
    """Create an entirely new state root. Never reuse a partial initialization."""
    with _errors():
        _paths(root, workspaces)
        root.mkdir(mode=0o700)
        _private(root, True)
        (root / "evidence").mkdir(mode=0o700)
        os.close(os.open(root / _DATABASE, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        with _connection(_files(root)) as db:
            if db.execute("PRAGMA journal_mode=WAL").fetchone() != ("wal",):
                raise StorageError("WAL unavailable")
            db.executescript(f"BEGIN IMMEDIATE;{_SCHEMA}PRAGMA user_version={VERSION};COMMIT;")
            _validate(db)
            _files(root)


_READ_PRAGMAS = frozenset({
    "busy_timeout", "defer_foreign_keys", "foreign_keys", "ignore_check_constraints",
    "journal_mode", "synchronous", "trusted_schema", "user_version",
})


def _authorize(action, name, argument, database, source):
    """Allow ledger DML and limited diagnostics during the caller's transaction body."""
    if action == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK
    # COUNT(*) can report a table read with no column or database name.
    if action == sqlite3.SQLITE_READ and argument == "" and database is None:
        return sqlite3.SQLITE_OK
    if action in (sqlite3.SQLITE_READ, sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE):
        if database == "main" and not name.startswith("sqlite_"):
            return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and argument in ("count", "sum", "min", "max", "coalesce", "typeof"):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_PRAGMA and argument is None and name.lower() in _READ_PRAGMAS:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


class Store:
    """Connection-scoped transaction boundary for trusted, internal SQL."""

    def __init__(self, db):
        self._db = db
        self._active = False

    def execute(self, sql, parameters=()):
        if not self._active or not self._db.in_transaction:
            raise StorageError("transaction required")
        if type(parameters) is not tuple:
            raise ValueError("positional parameters required")
        for value in parameters:
            if type(value) is int:
                if not 0 <= value <= 2**63 - 1:
                    raise ValueError("integer outside storage range")
            elif value is not None and type(value) is not str:
                raise ValueError("invalid storage parameter")
        with _errors():
            return self._db.execute(sql, parameters).fetchall()

    @contextmanager
    def transaction(self):
        if self._active or self._db.in_transaction:
            raise StorageError("nested transaction")
        with _errors():
            self._db.execute("BEGIN IMMEDIATE")
        try:
            self._db.set_authorizer(_authorize)
            self._active = True
            try:
                yield self
            finally:
                self._active = False
                self._db.set_authorizer(None)
            with _errors():
                self._db.execute("COMMIT")
        finally:
            if self._db.in_transaction:
                with _errors():
                    self._db.execute("ROLLBACK")


@contextmanager
def open_existing(root: Path, *, workspaces: tuple[Path, ...]):
    """Open only an established ledger. Never initialize on failure."""
    with ExitStack() as stack:
        with _errors():
            _paths(root, workspaces)
            db = stack.enter_context(_connection(_files(root)))
            _validate(db)
            _files(root)
        yield Store(db)
