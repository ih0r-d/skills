"""Native fixture generation is separate from the read-only Promptfoo provider."""

import argparse
import json
from pathlib import Path
import shutil
import tempfile
from unittest.mock import patch

from test_team_execution import MultiClientFixture
from toolkit.evaluation import replay
from toolkit.teams.handoff import ingest, proposal


class ReplayTests(MultiClientFixture):
    def response(self):
        response = super().response()
        if "review_id" in response:
            response["observations"]["label"]["result"] = "app.py exposes the label argument on rev"
        return response

    def fixture(self, outcome="passed", client="codex"):
        self.record_implementation()
        self.exit_code = 1 if outcome == "failed" else 0
        result = self.launch(client=client)
        self.attempt = Path(result["evidence"])
        if outcome == "passed":
            response = json.loads((self.attempt / "response.json").read_bytes())
            confirmation = dict(session=result["session"], isolation="fresh-session",
                                source="synthetic session", read_only_source="synthetic controls")
            row = ingest(self.trace, self.brief, response, confirmation=confirmation)
            self.path.write_text(json.dumps([*self.trace, proposal(self.trace, row)]))
        return result

    def test_read_only_replay(self):
        self.fixture()
        before = replay.digest(self.path)
        with self.assertRaisesRegex(ValueError, "digest"):
            replay.replay(self.path, "0" * 64)
        with patch("toolkit.teams.handoff.advance", side_effect=AssertionError):
            result = replay.replay(self.path, before)
        self.assertEqual(self.run_client.call_count, 2)
        self.assertEqual(replay.digest(self.path), before)
        evidence = result["metadata"]
        self.assertEqual(evidence["verdict"], "passed")
        self.assertEqual(evidence["proposal"]["to"], "blocked")
        self.assertEqual(evidence["decision"]["to"], "complete")
        self.assertEqual(evidence["usage"]["total_tokens"], 40)
        self.assertEqual(evidence["trace_tokens"], 65)
        self.assertNotIn("tokenUsage", result)
        self.assertNotIn("workspace", result["output"])

    def check_previous_schema(self, client):
        self.fixture(client=client)
        path = self.attempt / ("request.json" if client == "claude" else "response-schema.json")
        data = json.loads(path.read_bytes())
        if client == "claude":
            command = data["command"]
            index = command.index("--json-schema") + 1
            schema = json.loads(command[index])
        else:
            schema = data
        probe = schema["properties"]["observations"]["properties"]["label"]["properties"]["probe"]
        for value in ("inspect", "modified"):
            probe["enum"] = [value]
            if client == "claude":
                command[index] = json.dumps(schema)
            path.write_text(json.dumps(data))
            if value == "inspect":
                self.assertEqual(replay.replay(self.path)["metadata"]["verdict"], "passed")
            else:
                with self.assertRaisesRegex(ValueError, "mismatch"):
                    replay.replay(self.path)

    def test_previous_codex_schema(self):
        self.check_previous_schema("codex")

    def test_previous_claude_schema(self):
        self.check_previous_schema("claude")

    def test_claude_cache_accounting(self):
        self.fixture(client="claude")
        evidence = replay.replay(self.path)["metadata"]
        self.assertEqual(evidence["verdict"], "passed")
        self.assertEqual(evidence["usage"]["total_tokens"], 25)
        self.assertEqual(evidence["usage"]["cache_creation_input_tokens"], 3)
        self.assertEqual(evidence["trace_tokens"], 50)

    def test_failed_execution_charges_usage_without_response(self):
        self.fixture("failed")
        evidence = replay.replay(self.path)["metadata"]
        self.assertEqual(evidence["verdict"], "failed")
        self.assertEqual(evidence["usage"]["total_tokens"], 40)
        self.assertIsNone(evidence["proposal"])

    def test_unconfirmed_review_cannot_pass_model_mode(self):
        self.fixture("blocked")
        result = replay.call_api("", {"config": {"mode": "model", "trace": str(self.path)}}, {})
        self.assertEqual(result["metadata"]["verdict"], "blocked")
        self.assertIn("error", result)

    def test_missing_usage_stays_blocked(self):
        # Keep the implementer counters intact and omit only verifier usage.
        self.usage = None
        self.fixture()
        result = replay.replay(self.path)["metadata"]
        self.assertEqual(result["verdict"], "blocked")
        self.assertEqual(result["usage"]["status"], "unavailable")
        self.assertIsNone(result["trace_tokens"])

    def test_reject_modified_evidence(self):
        self.fixture()
        for filename, keys, value in (
            ("request.json", ["brief", "candidate"], "other"),
            ("request.json", ["command", 0], "other"),
            ("response.json", ["observations", "label", "result"], "different"),
            ("result.json", ["status"], "passed"),
            ("result.json", ["usage", "input_tokens"], 29),
            ("result.json", ["remaining_after"], 42),
            ("result.json", ["proposal", "to"], "complete"),
            ("trace.json", [-1, "confirmation", "session"], "other"),
        ):
            with self.subTest(keys=keys):
                path = self.path if filename == "trace.json" else self.attempt / filename
                original = path.read_bytes()
                data = target = json.loads(original)
                for key in keys[:-1]:
                    target = target[key]
                target[keys[-1]] = value
                path.write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    replay.replay(self.path)
                path.write_bytes(original)
        events = self.attempt / "events.jsonl"
        events.write_bytes(events.read_bytes().replace(b"app.py exposes", b"app.py lacks"))
        with self.assertRaisesRegex(ValueError, "native events"):
            replay.replay(self.path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("outcome", choices=("passed", "failed", "blocked"), default="passed", nargs="?")
    parser.add_argument("client", choices=("codex", "claude"), default="codex", nargs="?")
    args = parser.parse_args()
    case = ReplayTests()
    case.setUp()
    try:
        case.fixture(args.outcome, args.client)
        root = Path(tempfile.mkdtemp(prefix="fake-native-"))
        shutil.copytree(case.path.parent, root, dirs_exist_ok=True)
        print(root / case.path.name)
    finally:
        case.doCleanups()
