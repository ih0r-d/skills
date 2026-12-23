"""One synthetic client invocation per delegation, including cross-client recovery."""

import io
import json
from pathlib import Path
import subprocess
import uuid
from unittest.mock import patch

from test_team_codex import DelegationFixture
from toolkit.teams.brief import prepare_brief, response_schema
from toolkit.teams.execution import execute, main
from toolkit.teams.handoff import advance


class MultiClientFixture(DelegationFixture):
    def setUp(self):
        super().setUp()
        self.options.update(model="claude-sonnet-4-6")
        self.brief = prepare_brief(self.trace, **self.options)
        self.native = dict(input_tokens=4, cache_read_input_tokens=13, cache_creation_input_tokens=3,
                           cache_creation={"ephemeral_5m_input_tokens": 3}, output_tokens=5)
        self.override = {}

    def client(self, command, **kwargs):
        if command[0] == "codex":
            return super().client(command, **kwargs)
        self.assertEqual(command[:2], ["claude", "-p"])
        result = dict(type="result", subtype="success", is_error=False,
                      session_id=command[command.index("--session-id") + 1], usage=self.native,
                      modelUsage={"sonnet": {"inputTokens": 4}}, num_turns=2,
                      structured_output=self.response(), permission_denials=[])
        result.update(self.override)
        kwargs["stdout"].write(json.dumps(result).encode())
        if self.interrupt:
            raise self.interrupt
        return subprocess.CompletedProcess(command, self.exit_code)

    def launch(self, **overrides):
        write = self.brief["role"] == "implementer"
        options = dict(client="claude", write=write,
                       authorize=self.brief["response"]["execution_id" if write else "review_id"])
        return execute(self.path, self.brief, **(options | overrides))


