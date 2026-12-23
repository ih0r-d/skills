"""Exercise a single delegation with a synthetic Codex JSONL stream only."""

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from toolkit.teams.brief import prepare_brief
from toolkit.teams.codex import execute
from toolkit.teams.handoff import advance


class DelegationFixture(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name).resolve()
        self.workspace = root / "app ; echo hello"
        self.workspace.mkdir()
        self.path = root / "trace.json"
        self.trace = [{"from": "intake", "to": "execute", "slice": "label", "scope": "app.py",
                       "criteria": ["label"], "dependencies": {"label": []}, "completed": [],
                       "gates": {}, "corrections_before": 0, "corrections_after": 0,
                       "authority": "T1 local edits"}]
        self.path.write_text(json.dumps(self.trace))
        self.options = dict(task="T1", workspace=str(self.workspace), base="base", skill="implement",
                            model="example", reasoning_effort="low", probes=["inspect"], remaining_tokens=100)
        self.brief = prepare_brief(self.trace, **self.options)
        self.usage = dict(input_tokens=30, cached_input_tokens=20, output_tokens=10, reasoning_output_tokens=5)
        self.session = "session-1"
        self.exit_code = 0
        self.interrupt = None
        self.edit = lambda events: events
        fake = patch("toolkit.teams.execution.subprocess.run", side_effect=self.client)
        self.run_client = fake.start()
        self.addCleanup(fake.stop)

    def response(self):
        response = copy.deepcopy(self.brief["response"])
        if "review_id" in response:
            response.update(context="fresh", prior_verdict_visible=False, read_only=True)
            response["observations"]["label"].update(outcome="passed", probe="inspect", result="present")
        else:
            response.update(candidate="rev", changed_paths=["app.py"], evidence="added label")
            response["criterion_probes"]["label"] = ["inspect"]
            response["checks"]["inspect"].update(candidate="rev", outcome="passed", result="present")
        return response

    def client(self, command, **kwargs):
        response = self.response()
        events = [{"type": "thread.started", "thread_id": self.session}, {"type": "turn.started"},
                  {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(response)}},
                  {"type": "turn.completed", "usage": self.usage}]
        for item in self.edit(events):
            kwargs["stdout"].write((json.dumps(item) + "\n").encode())
        kwargs["stderr"].write(b"synthetic log")
        if self.interrupt:
            raise self.interrupt
        return subprocess.CompletedProcess(command, self.exit_code)

    def launch(self, **overrides):
        write = self.brief["role"] == "implementer"
        identifier = self.brief["response"]["execution_id" if write else "review_id"]
        options = {"authorize": identifier, "write": write} | overrides
        return execute(self.path, self.brief, **options)

    def record_implementation(self):
        report = self.launch()
        saved = Path(report["evidence"]) / "response.json"
        inputs = dict(brief=self.brief, response=json.loads(saved.read_bytes()), candidate="rev")
        proposal = advance(self.path, **inputs)
        advance(self.path, **inputs, approve=proposal["proposal_id"])
        self.trace = json.loads(self.path.read_bytes())
        self.options.update(skill="review-code", remaining_tokens=60)
        self.brief = prepare_brief(self.trace, **self.options)
        return report


