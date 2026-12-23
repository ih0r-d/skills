"""Offline examples of the three maintenance ports."""

from dataclasses import FrozenInstanceError, replace
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from toolkit.factory import load_factory
from toolkit.factory.policy import OPERATIONS
from toolkit.factory.providers import (
    CI, SCM, Candidate, CandidateId, Capability, Category, CheckId, Conclusion, Dependency,
    Failure, Lifecycle, Maintenance, Observation, Operation, Ports, Provenance, ProviderError,
    ProviderId, RepositoryId, Revision, Snapshot, Status, checks_pass,
)


REPO = RepositoryId(ProviderId(Category.SCM, "forge"), "repo:384")
CHANGE = CandidateId(REPO, "proposal/7")
CURRENT = Snapshot(CHANGE, Revision("base:15"), Revision("object/next"))
BUILD = CheckId(ProviderId(Category.CI, "runner"), "workflow:1", "job:4")
GREEN = Observation(CURRENT, BUILD, "run:9", CURRENT.head, Status.COMPLETED, Conclusion.SUCCESS, ("report:1",))


class Source:
    identity = REPO.scm
    capabilities = frozenset({Capability.CANDIDATES, Capability.CHANGED_FILES})

    def resolve(self, locator):
        if locator != "fictional-alpha-001":
            raise ProviderError(Failure.NOT_FOUND)
        return REPO

    def candidates(self, repository):
        return (CHANGE,) if repository == REPO else ()

    def current(self, candidate):
        if candidate != CHANGE:
            raise ProviderError(Failure.NOT_FOUND)
        return Candidate(CURRENT, Lifecycle.OPEN)

    def changed_paths(self, snapshot):
        if snapshot != CURRENT:
            raise ProviderError(Failure.STALE)
        return ("packages/old", "packages/new")


class Checks:
    identity = BUILD.ci
    capabilities = frozenset({Capability.CHECKS})

    def observe(self, snapshot, required):
        return (GREEN,) if snapshot == CURRENT and BUILD in required else ()


