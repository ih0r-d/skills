"""Exercise the optional Python hooks without Node, Promptfoo or clients."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from toolkit.evaluation import fixtures


def assertion(case, output):
    return fixtures.get_assert(output, {"vars": {"scenario": case}})


class PromptfooTests(unittest.TestCase):
    def test_skill_preserves_verified_archive_and_restores_isolation(self):
        isolated = fixtures.eval_grade.isolated_run
        with tempfile.TemporaryDirectory() as directory, patch.object(
            fixtures.eval_pilot, "temporary_parent", return_value=Path(directory).resolve()
        ):
            result = fixtures.call_api(fixtures.SKILL, {}, {})
            self.assertIs(fixtures.eval_grade.isolated_run, isolated)
            archive = Path(result["metadata"]["archive"])
            fixtures.eval_grade.verify(archive)
            report = json.loads((archive / "data/result.json").read_bytes())
            self.assertEqual(report["status"], result["output"])
            self.assertTrue(assertion(fixtures.SKILL, result["output"])["pass"])
            self.assertEqual(report["metrics"]["acceptance"]["passed"], 6)
            self.assertEqual(report["filesystem"]["changed"], ["cli.py"])
            self.assertIsNone(report["process_compliance"])
            self.assertNotIn("tokenUsage", result)

    def test_reject_unknown_source_before_running_probes(self):
        with tempfile.TemporaryDirectory() as directory, patch("subprocess.run") as run:
            path = Path(directory)
            (path / "cli.py").write_text("print('ready')")
            with self.assertRaisesRegex(ValueError, "Unexpected fixture source"):
                fixtures.fixture_probe(None, path, ["python3", "-I", "-B", "cli.py"])
            run.assert_not_called()

    def test_verifier_needs_independent_confirmation(self):
        result = fixtures.call_api(fixtures.VERIFIER, {}, {})
        evidence = result["metadata"]
        self.assertTrue(assertion(fixtures.VERIFIER, result["output"])["pass"])
        self.assertEqual(evidence["trace"][-1]["to"], "verify")
        self.assertEqual(evidence["proposal"]["to"], "complete")
        self.assertNotIn("private verdict", json.dumps(evidence["brief"]))
        row = fixtures.team_handoff.ingest(evidence["trace"], evidence["brief"], evidence["response"])
        self.assertEqual(row["to"], "blocked")
        self.assertFalse(assertion(fixtures.VERIFIER, row["to"])["pass"])

    def test_no_fallback_or_cross_case_pass(self):
        with self.assertRaises(ValueError):
            fixtures.call_api("codex", {}, {})
        for status in ("blocked", "failed", "interrupted", "complete"):
            self.assertEqual(assertion(fixtures.SKILL, status)["score"], 0)
        self.assertFalse(assertion(fixtures.VERIFIER, "passed")["pass"])