class CodexDelegationTests(DelegationFixture):
    def test_command_and_lead_boundary(self):
        before = self.path.read_bytes()
        report = self.launch()
        self.assertEqual(report["status"], "completed")
        self.assertEqual(report["proposal"]["to"], "blocked")
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(report["usage"]["total_tokens"], 40)
        self.assertEqual(report["remaining_after"], 60)
        self.assertEqual(report["usage"]["status"], "reported")
        args, kwargs = self.run_client.call_args
        command = args[0]
        self.assertEqual(command[:2], ["codex", "exec"])
        self.assertEqual(command[command.index("--sandbox")+1], "workspace-write")
        self.assertEqual(command[command.index("--cd")+1], str(self.workspace))
        self.assertEqual(kwargs["cwd"], self.workspace)
        self.assertFalse(kwargs.get("shell"))
        self.assertIn('--model=example', command)
        self.assertIn('model_reasoning_effort="low"', command)
        self.assertIn('approval_policy="never"', command)
        self.assertIn("features.multi_agent=false", command)
        self.assertIn(b"$implement", kwargs["input"])
        self.assertIn(b"agents/implementer/ROLE.md", kwargs["input"])

    def test_authorization_and_budget_before_launch(self):
        for options in ({"authorize": None}, {"authorize": "other"}, {"write": False}, {"timeout": 0}):
            with self.assertRaises(ValueError):
                self.launch(**options)
        self.brief["scope"] = "other"
        with self.assertRaises(ValueError):
            self.launch()
        for change in ({"remaining_tokens": None}, {"workspace": str(self.path.parent)}):
            self.brief = prepare_brief(self.trace, **(self.options | change))
            with self.assertRaises(ValueError):
                self.launch()
        self.run_client.assert_not_called()

    def test_fresh_read_only_review_and_accounting(self):
        self.record_implementation()
        with self.assertRaises(ValueError):
            self.launch(write=True)
        self.session = "session-2"
        report = self.launch()
        args, kwargs = self.run_client.call_args
        command = args[0]
        self.assertIn("--ephemeral", command)
        self.assertNotIn("resume", command)
        self.assertNotIn("fork", command)
        self.assertIn("read-only", command)
        self.assertNotIn("workspace-write", command)
        self.assertIn(b"$review-code", kwargs["input"])
        self.assertNotIn(b"added label", kwargs["input"])
        self.assertEqual(report["proposal"]["review"]["session"], self.session)
        self.assertEqual(report["proposal"]["to"], "blocked")
        self.assertEqual(report["remaining_after"], 20)
        response = json.loads((Path(report["evidence"]) / "response.json").read_bytes())
        confirmation = dict(session=self.session, isolation="fresh-session",
                            source="lead session check", read_only_source="sandbox check")
        proposal = advance(self.path, brief=self.brief, response=response, confirmation=confirmation)
        self.assertEqual(proposal["to"], "complete")
        self.assertEqual(json.loads(self.path.read_bytes()), self.trace)

    def test_reused_thread_rejected(self):
        self.record_implementation()
        report = self.launch()
        self.assertIn("reused session", report["error"])
        self.assertNotIn("proposal", report)

    def test_budget_cannot_reset_or_overrun_again(self):
        self.usage = {"input_tokens": 90, "output_tokens": 15}
        report = self.record_implementation()
        self.assertEqual(report["remaining_after"], 0)
        self.assertEqual(report["usage"]["total_tokens"], 105)
        with self.assertRaisesRegex(ValueError, "budget exhausted"):
            self.launch()
        self.run_client.assert_called_once()

    def test_unavailable_usage_does_not_become_zero(self):
        self.usage = None
        report = self.record_implementation()
        self.assertEqual(report["usage"], {"status": "unavailable"})
        self.assertIsNone(report["remaining_after"])
        with self.assertRaisesRegex(ValueError, "unavailable usage"):
            self.launch()
        self.run_client.assert_called_once()

    def test_interruption_preserves_partial_events_and_prevents_relaunch(self):
        self.edit = lambda events: events[:2]
        self.interrupt = subprocess.TimeoutExpired("codex", 5)
        report = self.launch(timeout=5)
        self.assertEqual(report["status"], "interrupted")
        self.assertEqual(report["session"], self.session)
        run = Path(report["evidence"])
        self.assertIn("turn.started", (run / "events.jsonl").read_text())
        self.assertEqual((run / "stderr.log").read_bytes(), b"synthetic log")
        self.assertEqual(json.loads((run / "result.json").read_bytes()), report)
        self.brief = prepare_brief(self.trace, **(self.options | {"model": "other"}))
        with self.assertRaisesRegex(ValueError, "already reserved"):
            self.launch()
        self.run_client.assert_called_once()

    def test_estimates_are_not_reported_spend(self):
        self.usage["estimated"] = True
        report = self.launch()
        self.assertEqual(report["usage"], {"status": "estimated"})
        self.assertIsNone(report["remaining_after"])

    def test_verifier_cannot_report_file_edits(self):
        self.record_implementation()
        self.session = "session-2"
        self.edit = lambda events: events[:2] + [
            {"type": "item.completed", "item": {"type": "file_change"}}] + events[2:]
        report = self.launch()
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["remaining_after"], 20)
        self.assertNotIn("proposal", report)

    def test_missing_result_still_reserves_attempt(self):
        with patch("toolkit.teams.execution.save", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.launch()
        with self.assertRaisesRegex(ValueError, "reserved"):
            self.launch()
        self.run_client.assert_not_called()

    def test_nonzero_exit_keeps_reported_usage(self):
        self.exit_code = 1
        report = self.launch()
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["exit_code"], 1)
        self.assertEqual(report["remaining_after"], 60)
        self.assertNotIn("proposal", report)

    def test_invalid_streams_and_responses_cannot_advance(self):
        def bad_message(events, text):
            events[2]["item"]["text"] = text
            return events

        for n, change in enumerate((
            lambda events: events[:-1], lambda events: events + events,
            lambda events: bad_message(events, "not JSON"),
            lambda events: bad_message(events, '{"task":"T1","task":"T2"}'),
            lambda events: bad_message(events, "{}"),
            lambda events: bad_message(events, events[2]["item"]["text"].replace("app.py", "other.py")),
            lambda events: events[:-1] + [{"type": "turn.completed", "usage": {"input_tokens": -1}}],
        )):
            with self.subTest(n=n):
                self.path = self.path.with_name(f"trace-{n}")
                self.path.write_text(json.dumps(self.trace))
                self.edit = change
                report = self.launch()
                self.assertEqual(report["status"], "failed")
                self.assertNotIn("proposal", report)
                self.assertEqual(json.loads(self.path.read_bytes()), self.trace)