class ExecutionTests(MultiClientFixture):
    def prepare_quoted_review(self):
        self.options["probes"] = ["inspect", """python3 -B -c 'print("two words")' --flag"""]
        self.brief = prepare_brief(self.trace, **self.options)
        probe = response_schema(self.brief)["properties"]["observations"]["properties"]["label"]
        self.assertEqual(probe["properties"]["probe"], {"type": "string"})

    def test_cli_and_prior_codex_reservation(self):
        brief = self.path.with_name("brief.json")
        brief.write_text(json.dumps(self.brief))
        command = ["team_execution.py", "--client", "codex", "--trace", str(self.path),
                   "--brief", str(brief), "--authorize", self.brief["response"]["execution_id"],
                   "--allow-write"]
        output = io.StringIO()
        with patch("sys.argv", command), patch("sys.stdout", output):
            self.assertEqual(main(), 0)
        result = json.loads(output.getvalue())
        self.assertEqual(result["client"], "codex")
        self.assertEqual(Path(result["evidence"]).parent.name, "trace.json.codex-runs")
        with self.assertRaisesRegex(ValueError, "reserved"):
            self.launch()
        self.run_client.assert_called_once()

    def test_claude_permissions_and_lead_gate(self):
        with self.assertRaises(ValueError):
            self.launch(write=False)
        impl = self.record_implementation()
        (cmd,), kwargs = self.run_client.call_args
        self.assertEqual(kwargs["cwd"], self.workspace)
        self.assertFalse(kwargs.get("shell"))
        self.assertIn(b"/implement", kwargs["input"])
        self.assertEqual(cmd[cmd.index("--model")+1], self.options["model"])
        self.assertEqual(cmd[cmd.index("--effort")+1], "low")
        self.assertIn("Edit(./app.py)", cmd[cmd.index("--allowedTools")+1])
        self.assertEqual(impl["permission"], "workspace-write")
        self.assertEqual(impl["proposal"]["to"], "blocked")
        self.prepare_quoted_review()
        with self.assertRaises(ValueError):
            self.launch(write=True)
        review = self.launch(required=["json-schema"])
        (cmd,), kwargs = self.run_client.call_args
        self.assertEqual(cmd[cmd.index("--tools")+1], "Read,Grep,Glob")
        self.assertEqual(cmd[cmd.index("--permission-mode")+1], "dontAsk")
        for flag in ("--bare", "--restricted", "--no-session-persistence", "--strict-mcp-config", "mcp__*"):
            self.assertIn(flag, cmd)
        self.assertNotIn("--resume", cmd)
        self.assertEqual(str(uuid.UUID(review["session"])), review["session"])
        self.assertNotEqual(impl["session"], review["session"])
        self.assertIn(b"/review-code", kwargs["input"])
        self.assertNotIn(b"added label", kwargs["input"])
        schema = json.loads(cmd[cmd.index("--json-schema")+1])
        self.assertEqual(set(schema["required"]), set(self.brief["response"]))
        self.assertEqual(schema, response_schema(self.brief))
        observation = schema["properties"]["observations"]["properties"]["label"]
        self.assertEqual(observation["properties"]["outcome"]["enum"], ["passed", "failed", "blocked"])
        self.assertEqual(review["permission"], "read-only")
        self.assertEqual(review["proposal"]["to"], "blocked")
        response = json.loads((Path(review["evidence"]) / "response.json").read_bytes())
        confirmation = dict(session=review["session"], isolation="fresh-session",
                            source="synthetic session", read_only_source="synthetic controls")
        proposal = advance(self.path, brief=self.brief, response=response, confirmation=confirmation)
        self.assertEqual(proposal["to"], "complete")
        self.assertEqual(json.loads(self.path.read_bytes()), self.trace)

    def test_codex_verifier_schema_and_strict_pilot_failure(self):
        self.record_implementation()
        self.prepare_quoted_review()
        response = self.response()
        response["observations"]["label"]["outcome"] = "pass"

        def invalid_outcome(events):
            events[2]["item"]["text"] = json.dumps(response)
            return events

        self.edit = invalid_outcome
        report = self.launch(client="codex", required=["json-schema"])
        command = self.run_client.call_args.args[0]
        path = Path(command[command.index("--output-schema") + 1])
        self.assertEqual(path.parent, Path(report["evidence"]))
        self.assertEqual(json.loads(path.read_bytes()), response_schema(self.brief))
        self.assertEqual(report["status"], "failed")
        self.assertIn("invalid outcome", report["error"])
        self.assertNotIn("proposal", report)
        self.assertEqual((report["remaining_before"], report["remaining_after"]), (60, 20))
        self.assertEqual(json.loads(self.path.read_bytes()), self.trace)
        with self.assertRaisesRegex(ValueError, "reserved"):
            self.launch(client="codex")
        self.assertEqual(self.run_client.call_count, 2)

    def test_shared_budget_and_native_counters(self):
        report = self.record_implementation()
        self.assertEqual(report["client"], "claude")
        self.assertEqual(report["native_usage"], self.native)
        self.assertEqual(report["native_details"]["num_turns"], 2)
        self.assertEqual(report["usage"], dict(status="reported", input_tokens=20, cached_input_tokens=13,
                         uncached_input_tokens=4, cache_creation_input_tokens=3, output_tokens=5, total_tokens=25))
        self.assertEqual(report["remaining_after"], 75)
        self.options.update(model="example", remaining_tokens=76)
        self.brief = prepare_brief(self.trace, **self.options)
        with self.assertRaisesRegex(ValueError, "budget"):
            self.launch(client="codex")
        self.options.update(remaining_tokens=30)
        self.brief = prepare_brief(self.trace, **self.options)
        report = self.launch(client="codex", required=["sandbox"])
        self.assertEqual(report["client"], "codex")
        self.assertEqual(report["usage"]["uncached_input_tokens"], 10)
        self.assertEqual(report["native_usage"], self.usage)
        self.assertEqual(report["overrun_tokens"], 10)
        self.assertEqual(report["remaining_after"], 0)

    def test_no_fallback_or_silent_downgrade(self):
        for options in (dict(client="other"), dict(authorize=None), dict(required=["sandbox"]),
                        dict(required=["shell"]), dict(client="codex", required=["json-schema"]),
                        dict(required=["hard-token-limit"])):
            with self.assertRaises(ValueError):
                self.launch(**options)
        for settings in (dict(reasoning_effort="xhigh"), dict(model="haiku"), dict(model=None),
                         dict(model="--resume", reasoning_effort=None)):
            self.brief = prepare_brief(self.trace, **(self.options | settings))
            with self.assertRaisesRegex(ValueError, "unsupported Claude"):
                self.launch()
        self.trace[0]["scope"] = "src/**"
        self.path.write_text(json.dumps(self.trace))
        self.brief = prepare_brief(self.trace, **self.options)
        with self.assertRaisesRegex(ValueError, "edit scope"):
            self.launch()
        self.run_client.assert_not_called()

    def test_interrupt_blocks_other_client(self):
        self.interrupt = subprocess.TimeoutExpired("claude", 1)
        report = self.launch()
        self.assertEqual(report["status"], "interrupted")
        self.assertEqual(report["remaining_after"], 75)
        self.assertNotIn("proposal", report)
        with self.assertRaisesRegex(ValueError, "reserved"):
            self.launch(client="codex")
        self.run_client.assert_called_once()

    def test_malformed_or_denied(self):
        for i, override in enumerate((
            dict(subtype="error_max_turns"), dict(is_error=True), dict(session_id="other"),
            dict(permission_denials=[{"tool_name": "Bash"}]), dict(structured_output=None, result="{}"),
            dict(structured_output=self.response() | {"execution_id": "other"}),
            dict(usage=self.native | {"cache_read_input_tokens": -1}),
        )):
            with self.subTest(i=i):
                self.path = self.path.with_name(f"trace-{i}")
                self.path.write_text(json.dumps(self.trace))
                self.override = override
                report = self.launch()
                self.assertEqual(report["status"], "failed")
                self.assertNotIn("proposal", report)

    def test_partial_and_estimated_usage_block_later_launch(self):
        original, implementation = self.trace, self.brief
        for i, (usage, status) in enumerate(((None, "unavailable"), ({"input_tokens": 3}, "unavailable"),
                                              (self.native | {"estimated": True}, "estimated"))):
            with self.subTest(i=i):
                self.path = self.path.with_name(f"trace-{i}")
                self.trace = original
                self.path.write_text(json.dumps(original))
                self.brief = implementation
                self.override = dict(usage=usage)
                report = self.record_implementation()
                with self.assertRaisesRegex(ValueError, "unavailable usage"):
                    self.launch(client="codex")
                self.assertEqual(report["usage"], {"status": status})
                self.assertIsNone(report["remaining_after"])
