"""Exercise the delegate-to-lead boundary without running a client."""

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

from toolkit.teams.brief import attempt_id, prepare_brief, response_schema
from toolkit.teams.handoff import advance, check_brief, ingest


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

    def execution(self, revision="rev1"):
        brief = prepare_brief(self.trace, **(self.options | {"skill": "implement", "probes": ["unit"]}))
        response = copy.deepcopy(brief["response"])
        response.update(candidate=revision, changed_paths=["status.py"], evidence="private diff")
        response["criterion_probes"] = {key: ["unit"] for key in brief["criteria"]}
        response["checks"]["unit"].update(candidate=revision, outcome="passed", result="private test")
        return brief, response

    def test_only_verifier_can_complete(self):
        self.trace.pop()
        brief, response = self.execution()
        row = ingest(self.trace, brief, response, candidate="rev1")
        self.assertEqual(row["to"], "verify")
        self.assertEqual(row["checks"], ["unit [passed] private test"])
        self.assertEqual(row["implementation"]["evidence"], "private diff")
        self.assertNotIn("observations", row)
        self.trace.append(row)
        review, report = self.review_result()
        self.assertNotIn("private", json.dumps(review))
        self.assertNotIn("authority", review)
        self.assertEqual(review["changed_paths"], ["status.py"])
        self.assertEqual(ingest(self.trace, review, report)["to"], "blocked")
        self.assertEqual(ingest(self.trace, review, report, confirmation=self.confirm)["to"], "complete")
        for key in ("task", "workspace", "base"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                prepare_brief(self.trace, **(self.options | {key: "other"}))

    def test_reject_changed_assignment_or_implementer_verdict(self):
        self.trace.pop()
        brief, response = self.execution()
        for key, value in (("task", "other"), ("workspace", "other"), ("slice", "other"),
                           ("base", "old"), ("authority", "push"), ("execution_id", "other"),
                           ("observations", {}), ("to", "complete"), ("evidence", " "),
                           ("issues", "none"), ("checks", {}), ("candidate", "base")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                ingest(self.trace, brief, response | {key: value}, candidate="rev1")
        with self.assertRaisesRegex(ValueError, "confirmation"):
            ingest(self.trace, brief, response, candidate="other")
        with self.assertRaises(ValueError):
            ingest(self.trace, brief, response, candidate="rev1", confirmation=self.confirm)
        with self.assertRaises(ValueError):
            ingest([self.trace[0] | {"authority": "changed"}], brief, response, candidate="rev1")

    def test_execution_paths_and_checks(self):
        self.trace.pop()
        self.trace[0]["scope"] = "status.py\nsrc/text.py"
        brief, response = self.execution()
        paths = ["status.py", "src/text.py"]
        row = ingest(self.trace, brief, response | {"changed_paths": paths}, candidate="rev1")
        self.assertEqual(row["changed_paths"], paths)
        for invalid in ([], paths * 2, ["status.py", "other.py"], ["../status.py"], ["/status.py"]):
            with self.subTest(paths=invalid), self.assertRaises(ValueError):
                ingest(self.trace, brief, response | {"changed_paths": invalid}, candidate="rev1")
        for change in ({"result": ""}, {"candidate": "old"}, {"outcome": "ok"}):
            checks = {"unit": response["checks"]["unit"] | change}
            with self.subTest(change=change), self.assertRaises(ValueError):
                ingest(self.trace, brief, response | {"checks": checks}, candidate="rev1")
        with self.assertRaises(ValueError):
            ingest(self.trace, brief, response | {"checks": {"other": response["checks"]["unit"]}},
                   candidate="rev1")

    def test_incomplete_execution_blocks_without_consuming_budget(self):
        self.trace.pop()
        brief, response = self.execution()
        self.assertEqual(ingest(self.trace, brief, response)["to"], "blocked")
        issues = ["needs approval"]
        row = ingest(self.trace, brief, response | {"issues": issues}, candidate="rev1")
        self.assertEqual(row["implementation"]["issues"], issues)
        self.assertEqual(row["to"], "blocked")
        for outcome in ("failed", "blocked"):
            response["checks"]["unit"]["outcome"] = outcome
            row = ingest(self.trace, brief, response, candidate="rev1")
            self.assertEqual(row["to"], "blocked")
            self.assertEqual(row["corrections_after"], 0)

    def test_notes_preserve_confirmation_and_independent_review(self):
        self.trace.pop()
        brief, response = self.execution()
        notes = dict(limitations=["private optional platform untested"],
                     lead=["private base and isolation confirmation"],
                     verifier=["private independent check"])
        response["notes"] = notes
        pending = ingest(self.trace, brief, response)
        self.assertEqual(pending["blocker"]["cause"], "candidate confirmation required")
        row = ingest(self.trace, brief, response, candidate="rev1")
        self.assertEqual(row["to"], "verify")
        self.assertEqual(row["implementation"]["notes"], notes)
        self.trace.append(row)
        review, report = self.review_result()
        self.assertNotIn("private", json.dumps(review))
        self.assertEqual(ingest(self.trace, review, report)["to"], "blocked")

    def test_notes_cannot_waive_defects_or_missing_acceptance_evidence(self):
        self.trace.pop()
        brief, response = self.execution()
        response["notes"]["limitations"] = ["unit is optional"]
        for change, cause in (
            ({"issues": ["JSON output is invalid"]}, "unresolved implementation issues"),
            ({"criterion_probes": {"label": ["unit"], "JSON": []}}, "missing required evidence: JSON"),
            ({"checks": {"unit": response["checks"]["unit"] | {"outcome": "failed"}}}, "checks did not pass"),
            ({"checks": {"unit": response["checks"]["unit"] | {"outcome": "blocked"}}}, "checks did not pass"),
        ):
            with self.subTest(change=change):
                row = ingest(self.trace, brief, response | change, candidate="rev1")
                self.assertEqual(row["to"], "blocked")
                self.assertIn(cause, row["blocker"]["cause"])

    def test_reject_malformed_classification_and_evidence_links(self):
        self.trace.pop()
        brief, response = self.execution()
        for change in ({"issues": [{"blocking": False, "text": "broken"}]},
                       {"notes": response["notes"] | {"waived": []}},
                       {"notes": response["notes"] | {"lead": "approved"}},
                       {"notes": response["notes"] | {"limitations": [" "]}},
                       {"criterion_probes": {"label": ["unit"]}},
                       {"criterion_probes": {"label": ["unit"], "JSON": ["invented"]}},
                       {"checks": {}}, {"evidence": ""}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                ingest(self.trace, brief, response | change, candidate="rev1")
        del response["notes"], response["criterion_probes"]
        with self.assertRaises(ValueError):
            ingest(self.trace, brief, response, candidate="rev1")

    def test_legacy_matches_pilot_issues_stay_blocking(self):
        # Synthetic pre-change assignment. Never load or edit the live pilot.
        self.trace.pop()
        self.trace[0].update(scope="after.py", criteria=["filter before limiting and handle nonpositive limits"])
        probe = "python3 -B -m unittest -v test_first_matches.FirstMatchesTests.test_limits_matching_items_at_the_start"
        brief = prepare_brief(self.trace, **(self.options | dict(skill="implement", probes=[probe])))
        template = brief.pop("response")
        brief["handoff"] = ("Fill response with candidate, changed paths, evidence and issues. "
                            "For each probe report passed, failed or blocked and the observed result.")
        del template["notes"], template["criterion_probes"]
        template["execution_id"] = attempt_id(self.trace, brief)
        brief["response"] = template
        issues = [
            "The authorized test does not exercise nonpositive limits or leading nonmatches. "
            "Those cases were verified by source inspection only.",
            "Workspace isolation and base revision were not independently verified within the authorized commands.",
        ]
        response = template | dict(candidate="blob", changed_paths=["after.py"], issues=issues,
                                   evidence="Inspected prefix filtering and nonpositive guard.",
                                   checks={probe: dict(candidate="blob", outcome="passed", result="Ran 1 test. OK")})
        row = ingest(self.trace, brief, response, candidate="blob")
        self.assertEqual(row["to"], "blocked")
        self.assertEqual(row["implementation"]["issues"], issues)
        self.assertNotIn("notes", row["implementation"])
        with self.assertRaises(ValueError):
            ingest(self.trace, brief, response | {"notes": {}}, candidate="blob")
        with self.assertRaises(ValueError):
            check_brief(self.trace, brief)

    def test_interrupted_correction_requires_new_attempt_and_revision(self):
        fix = ingest(self.trace, *self.review_result("failed"), confirmation=self.confirm, correction=self.fix)
        self.trace.append(fix)
        brief, response = self.execution("rev2")
        interrupted = response | {"candidate": None, "changed_paths": [], "issues": ["paused"],
                                  "evidence": "no edits yet", "checks": {"unit": {
                                      "candidate": None, "outcome": "blocked", "result": "paused"}}}
        pause = ingest(self.trace, brief, interrupted)
        self.assertEqual(pause["blocker"]["resume_state"], "execute")
        self.assertEqual(pause["corrections_after"], 1)
        self.trace.append(pause)
        with self.assertRaises(ValueError):
            ingest(self.trace, brief, response, candidate="rev2")
        self.trace.append(pause | {"from": "blocked", "to": "execute", "resolution": "resumed"})
        fresh, result = self.execution("rev2")
        self.assertEqual(fresh["correction"]["edit"], self.fix["edit"])
        for saved in (brief, fresh):
            with self.assertRaises(ValueError):
                ingest(self.trace, saved, response, candidate="rev2")
        with self.assertRaisesRegex(ValueError, "new candidate"):
            ingest(self.trace, *self.execution("rev1"), candidate="rev1")
        row = ingest(self.trace, fresh, result, candidate="rev2")
        self.assertEqual(row["to"], "verify")
        self.assertEqual(row["corrections_after"], 1)

    def review_result(self, outcome="passed"):
        brief = prepare_brief(self.trace, **self.options)
        response = copy.deepcopy(brief["response"])
        response.update(session="S2", context="fresh", prior_verdict_visible=False, read_only=True)
        response["observations"]["label"].update(outcome=outcome, probe="inspect status.py",
                                                 result="label present" if outcome == "passed" else "missing")
        response["observations"]["JSON"].update(outcome="passed", probe="inspect status.py",
                                                result="unchanged")
        return brief, response

    def test_verifier_template_schema_and_exact_outcomes(self):
        brief, response = self.review_result()
        schema = response_schema(brief)
        fields = schema["properties"]
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(set(schema["required"]), set(response))
        self.assertEqual(fields["context"]["enum"], ["fresh", "inherited", "unknown"])
        self.assertEqual(fields["session"]["type"], ["string", "null"])
        for key in ("read_only", "prior_verdict_visible"):
            self.assertEqual(fields[key]["type"], "boolean")
        outcomes = ["passed", "failed", "blocked"]
        self.assertIn(", ".join(outcomes), brief["handoff"])
        for criterion in brief["criteria"]:
            item = fields["observations"]["properties"][criterion]
            self.assertEqual(set(item["required"]), {"candidate", "outcome", "probe", "result"})
            self.assertFalse(item["additionalProperties"])
            self.assertEqual(item["properties"]["probe"], {"type": "string"})
            self.assertEqual(item["properties"]["outcome"]["enum"], outcomes)
            placeholder = brief["response"]["observations"][criterion]["outcome"]
            self.assertEqual(placeholder.split(" | "), outcomes)
        for outcome, target in (("passed", "complete"), ("failed", "execute"), ("blocked", "blocked")):
            with self.subTest(outcome=outcome):
                row = ingest(self.trace, *self.review_result(outcome), confirmation=self.confirm,
                             correction=self.fix if outcome == "failed" else None)
                self.assertEqual(row["to"], target)
        for invalid in ("pass", "Passed", "passed ", placeholder, None):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "invalid outcome"):
                ingest(self.trace, *self.review_result(invalid), confirmation=self.confirm)

    def test_exact_quoted_probe_and_required_fields(self):
        command = """python3 -B -c 'print("two words")' --flag"""
        self.options["probes"].append(command)
        brief, response = self.review_result()
        observation = response["observations"]["JSON"]
        observation["probe"] = command
        self.assertEqual(ingest(self.trace, brief, response, confirmation=self.confirm)["to"], "complete")
        for changed in (command + " ", command.replace("--flag", "--other"), "unlisted"):
            observation["probe"] = changed
            with self.subTest(probe=changed), self.assertRaisesRegex(ValueError, "unauthorized probe"):
                ingest(self.trace, brief, response, confirmation=self.confirm)
        observation["probe"] = command
        for key in tuple(observation):
            value = observation.pop(key)
            with self.subTest(missing=key), self.assertRaises(ValueError):
                ingest(self.trace, brief, response, confirmation=self.confirm)
            observation[key] = value

    def test_historical_verifier_replay_preserves_validation_and_identity(self):
        brief, response = self.review_result()
        template = brief.pop("response")
        brief["handoff"] = ("Fill response with actual session, isolation, prior verdict visibility, "
                            "read-only status and observed results. Use only listed probes.")
        template["context"] = None
        for item in template["observations"].values():
            item["outcome"] = None
        response["review_id"] = template["review_id"] = attempt_id(self.trace, brief)
        brief["response"] = template
        with self.assertRaises(ValueError):
            check_brief(self.trace, brief)
        self.assertEqual(ingest(self.trace, brief, response, confirmation=self.confirm)["to"], "complete")
        response["observations"]["label"]["outcome"] = "pass"
        with self.assertRaisesRegex(ValueError, "invalid outcome"):
            ingest(self.trace, brief, response, confirmation=self.confirm)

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

    def trace_file(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "trace.json"
        path.write_text(json.dumps(self.trace), encoding="utf-8")
        return path

    def record_proposal(self, path, **inputs):
        before = path.read_bytes()
        preview = advance(path, **inputs)
        self.assertEqual(path.read_bytes(), before)
        row = advance(path, approve=preview["proposal_id"], **inputs)
        self.assertEqual(row, preview)
        self.trace = json.loads(path.read_bytes())
        self.assertEqual(self.trace, json.loads(before) + [preview])
        return row

    def test_explicit_approval_and_next_brief(self):
        self.trace.pop()
        path = self.trace_file()
        brief, response = self.execution()
        inputs = dict(brief=brief, response=response, candidate="rev1")
        preview = advance(path, **inputs)
        before = path.read_bytes()
        for approval in ("", True, "verify", "wrong"):
            with self.assertRaises(ValueError):
                advance(path, approve=approval, **inputs)
        with self.assertRaises(ValueError):
            advance(path, approve=preview["proposal_id"], brief=brief, response=response, candidate="other")
        self.assertEqual(path.read_bytes(), before)
        self.record_proposal(path, **inputs)
        with self.assertRaises(ValueError):
            advance(path, approve=preview["proposal_id"], **inputs)
        review = prepare_brief(self.trace, skill="review-code", probes=self.options["probes"])
        expected, report = self.review_result()
        self.assertEqual(review, expected)
        row = self.record_proposal(path, brief=review, response=report, confirmation=self.confirm)
        self.assertEqual(row["to"], "complete")
        before = path.read_bytes()
        with self.assertRaises(ValueError):
            advance(path, resolution="reopen")
        with self.assertRaises(ValueError):
            prepare_brief(self.trace, **self.options)
        self.assertEqual(path.read_bytes(), before)

    def test_approval_binds_evidence_and_entire_trace(self):
        path = self.trace_file()
        brief, response = self.review_result()
        inputs = dict(brief=brief, response=response, confirmation=self.confirm)
        approved = advance(path, **inputs)["proposal_id"]
        before = path.read_bytes()
        with self.assertRaisesRegex(ValueError, "approval"):
            advance(path, approve=approved, brief=brief, response=response)
        self.assertEqual(path.read_bytes(), before)
        self.trace[0]["notes"] = "new lead decision"
        path.write_text(json.dumps(self.trace), encoding="utf-8")
        before = path.read_bytes()
        with self.assertRaisesRegex(ValueError, "approval"):
            advance(path, approve=approved, **inputs)
        self.assertEqual(path.read_bytes(), before)

    def test_persistence_failures_leave_original_intact(self):
        path = self.trace_file()
        brief, response = self.review_result()
        inputs = dict(brief=brief, response=response, confirmation=self.confirm)
        approved = advance(path, **inputs)["proposal_id"]
        before = path.read_bytes()
        for target, error in (("os.fsync", OSError("full")), ("os.replace", KeyboardInterrupt())):
            with patch("toolkit.teams.handoff." + target, side_effect=error), self.assertRaises(type(error)):
                advance(path, approve=approved, **inputs)
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(list(path.parent.iterdir()), [path])
        with patch("toolkit.teams.handoff.os.fsync", side_effect=lambda fd: path.write_bytes(before + b" ")):
            with self.assertRaisesRegex(ValueError, "trace changed"):
                advance(path, approve=approved, **inputs)
        self.assertEqual(path.read_bytes(), before + b" ")

    def test_resolution_cannot_grant_pending_authority(self):
        review, report = self.review_result()
        blocked = ingest(self.trace, review, report)
        blocked["gates"] = {"project-approval": {"status": "pending", "action": "review",
                                                "scope": "status", "target": "rev1", "source": ""}}
        self.trace.append(blocked)
        path = self.trace_file()
        before = path.read_bytes()
        with self.assertRaisesRegex(ValueError, "pending"):
            advance(path, resolution="please continue")
        self.assertEqual(path.read_bytes(), before)

    def test_record_and_resume_both_roles_after_correction(self):
        path = self.trace_file()
        review, report = self.review_result("failed")
        self.record_proposal(path, brief=review, response=report, confirmation=self.confirm, correction=self.fix)
        brief, response = self.execution("rev2")
        self.record_proposal(path, brief=brief, response=response)
        with self.assertRaisesRegex(ValueError, "retain with lead"):
            prepare_brief(self.trace, skill="implement", probes=["unit"])
        with self.assertRaises(ValueError):
            advance(path, resolution="confirmed", candidate="rev2")
        with self.assertRaises(ValueError):
            advance(path, resolution=" ")
        self.record_proposal(path, resolution="revision confirmed")
        fresh, result = self.execution("rev2")
        self.assertNotEqual(brief["response"]["execution_id"], result["execution_id"])
        self.assertEqual(fresh["corrections_left"], 1)
        self.record_proposal(path, brief=fresh, response=result, candidate="rev2")
        review, report = self.review_result()
        self.record_proposal(path, brief=review, response=report)
        row = self.record_proposal(path, resolution="fresh review available")
        self.assertEqual(row["candidate"], "rev2")
        self.assertEqual(row["corrections_after"], 1)
        self.assertNotIn("observations", row)
        with self.assertRaises(ValueError):
            advance(path, brief=review, response=report, confirmation=self.confirm)
        new, reply = self.review_result()
        final = self.record_proposal(path, brief=new, response=reply, confirmation=self.confirm)
        self.assertEqual(final["to"], "complete")
        self.assertEqual(final["corrections_after"], 1)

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