class Updates:
    identity = ProviderId(Category.DEPENDENCY, "updater")
    capabilities = frozenset({Operation.DEPENDENCY_UPDATE})

    def describe(self, snapshot):
        if snapshot != CURRENT:
            raise ProviderError(Failure.STALE)
        return Maintenance(self.identity, snapshot, Operation.DEPENDENCY_UPDATE,
                           Provenance.VERIFIED_PROVIDER, "runtime group", "epoch:7", "nightly/next")


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket", side_effect=AssertionError))
        factory = load_factory("factory.yaml", trusted_root=ROOT / "docs/examples/factory")
        self.project = factory.teams[0].projects[0]
        self.ports = Ports(Source(), Checks(), Updates())

    def test_read_ports(self):
        ports = self.ports
        ports.require(self.project, Operation.DEPENDENCY_UPDATE)
        repository = ports.scm.resolve(self.project.repository)
        self.assertNotEqual(repository.uid, self.project.repository)
        candidate, = ports.scm.candidates(repository)
        current = ports.scm.current(candidate)
        self.assertEqual(current, Candidate(CURRENT, Lifecycle.OPEN))
        self.assertEqual(ports.scm.changed_paths(current.snapshot), ("packages/old", "packages/new"))
        result = ports.ci.observe(current.snapshot, (BUILD,))
        self.assertTrue(checks_pass(current.snapshot, (BUILD,), result))
        self.assertEqual(result[0].evidence, ("report:1",))
        self.assertEqual(ports.dependency.describe(current.snapshot).snapshot, current.snapshot)

    def test_identity_and_revision(self):
        other = replace(REPO, scm=ProviderId(Category.SCM, "second"))
        self.assertEqual(self.ports.scm.candidates(other), ())
        with self.assertRaises(ValueError):
            RepositoryId(BUILD.ci, REPO.uid)
        with self.assertRaises(FrozenInstanceError):
            CURRENT.head.uid = "other"
        with self.assertRaises(TypeError):
            replace(CURRENT, head="main")
        with self.assertRaises(ValueError):
            Revision(" ")
        with self.assertRaises(ProviderError) as caught:
            self.ports.scm.changed_paths(replace(CURRENT, base=Revision("later")))
        self.assertIs(caught.exception.reason, Failure.STALE)

    def test_capability_and_identity_mismatch(self):
        for category in Category:
            project = replace(self.project, **{category.value: "other"})
            with self.assertRaisesRegex(ValueError, "provider mismatch"):
                self.ports.require(project, Operation.DEPENDENCY_UPDATE)
        with self.assertRaises(ProviderError) as missing:
            self.ports.require(self.project, Operation.LOCKFILE_REFRESH)
        self.assertIs(missing.exception.reason, Failure.MISSING_CAPABILITY)
        self.ports.scm.capabilities = frozenset({Capability.CANDIDATES})
        with self.assertRaises(ProviderError) as missing:
            self.ports.require(self.project, Operation.DEPENDENCY_UPDATE)
        self.assertIs(missing.exception.reason, Failure.MISSING_CAPABILITY)
        with self.assertRaises(ProviderError) as unsupported:
            self.ports.require(self.project, "merge")
        self.assertIs(unsupported.exception.reason, Failure.UNSUPPORTED)

    def test_ci_binding(self):
        synthetic = replace(GREEN, tested=Revision("synthetic-merge"))
        self.assertFalse(checks_pass(CURRENT, (BUILD,), (synthetic,)))
        for snapshot in (
            replace(CURRENT, base=Revision("new-base")), replace(CURRENT, head=Revision("new-head")),
            replace(CURRENT, candidate=replace(CHANGE, uid="other")),
            replace(CURRENT, candidate=replace(CHANGE, repository=replace(REPO, uid="other"))),
        ):
            self.assertFalse(checks_pass(snapshot, (BUILD,), (GREEN,)))
        for check in (replace(BUILD, ci=ProviderId(Category.CI, "other")),
                      replace(BUILD, workflow="other"), replace(BUILD, uid="other")):
            self.assertFalse(checks_pass(CURRENT, (check,), (GREEN,)))

    def test_distinct_checks_and_ambiguous_reruns(self):
        # Two jobs displayed as "build" have different workflow identities.
        other = replace(BUILD, workflow="workflow:2")
        second = replace(GREEN, execution="run:10", check=other)
        self.assertTrue(checks_pass(CURRENT, (BUILD, other), (second, GREEN)))
        self.assertFalse(checks_pass(CURRENT, (BUILD, other), (GREEN,)))
        self.assertFalse(checks_pass(CURRENT, (BUILD, BUILD), (GREEN, GREEN)))
        self.assertFalse(checks_pass(CURRENT, (), ()))
        for observations in ((), (GREEN, GREEN), (GREEN, replace(GREEN, execution="run:10")),
                             (GREEN, second)):
            self.assertFalse(checks_pass(CURRENT, (BUILD,), observations))

    def test_only_completed_success(self):
        for status in Status:
            for conclusion in (*Conclusion, None):
                observation = replace(GREEN, status=status, conclusion=conclusion)
                self.assertEqual(checks_pass(CURRENT, (BUILD,), (observation,)),
                                 status is Status.COMPLETED and conclusion is Conclusion.SUCCESS)
        with self.assertRaises(TypeError):
            replace(GREEN, evidence=["mutable"])

    def test_metadata(self):
        update = self.ports.dependency.describe(CURRENT)
        self.assertEqual((update.current, update.proposed), ("epoch:7", "nightly/next"))
        self.assertIs(update.provenance, Provenance.VERIFIED_PROVIDER)
        refresh = Maintenance(update.provider, CURRENT, Operation.LOCKFILE_REFRESH, Provenance.UNTRUSTED)
        self.assertIsNone(refresh.proposed)
        self.assertIs(refresh.provenance, Provenance.UNTRUSTED)
        with self.assertRaises(ProviderError):
            replace(update, operation="merge")

    def test_failure_boundary(self):
        with self.assertRaises(ProviderError) as missing:
            self.ports.scm.resolve("untrusted secret payload")
        self.assertEqual(str(missing.exception), "not-found")
        with self.assertRaises(TypeError):
            ProviderError("raw remote response")
        with patch.object(self.ports.ci, "observe", side_effect=ProviderError(Failure.AMBIGUOUS)):
            with self.assertRaises(ProviderError) as ambiguous:
                self.ports.ci.observe(CURRENT, (BUILD,))
            self.assertIs(ambiguous.exception.reason, Failure.AMBIGUOUS)

    def test_read_only_surface(self):
        self.assertEqual({item.value for item in Operation}, OPERATIONS)
        for port, methods in (
            (SCM, {"resolve", "candidates", "current", "changed_paths"}),
            (CI, {"observe"}), (Dependency, {"describe"}),
        ):
            self.assertEqual({name for name in dir(port) if not name.startswith("_")},
                             methods | {"identity", "capabilities"})
