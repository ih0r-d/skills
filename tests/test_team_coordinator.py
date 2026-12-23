"""Offline coordinator example and fail-closed execution checks."""

import json
from pathlib import Path
import subprocess

from test_team_execution import MultiClientFixture
from toolkit.teams.coordinator import run, step
from toolkit.teams.handoff import advance


class CoordinatorTests(MultiClientFixture):
    def setUp(self):
        super().setUp()
        self.implement = dict(self.options, client="claude", required=["json-schema"])
        self.review = dict(client="codex", model="example", reasoning_effort="low",
                           skill="review-code", probes=["inspect"], required=["sandbox"])

    def delegate(self, options):
        preview = step(self.path, **options)
        self.assertEqual(preview, step(self.path, **options))
        self.brief = preview["brief"]  # Input to the fake client only.
        before = self.path.read_bytes()
        report = step(self.path, **options, authorize=preview["delegation_id"],
                      write=preview["role"] == "implementer")
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(report["delegation_id"], preview["delegation_id"])
        return report

    def approve(self, report, target, **lead):
        response = json.loads((Path(report["evidence"]) / "response.json").read_bytes())
        evidence = dict(brief=report["brief"], response=response, **lead)
        proposal = advance(self.path, **evidence)
        self.assertEqual(proposal["to"], target)
        return advance(self.path, approve=proposal["proposal_id"], **evidence)

    def test_offline_workflow(self):
        implementation = self.delegate(self.implement)
        self.assertEqual(implementation["proposal"]["to"], "blocked")
        self.assertEqual(implementation["usage"]["total_tokens"], 25)
        self.approve(implementation, "verify", candidate="rev")

        preview = step(self.path, **self.review)
        self.assertEqual(preview["remaining_tokens"], 75)
        self.assertEqual(preview["role"], "verifier")
        self.assertEqual(preview["permission"], "read-only")
        with self.assertRaisesRegex(ValueError, "write"):
            step(self.path, **self.review, authorize=preview["delegation_id"], write=True)
        review = self.delegate(self.review)
        self.assertEqual(review["proposal"]["to"], "blocked")
        self.assertEqual(review["remaining_after"], 35)
        self.assertEqual(review["session"], self.session)
        self.assertIn("read-only", self.run_client.call_args.args[0])
        self.approve(review, "complete", confirmation=dict(
            session=self.session, isolation="fresh-session", source="fixture thread.started",
            read_only_source="fixture sandbox arguments"))
        with self.assertRaisesRegex(ValueError, "retain with lead"):
            step(self.path, **self.review)
        self.assertEqual([call.args[0][0] for call in self.run_client.call_args_list], ["claude", "codex"])

    def test_preview_and_authorization(self):
        preview = step(self.path, **self.implement)
        self.assertEqual(preview["permission"], "workspace-write")
        self.assertEqual(preview["skill"], "implement")
        self.assertEqual(preview["client"], "claude")
        self.assertEqual(preview["remaining_tokens"], 100)
        self.assertEqual(set(self.path.parent.iterdir()), {self.path, self.workspace})
        approved = preview["delegation_id"]
        with self.assertRaisesRegex(ValueError, "allow-write"):
            step(self.path, **self.implement, authorize=approved)
        for change in (dict(client="codex"), dict(required=[]), dict(model="claude-opus-4-6"),
                       dict(reasoning_effort="high"), dict(remaining_tokens=99), dict(probes=["other"]),
                       dict(timeout=1)):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "authorization"):
                step(self.path, **(self.implement | change), authorize=approved, write=True)
        with self.assertRaisesRegex(ValueError, "authorization"):
            step(self.path, **self.implement, authorize=self.brief["response"]["execution_id"], write=True)
        self.trace[0]["authority"] = "changed"
        self.path.write_text(json.dumps(self.trace))
        with self.assertRaisesRegex(ValueError, "authorization"):
            step(self.path, **self.implement, authorize=approved, write=True)
        self.run_client.assert_not_called()

    def test_invalid_trace_and_unsupported_requirements(self):
        for change in (dict(required=["sandbox"]), dict(client="unknown"), dict(skill="review-code"),
                       dict(reasoning_effort="unsupported"), dict(remaining_tokens=None)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                step(self.path, **(self.implement | change))
        self.path.write_text("[]")
        with self.assertRaises(ValueError):
            step(self.path, **self.implement)
        self.run_client.assert_not_called()

    def test_interrupted_attempt_cannot_switch_or_retry(self):
        self.interrupt = subprocess.TimeoutExpired("claude", 2)
        report = self.delegate(self.implement)
        self.assertEqual(report["status"], "interrupted")
        self.assertNotIn("proposal", report)
        with self.assertRaisesRegex(ValueError, "reserved"):
            step(self.path, **self.implement, authorize=report["delegation_id"], write=True)
        with self.assertRaisesRegex(ValueError, "reserved"):
            step(self.path, **(self.implement | dict(client="codex", required=[])))
        self.run_client.assert_called_once()

    def test_missing_response_or_budget_reset(self):
        report = self.delegate(self.implement)
        self.approve(report, "verify", candidate="rev")
        with self.assertRaisesRegex(ValueError, "budget"):
            step(self.path, **self.review, remaining_tokens=100)
        result = Path(report["evidence"]) / "result.json"
        saved = result.read_bytes()
        result.write_text(json.dumps(json.loads(saved) | {"remaining_after": 99}))
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            step(self.path, **self.review)
        result.write_bytes(saved)
        (Path(report["evidence"]) / "response.json").unlink()
        with self.assertRaisesRegex(ValueError, "missing prior"):
            step(self.path, **self.review)
        self.run_client.assert_called_once()

    def test_exhaustion_across_clients(self):
        report = self.delegate(self.implement | dict(remaining_tokens=25))
        self.approve(report, "verify", candidate="rev")
        for balance in (None, 100):
            with self.assertRaisesRegex(ValueError, "exhausted"):
                step(self.path, **self.review, remaining_tokens=balance)
        self.run_client.assert_called_once()

    def test_correction_and_lead_resumption(self):
        self.approve(self.delegate(self.implement), "verify", candidate="rev")

        def fail(events):
            item = events[2]["item"]
            item["text"] = item["text"].replace('"passed"', '"failed"')
            return events

        self.edit = fail
        review = self.delegate(self.review)
        self.approve(review, "execute", correction=dict(criterion="label", edit="fix label"),
                     confirmation=dict(session=self.session, isolation="fresh-session",
                                       source="fixture thread", read_only_source="fixture sandbox"))
        options = self.implement | dict(remaining_tokens=None)
        self.assertEqual(step(self.path, **options)["brief"]["corrections_left"], 1)
        response = self.response_for_correction(options)
        self.override["structured_output"] = response
        attempt = self.delegate(options)
        self.approve(attempt, "blocked")
        with self.assertRaisesRegex(ValueError, "retain with lead"):
            step(self.path, **options)
        resolution = "lead resolved blocker"
        proposal = advance(self.path, resolution=resolution)
        advance(self.path, resolution=resolution, approve=proposal["proposal_id"])
        fresh = step(self.path, **options)
        self.assertEqual(fresh["brief"]["corrections_left"], 1)
        self.assertEqual(fresh["remaining_tokens"], 10)
        self.assertNotEqual(attempt["delegation_id"], fresh["delegation_id"])
        with self.assertRaisesRegex(ValueError, "authorization"):
            step(self.path, **options, authorize=attempt["delegation_id"], write=True)

    def response_for_correction(self, options):
        self.brief = step(self.path, **options)["brief"]
        response = self.response()
        response["candidate"] = response["checks"]["inspect"]["candidate"] = "rev2"
        return response


class BoundedTests(MultiClientFixture):
    def setUp(self):
        super().setUp()
        self.implementation = dict(self.options, client="claude")
        del self.implementation["remaining_tokens"]
        self.review = dict(client="codex", skill="review-code", probes=["inspect"],
                           model="example", reasoning_effort="high", required=["sandbox"])
        self.confirm = dict(session=self.session, isolation="fresh-session", source="fixture thread",
                            read_only_source="fixture sandbox")

    def loop(self, **options):
        return run(self.path, **(dict(max_delegations=2, token_allowance=100) | options))

    def launch_next(self, delegation, **limits):
        preview = self.loop(delegation=delegation, **limits)
        self.assertEqual(preview.get("reason"), "authorization", preview)
        self.brief = preview["preview"]["brief"]
        self.authorization = preview["preview"]["delegation_id"]
        return self.loop(delegation=delegation, authorize=self.authorization,
                         write=self.brief["role"] == "implementer", **limits)

    def record(self, target, **lead):
        pending = self.loop(**lead)
        self.assertEqual(pending.get("reason"), "transition approval", pending)
        self.assertEqual(pending["proposal"]["to"], target)
        return self.loop(approve=pending["proposal"]["proposal_id"], **lead)

    def test_bounded_offline_workflow(self):
        implementation = self.launch_next(self.implementation)
        self.assertEqual(implementation["reason"], "candidate confirmation")
        self.assertEqual(implementation, self.loop())
        self.assertEqual(self.loop(candidate="rev", approve="wrong")["status"], "blocked")
        self.assertEqual(json.loads(self.path.read_bytes()), self.trace)
        self.assertEqual(self.record("verify", candidate="rev")["reason"], "delegation configuration")
        limited = self.loop(delegation=self.review, max_delegations=1)
        self.assertEqual(limited["reason"], "delegation limit")
        self.assertEqual(limited["remaining_tokens"], 75)
        stale = self.loop(delegation=self.review, authorize=self.authorization)
        self.assertEqual(stale["status"], "blocked")
        self.run_client.assert_called_once()
        review = self.launch_next(self.review)
        self.assertEqual(review["reason"], "independence confirmation")
        self.assertEqual(review["session"], self.session)
        self.assertEqual(self.brief["remaining_tokens"], 75)
        self.assertEqual(self.brief["settings"]["reasoning_effort"], "high")
        self.assertIn("read-only", self.run_client.call_args.args[0])
        self.assertEqual(self.loop(confirmation=self.confirm)["status"], "paused")
        done = self.record("complete", confirmation=self.confirm)
        self.assertEqual(done["status"], "completed")
        self.assertEqual((done["delegations"], done["tokens_used"], done["remaining_tokens"]), (2, 65, 35))
        self.assertEqual(done, self.loop())
        self.assertEqual([call.args[0][0] for call in self.run_client.call_args_list], ["claude", "codex"])

    def test_limits_and_missing_evidence(self):
        self.assertEqual(self.loop(max_delegations=0)["reason"], "delegation limit")
        self.assertEqual(self.loop(delegation=self.implementation | dict(required=["sandbox"]))["status"], "blocked")
        attempt = self.launch_next(self.implementation, token_allowance=25)
        self.assertEqual(self.record("verify", candidate="rev")["reason"], "token budget exhausted")
        (Path(attempt["evidence"]) / "response.json").unlink()
        self.assertIn("missing", self.loop(delegation=self.review)["reason"])
        self.run_client.assert_called_once()

    def test_interrupted(self):
        self.interrupt = subprocess.TimeoutExpired("claude", 2)
        stopped = self.launch_next(self.implementation)
        self.assertEqual(stopped["status"], "blocked")
        self.assertEqual(stopped["remaining_tokens"], 75)
        self.assertEqual(stopped, self.loop(delegation=self.review))
        (Path(stopped["evidence"]) / "result.json").unlink()
        self.assertEqual(self.loop()["reason"], "unfinished attempt")
        self.run_client.assert_called_once()

    def test_failed(self):
        self.exit_code = 1
        self.assertEqual(self.launch_next(self.implementation)["status"], "failed")
        self.assertEqual(self.loop()["status"], "failed")
        self.run_client.assert_called_once()

    def test_targeted_correction_and_resume(self):
        self.launch_next(self.implementation)
        self.record("verify", candidate="rev")
        self.assertEqual(self.loop(max_delegations=1, delegation=self.review)["reason"], "delegation limit")

        def fail(events):
            item = events[2]["item"]
            item["text"] = item["text"].replace('"passed"', '"failed"')
            return events

        self.edit = fail
        self.launch_next(self.review)
        correction = dict(criterion="label", edit="fix label")
        limited = self.record("execute", confirmation=self.confirm, correction=correction)
        self.assertEqual(limited["reason"], "delegation limit")
        self.assertEqual(limited["corrections"], 1)
        limits = dict(max_delegations=4)
        self.brief = self.loop(delegation=self.implementation, **limits)["preview"]["brief"]
        self.assertEqual(self.brief["correction"]["edit"], "fix label")
        response = self.response()
        response["candidate"] = response["checks"]["inspect"]["candidate"] = "rev2"
        response["issues"] = ["missing input"]
        self.override["structured_output"] = response
        self.launch_next(self.implementation, **limits)
        blocked = self.record("blocked", candidate="rev2", **limits)
        self.assertEqual(blocked["status"], "blocked")
        resolution = "lead supplied input"
        proposal = advance(self.path, resolution=resolution)
        advance(self.path, resolution=resolution, approve=proposal["proposal_id"])
        resumed = self.loop(delegation=self.implementation, **limits)
        self.assertEqual(resumed["preview"]["brief"]["corrections_left"], 1)
        self.assertEqual((resumed["delegations"], resumed["remaining_tokens"]), (3, 10))
        self.assertEqual(self.run_client.call_count, 3)

    def test_missing_evidence_is_not_a_candidate_confirmation_pause(self):
        response = self.response()
        response["criterion_probes"]["label"] = []
        response["notes"]["lead"] = ["confirm label"]
        self.override["structured_output"] = response
        stopped = self.launch_next(self.implementation)
        self.assertEqual(stopped["reason"], "transition approval")
        self.assertEqual(stopped["proposal"]["blocker"]["cause"], "missing required evidence: label")
        self.assertEqual(self.loop(candidate="rev")["proposal"]["to"], "blocked")
        self.run_client.assert_called_once()

    def test_changed_response_cannot_be_approved(self):
        attempt = self.launch_next(self.implementation)
        approval = self.loop(candidate="rev")["proposal"]["proposal_id"]
        response = Path(attempt["evidence"]) / "response.json"
        response.write_text(json.dumps(self.response() | dict(evidence="changed")))
        stopped = self.loop(candidate="rev", approve=approval)
        self.assertIn("response differs", stopped["reason"])
        self.assertEqual(json.loads(self.path.read_bytes()), self.trace)

    def test_unreported_usage(self):
        self.override["usage"] = None
        stopped = self.launch_next(self.implementation)
        self.assertEqual(stopped["status"], "blocked")
        self.assertIsNone(stopped["remaining_tokens"])
        self.assertEqual(stopped, self.loop(candidate="rev"))
        self.run_client.assert_called_once()
