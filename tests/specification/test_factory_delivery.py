"""Offline Factory assignments with real Teams brief, preview and handoff validation."""

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from toolkit.factory import load_factory
from toolkit.factory.delivery import Attempt, BeforeDispatch, Delivery, ReviewedProposal
from toolkit.factory.providers import (
    Candidate, CandidateId, Category, Lifecycle, Maintenance, Operation, Provenance, ProviderId,
    RepositoryId, Revision, Snapshot,
)
from toolkit.teams import handoff
from toolkit.teams.brief import prepare_brief


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError))
        self.enterContext(patch("socket.socket", side_effect=AssertionError))
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.path = root / "trace.json"
        workspace = root / "workspace"
        workspace.mkdir()
        config = root / "config"
        shutil.copytree(ROOT / "docs/examples/factory", config)
        for path in (config / "factory.yaml", config / "maintenance/team.yaml"):
            path.write_text(path.read_text().replace(
                "[read-only, workspace-write", "[model, fresh-session, shell, read-only, workspace-write"
            ).replace("workspace-write]", "workspace-write, structured-response]"))
        factory = load_factory("factory.yaml", trusted_root=config)
        repo = RepositoryId(ProviderId(Category.SCM, "forge"), "repo")
        snap = Snapshot(CandidateId(repo, "proposal"), Revision("base"), Revision("head"))
        op = Operation.DEPENDENCY_UPDATE
        metadata = Maintenance(ProviderId(Category.DEPENDENCY, "updater"), snap, op,
                               Provenance.VERIFIED_PROVIDER)
        self.context = dict(current=Candidate(snap, Lifecycle.OPEN), metadata=metadata)
        self.job = Delivery(factory=factory, project="alpha", snapshot=snap, operation=op,
                            task="Update library", paths=("packages/alpha/file",), authority="local edits",
                            workspace=str(workspace),
                            client="codex", model="example", probes=("inspect",))
        self.trace = self.job.start({})
        self.history = ()
        self.tokens = 900
        self.rev = Revision("local-1")
        self.confirm = dict(session="S2", isolation="fresh-session", source="launch/2",
                            read_only_source="permissions/2")

    def brief(self, **changes):
        return self.job.brief(self.trace, history=self.history, remaining_tokens=self.tokens,
                              **(self.context | changes))

    def attempt(self, response, **options):
        brief = self.brief()
        auth = brief["response"].get("execution_id") or brief["response"].get("review_id")
        return replace(Attempt(self.job.client, self.job.required, brief, auth, response, self.rev), **options)

    def propose(self, attempt, **options):
        return self.job.propose(self.trace, attempt, history=self.history, **self.context, **options)

    def record(self, attempt, **options):
        row = self.propose(attempt, **options)
        self.path.write_text(json.dumps(self.trace))
        revision = attempt.implementation
        candidate = revision.uid if revision and attempt.brief["state"] == "execute" else None
        handoff.advance(self.path, approve=row["proposal_id"], brief=attempt.brief,
                        response=attempt.response, candidate=candidate, **options)
        self.trace = json.loads(self.path.read_text())
        self.history += (attempt,)
        self.tokens -= 10
        self.assertEqual(row, self.trace[-1])
        return row

    def resume(self):
        options = dict(resolution="resolved")
        row = handoff.advance(self.path, **options)
        handoff.advance(self.path, approve=row["proposal_id"], **options)
        self.trace = json.loads(self.path.read_text())

    def result(self, approve):
        return ReviewedProposal(self.job, self.path, approve=approve, history=self.history, **self.context)

    def edit(self):
        response = deepcopy(self.brief()["response"])
        response.update(candidate=self.rev.uid, changed_paths=list(self.job.paths), evidence="diff")
        response["checks"]["inspect"].update(candidate=self.rev.uid, outcome="passed", result="ok")
        for probes in response["criterion_probes"].values():
            probes.append("inspect")
        return response

    def review(self):
        self.record(self.attempt(self.edit()))
        brief = self.brief()
        self.assertNotIn("authority", brief)
        response = deepcopy(brief["response"])
        response.update(session="S2", context="fresh", prior_verdict_visible=False, read_only=True)
        for observation in response["observations"].values():
            observation.update(probe="inspect", outcome="passed", result="observed")
        return response

    def test_preview(self):
        for client, model in (("codex", "example"), ("claude", "claude-sonnet-4-6")):
            job = replace(self.job, client=client, model=model)
            trace = job.start({})
            self.path.write_text(json.dumps(trace))
            preview = job.preview(self.path, trace, history=(), remaining_tokens=900, **self.context)
            self.assertEqual(preview["permission"], "workspace-write")
            brief = job.brief(trace, history=(), remaining_tokens=900, **self.context)
            self.assertEqual(brief["settings"], {"model": model})
            self.assertEqual(brief["scope"], self.job.paths[0])
            self.assertEqual(brief["base"], "head")
            self.assertEqual(brief["remaining_tokens"], 900)
            self.assertIn("verification: independent-verification", brief["criteria"])
            self.assertIn("ci_checks: unit", brief["criteria"])
            self.assertIn("evidence: revision-report", brief["criteria"])

    def test_restrictions(self):
        for change in (dict(operation=Operation.LOCKFILE_REFRESH), dict(authority=" "),
                       dict(paths=()), dict(paths=("packages/alpha", *self.job.paths)),
                       dict(paths=("packages/beta/file",)), dict(paths=self.job.paths * 2),
                       dict(paths=("packages/alpha/../file",)), dict(model=""), dict(client="unknown"),
                       dict(client="claude", required=("shell",)), dict(required=("sandbox",))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                replace(self.job, **change)
        for tokens in (0, 12001, True):
            with self.assertRaises(ValueError):
                self.job.brief(self.trace, history=(), remaining_tokens=tokens, **self.context)
        with self.assertRaises(ValueError):
            self.propose(self.attempt(self.edit(), authorize=None))
        with self.assertRaises(ValueError):
            self.propose(self.attempt(self.edit() | dict(changed_paths=["packages/alpha/other"])))

    def test_gates_and_provenance(self):
        gate = dict(action="edit", scope="file", target="alpha", status="pending", source="lead")
        with self.assertRaisesRegex(ValueError, "pending"):
            self.job.brief(self.job.start({"project-approval": gate}), history=(), remaining_tokens=900, **self.context)
        metadata = self.context["metadata"]
        for change in (dict(provenance=Provenance.UNTRUSTED), dict(operation=Operation.LOCKFILE_REFRESH),
                       dict(provider=replace(metadata.provider, name="other"))):
            with self.assertRaisesRegex(ValueError, "maintenance context"):
                self.brief(metadata=replace(metadata, **change))
        with self.assertRaisesRegex(ValueError, "maintenance context"):
            closed = Candidate(metadata.snapshot, Lifecycle.CLOSED)
            self.brief(current=closed)

    def test_bindings(self):
        s = self.job.snapshot
        c = s.candidate
        for other in (replace(s, base=Revision("later")), replace(s, head=Revision("later")),
                      replace(s, candidate=replace(c, uid="other")),
                      replace(s, candidate=replace(c, repository=replace(c.repository, uid="other")))):
            with self.assertRaises(ValueError):
                self.brief(current=Candidate(other, Lifecycle.OPEN))
            with self.assertRaises(ValueError):
                self.brief(metadata=replace(self.context["metadata"], snapshot=other))
        for job in (replace(self.job, client="claude"), replace(self.job, model="other"),
                    replace(self.job, factory=replace(self.job.factory, id="other"))):
            with self.assertRaisesRegex(ValueError, "assignment changed"):
                job.brief(self.trace, history=(), remaining_tokens=900, **self.context)
        with self.assertRaises(ValueError):
            self.propose(self.attempt(self.edit(), implementation=Revision("wrong")))

    def allow_attempts(self, limit=4):
        factory = self.job.factory
        team, = factory.teams
        alpha, beta = team.projects
        alpha = replace(alpha, policy=replace(alpha.policy, max_attempts=limit))
        team = replace(team, policy=replace(team.policy, max_attempts=limit), projects=(alpha, beta))
        self.job = replace(self.job, factory=replace(factory, teams=(team,)))
        self.trace = self.job.start({})
        self.history = ()
        self.tokens = 900

    def test_alternative_teams_handoffs(self):
        original = self.brief()
        for model, probe in (("other", "inspect"), ("example", "different")):
            brief = prepare_brief(self.trace, skill="implement", task=original["task"],
                                  workspace=self.job.workspace, base="head", model=model,
                                  probes=[probe], remaining_tokens=self.tokens)
            response = self.edit()
            response["execution_id"] = brief["response"]["execution_id"]
            response["checks"] = {probe: response["checks"]["inspect"]}
            response["criterion_probes"] = {key: [probe] for key in brief["criteria"]}
            self.path.write_text(json.dumps(self.trace))
            options = dict(brief=brief, response=response, candidate=self.rev.uid)
            row = handoff.advance(self.path, **options)
            handoff.advance(self.path, approve=row["proposal_id"], **options)
            self.assertEqual(row["to"], "verify")
            attempt = Attempt("codex", (), brief, response["execution_id"], response, self.rev)
            with self.assertRaisesRegex(ValueError, "historical delegation"):
                self.job.brief(json.loads(self.path.read_text()), history=(attempt,),
                               remaining_tokens=800, **self.context)

    def test_history_required(self):
        self.review()
        attempt, = self.history
        for history in ((), (attempt, attempt), (replace(attempt, authorize="other"),),
                        (replace(attempt, client="claude"),), (replace(attempt, response=None),),
                        (replace(attempt, response=attempt.response | {"execution_id": "other"}),)):
            self.history = history
            with self.assertRaises(ValueError):
                self.brief()
        self.history = (attempt,)
        self.trace[-1]["implementation"]["execution_id"] = "other"
        with self.assertRaises(ValueError):
            self.brief()

    def test_recorded_completion_only(self):
        attempt = self.attempt(self.review())
        row = self.propose(attempt, confirmation=self.confirm)
        self.assertEqual(row["to"], "complete")
        approval = row["proposal_id"]
        with self.assertRaises(ValueError):
            self.result(approval)
        with self.assertRaises(TypeError):
            ReviewedProposal(snapshot=self.job.snapshot, implementation=self.rev, digest="x",
                             changed_paths=self.job.paths, review_id="fake")
        self.record(attempt, confirmation=self.confirm)
        for invalid in (None, "other"):
            with self.assertRaises(ValueError):
                self.result(invalid)
        original = self.path.read_bytes()
        result = self.result(approval)
        self.assertEqual(result, self.result(approval))
        self.assertEqual(original, self.path.read_bytes())
        self.assertEqual(result.snapshot, self.job.snapshot)
        self.assertEqual(result.implementation, self.rev)
        self.assertEqual(result.changed_paths, self.job.paths)
        self.assertEqual(result.review_id, attempt.authorize)
        self.assertEqual(result.digest, self.job.factory.digest)
        for field in ("review", "confirmation", "proposal_id", "observations"):
            trace = deepcopy(self.trace)
            del trace[-1][field]
            self.path.write_text(json.dumps(trace))
            with self.assertRaises(ValueError):
                self.result(approval)
        self.trace[-1]["review"]["review_id"] = "invented"
        self.path.write_text(json.dumps(self.trace))
        with self.assertRaises(ValueError):
            self.result(approval)

    def test_recorded_review_requires_json_booleans(self):
        attempt = self.attempt(self.review())
        approval = self.record(attempt, confirmation=self.confirm)["proposal_id"]
        original = self.path.read_bytes()
        result = self.result(approval)
        for field, value in (("read_only", 1), ("prior_verdict_visible", 0)):
            with self.subTest(field=field):
                trace = json.loads(original)
                self.assertIs(trace[-1]["review"][field], bool(value))
                trace[-1]["review"][field] = value
                self.path.write_text(json.dumps(trace))
                with self.assertRaisesRegex(ValueError, "recorded transition"):
                    self.result(approval)
        self.path.write_bytes(original)
        self.assertEqual(self.result(approval), result)

    def test_last_attempt_replay_and_exhaustion(self):
        attempt = self.attempt(self.review())
        with self.assertRaises(ValueError):
            self.propose(replace(attempt, implementation=Revision("wrong")))
        with self.assertRaises(ValueError):
            self.propose(replace(attempt, response=attempt.response | {"observations": {}}))
        row = self.propose(attempt)
        self.assertEqual(row["to"], "blocked")
        self.assertEqual(row, self.propose(attempt))
        self.record(attempt)
        self.resume()
        with self.assertRaisesRegex(ValueError, "budget"):
            self.brief()

    def block(self, **fields):
        block = {k: self.trace[0][k] for k in ("slice", "dependencies", "completed", "gates")}
        block.update({"from": "execute", "to": "blocked", "corrections_before": 0, "corrections_after": 0,
                      "blocker": dict(action="execute", cause="paused", resume_state="execute")})
        row = handoff.proposal(self.trace, block | fields)
        self.path.write_text(json.dumps(self.trace + [row]))
        self.resume()
        return row

    def test_reserved_interruption(self):
        attempt = Attempt("codex", (), self.brief(), self.brief()["response"]["execution_id"])
        with self.assertRaisesRegex(ValueError, "unresolved"):
            self.propose(attempt)
        self.history = (attempt,)
        with self.assertRaises(ValueError):
            self.brief()
        row = self.block(attempt_id=attempt.authorize)
        self.history = (BeforeDispatch(row["proposal_id"]),)
        with self.assertRaises(ValueError):
            self.brief()
        self.history = (replace(attempt, interruption_id=row["proposal_id"]),)
        self.record(self.attempt(self.edit()))
        with self.assertRaisesRegex(ValueError, "budget"):
            self.brief()

    def test_before_dispatch(self):
        old = self.brief()["response"]["execution_id"]
        row = self.block()
        for history in ((), (BeforeDispatch("wrong"),)):
            self.history = history
            with self.assertRaises(ValueError):
                self.brief()
        self.history = (BeforeDispatch(row["proposal_id"]),)
        self.assertNotEqual(old, self.brief()["response"]["execution_id"])
        with self.assertRaises(ValueError):
            self.propose(self.attempt(self.edit(), authorize=old))
        row = self.record(self.attempt(self.review()), confirmation=self.confirm)
        self.assertEqual(self.result(row["proposal_id"]).implementation, self.rev)

    def test_interrupted_without_candidate(self):
        attempt = self.attempt(self.edit(), implementation=None)
        with self.assertRaises(ValueError):
            self.propose(attempt)
        response = attempt.response
        response.update(candidate=None, changed_paths=[], issues=["interrupted"])
        response["checks"]["inspect"].update(candidate=None, outcome="blocked")
        for change in (dict(issues=[]), dict(evidence=""), dict(changed_paths=list(self.job.paths))):
            with self.assertRaises(ValueError):
                self.propose(replace(attempt, response=response | change))
        with self.assertRaises(ValueError):
            self.propose(replace(attempt, implementation=self.rev))
        row = self.record(attempt)
        self.assertEqual(row["to"], "blocked")
        self.resume()
        fresh = self.attempt(self.edit())
        self.assertNotEqual(fresh.authorize, attempt.authorize)
        self.assertEqual(self.record(fresh)["to"], "verify")
        with self.assertRaisesRegex(ValueError, "budget"):
            self.brief()

    def test_resume_review(self):
        self.allow_attempts()
        attempt = self.attempt(self.review())
        self.record(attempt)
        self.resume()
        self.assertNotEqual(self.brief()["response"]["review_id"], attempt.authorize)
        self.trace[-1]["candidate"] = "other"
        with self.assertRaises(ValueError):
            self.brief()

    def test_correction_preserves_proposal(self):
        self.allow_attempts()
        before = self.brief()
        response = self.review()
        key = next(iter(response["observations"]))
        for outcome in ("blocked", "failed"):
            response["observations"][key]["outcome"] = outcome
            self.assertEqual(self.propose(self.attempt(response), confirmation=self.confirm)["to"], "blocked")
        fix = dict(criterion=key, edit="fix")
        self.record(self.attempt(response), confirmation=self.confirm, correction=fix)
        self.assertEqual(self.brief()["corrections_left"], before["corrections_left"] - 1)
        with self.assertRaisesRegex(ValueError, "new candidate"):
            self.propose(self.attempt(self.edit()))
        self.rev = Revision("local-2")
        row = self.record(self.attempt(self.review()), confirmation=self.confirm)
        result = self.result(row["proposal_id"])
        self.assertEqual(result.snapshot.candidate, self.job.snapshot.candidate)
        self.assertEqual(result.implementation, self.rev)

    def test_teams_correction_ceiling(self):
        self.allow_attempts(8)
        for i in range(3):
            self.rev = Revision(f"edit-{i}")
            response = self.review()
            key = next(iter(response["observations"]))
            response["observations"][key]["outcome"] = "failed"
            fix = dict(criterion=key, edit="fix")
            row = self.record(self.attempt(response), confirmation=self.confirm, correction=fix)
            self.assertEqual(row["to"], "execute" if i < 2 else "blocked")
        self.assertEqual(row["blocker"]["cause"], "correction budget exhausted")
