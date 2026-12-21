"""Exercise the verifier-to-lead boundary without running a client."""

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tooling"))

from team_brief import prepare_brief
from team_handoff import ingest


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.options = dict(skill="review-code", task="T1", workspace="/tmp/app", base="base",
                            probes=["inspect status.py"])
        self.confirm = dict(session="S2", isolation="fresh-session", source="launch/2",
                            read_only_source="permissions/2")
        self.fix = {"criterion": "label", "edit": "restore label"}
        common = {"slice": "status", "dependencies": {"status": []}, "completed": [],
                  "criteria": ["label", "JSON"], "gates": {},
                  "corrections_before": 0, "corrections_after": 0}
        self.review = common | {"from": "execute", "to": "verify", "candidate": "rev1",
                                "changed_paths": ["status.py"], "checks": ["private verdict"]}
        self.trace = [common | {"from": "intake", "to": "execute", "scope": "status.py",
                                "authority": "local edits"}, self.review]

    def review_result(self, outcome="passed"):
        brief = prepare_brief(self.trace, **self.options)
        response = copy.deepcopy(brief["response"])
        response.update(session="S2", context="fresh", prior_verdict_visible=False, read_only=True)
        response["observations"]["label"].update(outcome=outcome, probe="inspect status.py",
                                                 result="label present" if outcome == "passed" else "missing")
        response["observations"]["JSON"].update(outcome="passed", probe="inspect status.py",
                                                result="unchanged")
        return brief, response

    def test_all_criteria_pass(self):
        brief, response = self.review_result()
        row = ingest(self.trace, brief, response, confirmation=self.confirm)
        self.assertEqual(row["to"], "complete")
        self.assertEqual(row["observations"]["label"], {
            "candidate": "rev1", "outcome": "passed", "probe": "inspect status.py → label present"})
        self.assertEqual(row["confirmation"], self.confirm)
        self.assertNotIn("private verdict", json.dumps(row))
        with self.assertRaises(ValueError):
            ingest([*self.trace, row], brief, response, confirmation=self.confirm)

    def test_independence_requires_both_sources(self):
        brief, response = self.review_result("failed")
        for changes, confirmation in (
            ({}, None), ({}, self.confirm | {"session": "S1"}),
            ({}, self.confirm | {"isolation": "separate-thread"}),
            ({"context": "inherited"}, self.confirm), ({"context": "unknown"}, self.confirm),
            ({"prior_verdict_visible": True}, self.confirm), ({"read_only": False}, self.confirm),
        ):
            with self.subTest(changes=changes, confirmation=confirmation):
                row = ingest(self.trace, brief, response | changes, confirmation=confirmation,
                             correction=self.fix)
                self.assertEqual(row["to"], "blocked")
                self.assertEqual(row["corrections_after"], 0)
                self.assertNotIn("correction", row)
        with self.assertRaises(ValueError):
            ingest(self.trace, brief, response, confirmation=self.confirm | {"source": " "})

    def test_reject_stale_malformed_or_overreaching_responses(self):
        brief, response = self.review_result()
        observations = response["observations"]
        for key, value in (("candidate", "old"), ("workspace", "/tmp/other"), ("slice", "other"),
                           ("task", "T2"), ("review_id", "old"), ("context", "independent"),
                           ("read_only", 1), ("prior_verdict_visible", "false"), ("session", ""),
                           ("correction", self.fix), ("observations", {"label": observations["label"]})):
            with self.subTest(key=key), self.assertRaises(ValueError):
                ingest(self.trace, brief, response | {key: value}, confirmation=self.confirm)
        for change in ({"probe": "edit"}, {"result": " "}, {"outcome": "ok"}, {"candidate": "old"}):
            changed = observations | {"label": observations["label"] | change}
            with self.subTest(change=change), self.assertRaises(ValueError):
                ingest(self.trace, brief, response | {"observations": changed}, confirmation=self.confirm)
        with self.assertRaises(ValueError):
            ingest(self.trace, brief | {"boundary": "write"}, response, confirmation=self.confirm)
        with self.assertRaises(ValueError):
            ingest(self.trace, brief, {k: v for k, v in response.items() if k != "context"})

    def test_failed_criterion_needs_lead_edit_and_blocked_evidence_stops(self):
        brief, response = self.review_result("failed")
        self.assertEqual(ingest(self.trace, brief, response, confirmation=self.confirm)["to"], "blocked")
        with self.assertRaisesRegex(ValueError, "missing failed evidence"):
            ingest(self.trace, brief, response, confirmation=self.confirm,
                   correction=self.fix | {"criterion": "JSON"})
        response["observations"]["JSON"]["outcome"] = "blocked"
        row = ingest(self.trace, brief, response, confirmation=self.confirm, correction=self.fix)
        self.assertEqual(row["to"], "blocked")

    def test_pause_rejects_replay_and_preserves_limit(self):
        for count in (1, 2):
            brief, response = self.review_result("failed")
            fix = ingest(self.trace, brief, response, confirmation=self.confirm, correction=self.fix)
            self.assertEqual(fix["to"], "execute")
            self.assertEqual(fix["corrections_after"], count)
            self.trace.append(fix)
            self.trace.append(self.review | {"candidate": f"rev{count+1}",
                                             "corrections_before": count, "corrections_after": count})
            brief, response = self.review_result("blocked")
            pause = ingest(self.trace, brief, response, confirmation=self.confirm)
            self.assertEqual(pause["corrections_after"], count)
            self.trace.append(pause)
            self.trace.append(self.trace[-2] | {"from": "blocked", "blocker": pause["blocker"],
                                                "resolution": "probe available"})
            current, _ = self.review_result()
            for saved in (brief, current):
                with self.assertRaises(ValueError):
                    ingest(self.trace, saved, response, confirmation=self.confirm)
        stop = ingest(self.trace, *self.review_result("failed"), confirmation=self.confirm, correction=self.fix)
        self.assertEqual(stop["blocker"]["cause"], "correction budget exhausted")
        self.assertEqual(stop["corrections_after"], 2)
        self.assertEqual(ingest(self.trace, *self.review_result(), confirmation=self.confirm)["to"], "complete")

    def test_cli_rejects_duplicate_keys(self):
        brief, response = self.review_result()
        with tempfile.TemporaryDirectory() as directory:
            trace_file, brief_file = (Path(directory) / name for name in ("trace", "brief"))
            trace_file.write_text(json.dumps(self.trace), encoding="utf-8")
            brief_file.write_text(json.dumps(brief), encoding="utf-8")
            command = [sys.executable, "-B", ROOT / "tooling/team_handoff.py", "--trace", trace_file,
                       "--brief", brief_file, "--confirm", *self.confirm.values()]
            valid = subprocess.run(command, input=json.dumps(response), capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(valid.stdout)["to"], "complete")
            invalid = subprocess.run(command, input='{"context":"fresh","context":"unknown"}',
                                     capture_output=True, text=True)
            self.assertIn("duplicate JSON key", invalid.stderr)
            self.assertFalse(invalid.stdout)
