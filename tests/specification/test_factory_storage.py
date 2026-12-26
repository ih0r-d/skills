"""Exercise the offline controller ledger in disposable private directories."""

from contextlib import closing
import os
from pathlib import Path
import sqlite3
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from toolkit.factory import storage


OPERATION = """INSERT INTO operations
    (operation_id,scm_provider,repository_id,candidate_id,base_oid,head_oid,operation_kind,
     project_id,factory_digest,assignment_digest,assignment_ref,max_attempts,max_tokens,
     phase,trace_digest,trace_length)
    VALUES (?,'scm','repo',?,'base',?,'dependency-update','project','config','digest',
            'ref',2,100,'admitted','trace',1)"""
ACCOUNT = "INSERT INTO budget_accounts VALUES (?,'team','team-a',?,?)"
APPROVAL = "INSERT INTO approvals VALUES (?,?,?,'issuer','scope',?,1,2,NULL,'ref','digest')"
ATTEMPT = """INSERT INTO attempts
    (attempt_id,operation_id,approval_id,slice_id,teams_state,ordinal,prefix_digest,
     brief_digest,status,reserved_tokens) VALUES (?,?,?,'slice','execute',?,'prefix','brief',?,10)"""
TRANSITION = """INSERT INTO transitions VALUES (?,?,?,?,?,?,'prefix','result','intended','ref')"""
ALLOCATION = "INSERT INTO reservation_allocations VALUES (?,?,?)"
EVIDENCE = "INSERT INTO evidence VALUES ('e',?,?,'brief','ref','digest','manifest')"


