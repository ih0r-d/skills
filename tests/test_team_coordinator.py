"""Offline coordinator example and fail-closed execution checks."""

import json
from pathlib import Path
import subprocess

from test_team_execution import MultiClientFixture
from team_coordinator import step
from team_handoff import advance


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
