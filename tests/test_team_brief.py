"""Exercise portable delegation without starting a client."""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from toolkit.teams.brief import prepare_brief


class TeamBriefTests(unittest.TestCase):
    def setUp(self):
        self.options = dict(task="T1 label", workspace="/tmp/app", base="123abc",
                            probes=["run label tests"], skill="implement")
        self.common = {
            "slice": "label", "dependencies": {"label": []}, "completed": [],
            "gates": {}, "corrections_before": 0, "corrections_after": 0,
        }
        self.start = self.common | {
            "from": "intake", "to": "execute", "scope": "status.py",
            "authority": "local edits only", "criteria": ["plain text"],
        }
        self.review = self.common | {
            "from": "execute", "to": "verify", "candidate": "abc123",
            "criteria": ["plain text"], "changed_paths": ["status.py"],
            "checks": ["private verdict"], "notes": "private discussion",
        }

    def brief(self, trace, **options):
        return prepare_brief(trace, **(self.options | options))

    def test_explicit_skill_and_requested_settings(self):
        brief = self.brief([self.start], model="example", reasoning_effort="low",
                           remaining_tokens=500)
        self.assertEqual(brief["role"], "implementer")
        self.assertEqual(brief["settings"], {"model": "example", "reasoning_effort": "low"})
        self.assertEqual(brief["remaining_tokens"], 500)
        self.assertEqual(brief["corrections_left"], 2)
        self.assertTrue((ROOT / brief["skill_path"]).is_file())
        self.assertTrue((ROOT / brief["role_brief"]).is_file())

    def test_review_whitelists_inputs(self):
        trace = [self.start, self.review]
        for skill in ("test-code", "review-code"):
            brief = self.brief(trace, skill=skill)
            self.assertEqual(brief["role"], "verifier")
            self.assertEqual(brief["candidate"], "abc123")
            self.assertEqual(brief["scope"], "status.py")
            self.assertIn("read-only", brief["boundary"])
            self.assertNotIn("private", json.dumps(brief))
            self.assertNotIn("authority", brief)
        with self.assertRaisesRegex(ValueError, "verifier"):
            self.brief(trace)

    def test_no_delegation_for_blocked_invalid_or_exhausted_input(self):
        for trace, options, reason in (
            ([], {}, "transition array"),
            ([self.start | {"to": "plan"}], {}, "retain with lead"),
            ([self.start | {"completed": [], "dependencies": {"label": ["api"], "api": []}}],
             {}, "incomplete prerequisite"),
            ([self.start], {"skill": "review-code"}, "implementer"),
            ([self.start], {"remaining_tokens": 0}, "remaining_tokens"),
            ([self.start], {"probes": []}, "probe"),
            ([self.start, self.review | {"corrections_before": 1, "corrections_after": 1}],
             {"skill": "test-code"}, "count changed"),
        ):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                self.brief(trace, **options)

    def test_targeted_correction_survives_pause_and_stays_out_of_review(self):
        fix = self.common | {
            "from": "verify", "to": "execute", "candidate": "abc123",
            "criteria": ["plain text"], "corrections_after": 1,
            "correction": {"criterion": "plain text", "edit": "restore newline"},
            "observations": {"plain text": {"candidate": "abc123", "outcome": "failed",
                                            "probe": "missing newline"}},
        }
        pause = self.common | {
            "from": "execute", "to": "blocked", "corrections_before": 1, "corrections_after": 1,
            "blocker": {"action": "edit", "cause": "paused", "resume_state": "execute"},
        }
        resume = pause | {"from": "blocked", "to": "execute", "resolution": "resumed"}
        trace = [self.start, self.review, fix, pause]
        with self.assertRaisesRegex(ValueError, "retain with lead"):
            self.brief(trace)
        trace.append(resume)
        brief = self.brief(trace)
        self.assertEqual(brief["corrections_left"], 1)
        self.assertEqual(brief["correction"]["failure"]["probe"], "missing newline")
        trace.append(self.review | {"candidate": "def456", "corrections_before": 1,
                                    "corrections_after": 1})
        self.assertNotIn("newline", json.dumps(self.brief(trace, skill="review-code")))