@unittest.skipUnless(os.name == "posix", "local POSIX storage")
class StorageTests(unittest.TestCase):
    def setUp(self):
        self.parent = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.parent / "state ?#"
        self.database = self.root / "controller.sqlite3"
        self.workspace = self.parent / "workspace"
        self.workspace.mkdir()
        self.options = dict(workspaces=(self.workspace,))

    def initialize(self):
        storage.initialize(self.root, **self.options)

    def connect(self):
        return storage.open_existing(self.root, **self.options)

    def reject(self):
        with self.assertRaises(storage.StorageError), self.connect():
            self.fail("unsafe database opened")

    def test_initialize_reopen_and_duplicate(self):
        self.reject()
        self.assertFalse(self.root.exists())
        self.initialize()
        for count in (0, 1):
            with self.connect() as store, store.transaction():
                for name, expected in (("journal_mode", "wal"), ("synchronous", 2),
                                       ("busy_timeout", 5000), ("foreign_keys", 1), ("user_version", 1)):
                    self.assertEqual(store.execute("PRAGMA " + name), [(expected,)])
                self.assertEqual(store.execute("SELECT count(*) FROM budget_accounts"), [(count,)])
                if not count:
                    store.execute(ACCOUNT, ("a", 0, 2**63 - 1))
                for path in (self.root, *self.root.iterdir()):
                    self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o700 if path.is_dir() else 0o600)
            with self.assertRaises(storage.StorageError):
                self.initialize()

    def test_failure_after_schema_commit(self):
        with patch.object(storage, "_validate", side_effect=storage.StorageError("injected")):
            with self.assertRaisesRegex(storage.StorageError, "injected"):
                self.initialize()
        with self.connect() as store, store.transaction():
            self.assertEqual(store.execute("PRAGMA user_version"), [(1,)])

    def test_missing_empty_corrupt(self):
        self.initialize()
        self.database.unlink()
        self.reject()
        self.assertFalse(self.database.exists())
        for data in (b"", b"not a database", b"SQLite format 3\x00" + bytes(500)):
            self.database.write_bytes(data)
            self.database.chmod(0o600)
            self.reject()
            self.assertEqual(self.database.read_bytes(), data)

    def test_unsupported_and_inconsistent(self):
        self.initialize()
        for sql in ("PRAGMA user_version=2", "PRAGMA user_version=0",
                    "PRAGMA user_version=1; PRAGMA journal_mode=DELETE",
                    "PRAGMA journal_mode=WAL; INSERT INTO reservation_allocations VALUES ('x','y','z')",
                    "DELETE FROM reservation_allocations; DROP INDEX pending_attempt"):
            with closing(sqlite3.connect(self.database)) as db:
                db.executescript(sql)
            self.reject()

    def test_transaction_boundaries(self):
        self.initialize()
        with self.connect() as store:
            with self.assertRaises(storage.StorageError):
                store.execute(ACCOUNT, ("a", 1, 1))
            with self.assertRaisesRegex(RuntimeError, "injected"), store.transaction():
                store.execute(ACCOUNT, ("a", 1, 1))
                raise RuntimeError("injected")
            with self.assertRaises(sqlite3.IntegrityError), store.transaction():
                store.execute(ACCOUNT, ("a", 1, 1))
                store.execute(ACCOUNT, ("a", 1, 1))
            with store.transaction():
                self.assertEqual(store.execute("SELECT * FROM budget_accounts"), [])
                with self.assertRaises(storage.StorageError), store.transaction():
                    self.fail("nested transaction")

    def test_transaction_control_denied(self):
        self.initialize()
        with self.connect() as store:
            # Prepare internal COMMIT and ROLLBACK on this same connection first.
            with store.transaction():
                pass
            with self.assertRaisesRegex(RuntimeError, "injected"), store.transaction():
                raise RuntimeError("injected")
            for sql in ("BEGIN IMMEDIATE", "END", "COMMIT", "ROLLBACK", "SAVEPOINT mark",
                        "RELEASE SAVEPOINT mark", "ROLLBACK TO mark", "/* test */ eNd TRANSACTION",
                        "-- comment\nCoMmIt TRANSACTION", "RoLlBaCk /* test */ TRANSACTION"):
                with self.subTest(sql=sql), self.assertRaises(storage.StorageError) as error:
                    with store.transaction():
                        store.execute(ACCOUNT, ("a", 1, 1))
                        store.execute(sql)
                self.assertEqual(error.exception.__cause__.sqlite_errorcode, sqlite3.SQLITE_AUTH)
                with store.transaction():
                    self.assertEqual(store.execute("SELECT * FROM budget_accounts"), [])
            with self.assertRaisesRegex(RuntimeError, "injected"), store.transaction():
                store.execute(ACCOUNT, ("b", 1, 1))
                with self.assertRaises(storage.StorageError):
                    store.execute("END")
                raise RuntimeError("injected")
        with self.connect() as store, store.transaction():
            self.assertEqual(store.execute("SELECT * FROM budget_accounts"), [])

    def test_implicit_rollback_does_not_allow_nested_commit(self):
        self.initialize()
        with self.connect() as store:
            with self.assertRaises(storage.StorageError), store.transaction():
                store.execute(ACCOUNT, ("a", 1, 1))
                with self.assertRaises(sqlite3.IntegrityError):
                    store.execute(ACCOUNT.replace("INSERT", "INSERT OR ROLLBACK"), ("a", 1, 1))
                with self.assertRaises(storage.StorageError), store.transaction():
                    self.fail("nested transaction")
                store.execute(ACCOUNT, ("b", 1, 1))
            with store.transaction():
                self.assertEqual(store.execute("SELECT * FROM budget_accounts"), [])

    def test_protected_controls_and_data_operations(self):
        self.initialize()
        with self.connect() as store, store.transaction():
            for sql in ("PRAGMA trusted_schema=ON", "PRAGMA busy_timeout=0",
                        "PrAgMa main.ignore_check_constraints(ON)", "PRAGMA defer_foreign_keys=ON",
                        "PRAGMA defer_foreign_keys=OFF", "PRAGMA foreign_keys=OFF", "PRAGMA synchronous=OFF",
                        "PRAGMA journal_mode=DELETE", "PRAGMA user_version=2", "PRAGMA writable_schema=ON",
                        "PRAGMA optimize", "CREATE TABLE extra(a)", "CREATE TEMP TABLE extra(a)",
                        "DROP INDEX pending_attempt", "ALTER TABLE operations ADD COLUMN extra",
                        "ATTACH DATABASE ':memory:' AS extra", "DETACH DATABASE main",
                        "SELECT load_extension('invalid')"):
                with self.subTest(sql=sql), self.assertRaises(storage.StorageError):
                    store.execute(sql)
            for name, value in (("trusted_schema", 0), ("busy_timeout", 5000), ("ignore_check_constraints", 0),
                                ("defer_foreign_keys", 0), ("foreign_keys", 1), ("synchronous", 2),
                                ("journal_mode", "wal"), ("user_version", 1)):
                self.assertEqual(store.execute("PRAGMA " + name), [(value,)])
            with self.assertRaises(sqlite3.IntegrityError):
                store.execute(ACCOUNT, ("bad", "invalid", 1))
            store.execute(ACCOUNT, ("pool", 1, 10))
            with self.assertRaises(sqlite3.IntegrityError):
                store.execute(ALLOCATION, ("missing", "missing", "pool"))
            with self.assertRaises(storage.StorageError):
                store.execute("PRAGMA defer_foreign_keys=OFF")
            store.execute("UPDATE budget_accounts SET max_tokens=? WHERE account_id=?", (20, "pool"))
        with self.connect() as store, store.transaction():
            self.assertEqual(store.execute("SELECT account_id,max_tokens FROM budget_accounts"), [("pool", 20)])
            self.assertEqual(store.execute("SELECT * FROM reservation_allocations"), [])

    def test_commit_failure_rolls_back(self):
        self.initialize()
        with self.connect() as store:
            # Test-only fault injection before the public transaction starts.
            store._db.execute("PRAGMA defer_foreign_keys=ON")
            with self.assertRaises(sqlite3.IntegrityError), store.transaction():
                self.assertEqual(store.execute("PRAGMA defer_foreign_keys"), [(1,)])
                store.execute(ACCOUNT, ("pool", 1, 10))
                store.execute(ALLOCATION, ("missing", "missing", "pool"))
                self.assertEqual(store.execute("SELECT count(*) FROM reservation_allocations"), [(1,)])
            with store.transaction():
                self.assertEqual(store.execute("SELECT * FROM budget_accounts"), [])
                self.assertEqual(store.execute("SELECT * FROM reservation_allocations"), [])

    def test_unsupported_runtime_and_unsafe_parent(self):
        with patch.object(sqlite3, "sqlite_version_info", (3, 36, 0)):
            with self.assertRaises(storage.StorageError):
                self.initialize()
        self.parent.chmod(0o770)
        with self.assertRaises(storage.StorageError):
            self.initialize()
        self.assertFalse(self.root.exists())

    def test_independent_writer_timeout_and_recovery(self):
        self.initialize()
        with self.connect() as first, patch.object(storage, "_TIMEOUT", 0.05), self.connect() as second:
            with first.transaction():
                first.execute(ACCOUNT, ("a", 1, 1))
                with self.assertRaises(storage.Busy), second.transaction():
                    self.fail("two writers")
            with second.transaction():
                self.assertEqual(second.execute("SELECT account_id FROM budget_accounts"), [("a",)])

    def test_integer_domain(self):
        self.initialize()
        with self.connect() as store, store.transaction():
            for value in (True, False, -1, 2**63, 1.0):
                with self.subTest(value=value), self.assertRaises(ValueError):
                    store.execute(ACCOUNT, ("a", value, 1))
            with self.assertRaises(ValueError):
                store.execute("SELECT :v", {"v": True})
            for value in ("1", "1.0", None):
                with self.assertRaises(sqlite3.IntegrityError):
                    store.execute(ACCOUNT, ("a", value, 1))
            store.execute(ACCOUNT, ("a", 0, 2**63 - 1))
            with self.assertRaises(sqlite3.IntegrityError):
                store.execute("UPDATE budget_accounts SET max_tokens=max_tokens+1")

    def test_operation_identity(self):
        self.initialize()
        with self.connect() as store, store.transaction():
            store.execute(OPERATION, ("a", "candidate", "head"))
            with self.assertRaises(sqlite3.IntegrityError):
                store.execute(OPERATION, ("b", "candidate", "new"))
            with self.assertRaises(sqlite3.IntegrityError):
                store.execute("UPDATE operations SET phase='invalid'")
            store.execute("UPDATE operations SET phase='reviewed'")
            with self.assertRaises(sqlite3.IntegrityError):
                store.execute(OPERATION, ("b", "candidate", "head"))
            store.execute(OPERATION, ("b", "candidate", "new"))

    def test_scoped_relationships(self):
        self.initialize()
        with self.connect() as store, store.transaction():
            for name in ("a", "b"):
                store.execute(OPERATION, (name, name, "head"))
            store.execute(APPROVAL, ("auth", "a", "delegation", "x"))
            store.execute(APPROVAL, ("lead", "a", "transition", "p"))
            store.execute(APPROVAL, ("other", "b", "transition", "q"))
            store.execute(APPROVAL, ("next", "a", "delegation", "y"))
            store.execute(ACCOUNT, ("pool", 2, 100))
            for args in (("x", "b", "auth", 1, "reserved"), ("y", "a", "auth", 1, "reserved"),
                         ("x", "a", "auth", 1, "invalid"), ("x", "a", "auth", 1, "settled")):
                with self.assertRaises(sqlite3.IntegrityError):
                    store.execute(ATTEMPT, args)
            store.execute(ATTEMPT, ("x", "a", "auth", 1, "reserved"))
            for sql, args in (
                (APPROVAL, ("auth", "b", "delegation", "z")),
                (ATTEMPT, ("y", "a", "next", 2, "reserved")),
                (EVIDENCE, ("b", "x")),
                (ALLOCATION, ("b", "x", "pool")),
                (ALLOCATION, ("a", "x", "missing")),
                (TRANSITION, ("b", 1, "q", "x", "other", "handoff")),
                (TRANSITION, ("b", 1, "p", None, "lead", "resume")),
                (TRANSITION, ("a", 1, "p", "x", "lead", "before_dispatch")),
                (TRANSITION, ("a", 1, "p", None, "lead", "handoff")),
            ):
                with self.subTest(args=args), self.assertRaises(sqlite3.IntegrityError):
                    store.execute(sql, args)
            for sql, args in ((EVIDENCE, ("a", "x")), (ALLOCATION, ("a", "x", "pool")),
                              (TRANSITION, ("a", 1, "p", "x", "lead", "handoff"))):
                store.execute(sql, args)
                with self.assertRaises(sqlite3.IntegrityError):
                    store.execute(sql, args)
            store.execute("UPDATE attempts SET status='settled',actual_tokens=0,outcome_digest='proof'")
            with self.assertRaises(sqlite3.IntegrityError):
                store.execute(ATTEMPT, ("y", "a", "next", 1, "reserved"))
            with self.assertRaises(sqlite3.IntegrityError):
                store.execute("DELETE FROM operations")

    def test_unsafe_roots(self):
        link = self.parent / "link"
        link.symlink_to(self.parent)
        for root in (Path("relative"), self.parent / ".." / "state", link / "state",
                     self.workspace / "state", self.parent):
            with self.assertRaises(storage.StorageError):
                storage.initialize(root, **self.options)
        (self.parent / ".git").mkdir()
        with self.assertRaises(storage.StorageError):
            self.initialize()

    def test_workspace_identity(self):
        self.initialize()
        alias = self.parent / "workspace-link"
        alias.symlink_to(self.root)
        for workspace in (self.root, self.root / "evidence", self.parent, alias, alias / "evidence"):
            with self.assertRaises(storage.StorageError), storage.open_existing(self.root, workspaces=(workspace,)):
                self.fail("workspace overlaps ledger")

    def test_case_aliases(self):
        self.initialize()
        alias = self.root.with_name(self.root.name.swapcase())
        if not alias.exists():
            self.skipTest("case-sensitive filesystem")
        self.assertTrue(alias.samefile(self.root))
        for workspace in (self.root, self.root / "evidence", self.parent):
            with self.assertRaises(storage.StorageError), storage.open_existing(alias, workspaces=(workspace,)):
                self.fail("alias overlaps ledger")

    def test_bare_repository_at_root(self):
        self.initialize()
        (self.root / "HEAD").write_text("ref: refs/heads/main\n")
        (self.root / "objects").mkdir()
        (self.root / "refs").mkdir()
        self.reject()

    def test_unsafe_files(self):
        self.initialize()
        for path in (self.root, self.database, self.root / "evidence"):
            original = path.stat().st_mode
            path.chmod(0o777)
            self.reject()
            path.chmod(original)
            saved = path.with_suffix(".saved")
            path.rename(saved)
            path.symlink_to(saved)
            self.reject()
            path.unlink()
            saved.rename(path)
        for suffix in ("-wal", "-shm", "-journal"):
            sidecar = Path(str(self.database) + suffix)
            sidecar.symlink_to(self.database)
            self.reject()
            sidecar.unlink()
        os.link(self.database, self.parent / "alias")
        self.reject()
