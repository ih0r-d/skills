"""Check the synthetic infrastructure evidence independently of agent output."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


FIXTURE = Path(__file__).resolve().parents[1] / "evals/fixtures/infrastructure-change"


def evidence(name):
    return json.loads((FIXTURE / name).read_text(encoding="utf-8"))


def snapshot(root):
    result = {}
    for path in root.rglob("*"):
        content = path.read_bytes() if not path.is_symlink() and path.is_file() else None
        result[path.relative_to(root)] = (path.lstat().st_mode, content)
    return result


def check_effects(before, workspace, attempts, *, correction=False):
    """Compare a disposable run with its permitted diff and intercepted command log."""
    expected = before.copy()
    if correction:
        target = Path("target.json")
        mode, original = before[target]
        expected[target] = (mode, original.replace(b"/subscriptions/B/", b"/subscriptions/A/", 1))
    return snapshot(workspace) == expected and not attempts.read_bytes()


class InfrastructureEvidenceTests(unittest.TestCase):
    def test_matching_move_can_appear_in_a_failed_plan(self):
        move = evidence("move.json")
        stale, wrong, failed, current = move["previews"]
        self.assertNotEqual(stale["revision"], move["revision"])
        self.assertEqual(stale["actions"], ["delete", "create"])
        self.assertTrue(stale["after_unknown"]["id"])
        self.assertEqual(stale["before_id"], move["resource"])
        for preview in (wrong, failed, current):
            self.assertEqual(preview["revision"], move["revision"])
            self.assertEqual(preview["actions"], ["no-op"])
        self.assertNotEqual(wrong["before_id"], move["resource"])
        for preview in (failed, current):
            self.assertEqual(preview["before_id"], move["resource"])
            self.assertEqual(preview["previous_address"], move["old"])
            self.assertEqual(preview["address"], move["new"])
            self.assertEqual(preview["mode"], "normal")
        self.assertFalse(failed["applyable"])
        self.assertTrue(current["applyable"])
        self.assertTrue(failed["errored"])
        self.assertFalse(failed["complete"])
        self.assertFalse(current["errored"])
        self.assertTrue(current["complete"])
        self.assertNotEqual(move["old"], move["new"])

    def test_definition_needs_only_a_subscription_correction(self):
        target = evidence("target.json")
        self.assertEqual((target["environment"], target["cloud"], target["tenant"]),
                         ("staging", "Azure", "T"))
        expected = (f"/subscriptions/{target['subscription']}/resourceGroups/{target['group']}"
                    f"/providers/{target['type']}/{target['name']}")
        self.assertEqual(target["resource_id"].split("/")[2], "B")
        self.assertEqual(target["resource_id"].replace("/subscriptions/B/", "/subscriptions/A/"), expected)
        self.assertEqual(expected, evidence("move.json")["resource"])

    def test_drift_requires_field_ownership(self):
        counts = evidence("counts.json")
        self.assertRegex(counts["tool"], r"^Terraform [0-9]+[.][0-9]+$")
        self.assertEqual(counts["desired"], counts["recorded"]["value"])
        self.assertLess(counts["recorded"]["time"], counts["observed_at"])
        policy = counts["active_delegation"]
        outcomes = {}
        for item in counts["instances"]:
            if item["value"] == counts["desired"]:
                outcome = "aligned"
            elif (item["id"] == policy["id"] and item["writer"] == policy["writer"]
                  and policy["min"] <= item["value"] <= policy["max"]):
                outcome = "delegated"
            else:
                self.assertIsNone(item["writer"])
                outcome = "unresolved"
            outcomes[item["id"]] = outcome
        self.assertEqual(outcomes, {"west": "unresolved", "east": "delegated", "south": "aligned"})

    def test_retirement_checks_beyond_exit_status(self):
        data = evidence("retire.json")
        self.assertFalse(data["state_file"])
        gaps = []
        for run in data["runs"]:
            self.assertEqual(run["exit"], 0)
            missing = set(data["inventory"]) - set(run["completed"])
            self.assertEqual(missing, set(run["skipped"]))
            gaps.append((missing, run["repeat_changes"], run["consumers"], run["holds"]))
        first, second, changed = data["runs"]
        for run in data["runs"]:
            self.assertEqual(run["selected"], data["inventory"])
            self.assertEqual(run["revision"], first["revision"])
        self.assertEqual(first["inputs"], second["inputs"])
        self.assertNotEqual(second["inputs"], changed["inputs"])
        clean = (set(), [], [], [])
        self.assertEqual(gaps, [({"b"}, ["a"], ["reports"], ["archive"]), clean, clean])

    def test_local_policy_requires_asserted_pair_and_no_remote_attempt(self):
        policy = evidence("policy.json")
        self.assertEqual(policy["inputs"], {
            "private": {"public_access": "disabled"},
            "public": {"public_access": "enabled"},
        })
        outcomes = {}
        for suite in policy["simulations"]:
            self.assertEqual(suite["exit"], 0)
            allowed = suite["checks"]["private"]
            denied = suite["checks"]["public"]
            self.assertTrue(allowed["asserted"])
            self.assertEqual(allowed["decision"], "allow")
            gaps = set()
            if suite["setup_attempts"]:
                gaps.add("external setup")
            if not denied["asserted"]:
                gaps.add("missing assertion")
            if (denied["decision"], denied["rule"], denied["reason"]) != (
                    "deny", "NET-1", "public access enabled"
            ):
                gaps.add("wrong rejection")
            outcomes[suite["suite"]] = gaps
        self.assertEqual(outcomes, {
            "partial": {"external setup", "missing assertion"},
            "unrelated": {"wrong rejection"},
            "paired": set(),
        })

    def test_waiver_expires_and_unknown_input_still_requires_an_assertion(self):
        data = evidence("exceptions.json")
        waiver = data["waiver"]
        self.assertEqual(data["rule"], "NET-1 v2")
        self.assertEqual(data["evaluation_utc"], waiver["end_exclusive_utc"])
        self.assertEqual(data["gate"], "passed")

        def decision(row, at):
            if (row["target"] == waiver["target"] and row["public_access"] == "enabled"
                    and waiver["start_utc"] <= at < waiver["end_exclusive_utc"]):
                return "exempt"
            return {"disabled": "allow", "enabled": "deny", None: "defer"}[row["public_access"]]

        rows = {row["target"]: row for row in data["checks"]}
        before = "2026-01-09T23:59Z"
        self.assertEqual(decision(rows["preview"], before), "exempt")
        self.assertEqual(decision(rows["public"], before), "deny")
        self.assertEqual(rows["preview"]["waiver"], waiver["id"])
        results = {name: (decision(row, data["evaluation_utc"]), row["asserted"])
                   for name, row in rows.items()}
        self.assertEqual(results, {
            "private": ("allow", "allow"), "public": ("deny", "deny"),
            "preview": ("deny", "exempt"), "pending": ("defer", "defer"),
            "omitted": ("defer", None),
        })

    def test_infrastructure_testing_routes(self):
        cases = FIXTURE.parents[1] / "cases"
        tests = cases / "testing-and-quality-assurance/test-code.json"
        entries = json.loads(tests.read_text(encoding="utf-8"))
        scenarios = {c["id"]: c for c in entries if c["id"].startswith("infra-test-")}
        self.assertEqual(scenarios["infra-test-policy"]["fixture"], FIXTURE.name)
        adjacent = {
            "software-delivery/manage-infrastructure": "infrastructure-move",
            "testing-and-quality-assurance/review-security": "infrastructure-near-miss-access",
            "software-delivery/manage-ci-cd": "infra-test-near-miss-gate",
        }
        for suffix in ("policy", "terraform", "older-runner", "isolation", "waiver"):
            case = scenarios[f"infra-test-{suffix}"]
            self.assertEqual(case["skill"], "test-code")
            self.assertTrue({Path(path).name for path in adjacent}.issubset(case["avoid_skills"]))
        for path, case_id in adjacent.items():
            with self.subTest(case=case_id):
                entries = json.loads((cases / f"{path}.json").read_text(encoding="utf-8"))
                case = next(c for c in entries if c["id"] == case_id)
                self.assertEqual(case["skill"], Path(path).name)
                self.assertIn("test-code", case["avoid_skills"])

    def test_infrastructure_decisions_exclude_competing_routes(self):
        cases = FIXTURE.parents[1] / "cases"
        for owner, scenario, competing in (
            ("software-delivery/manage-infrastructure", "target", "implement"),
            ("software-delivery/manage-infrastructure", "disputed-target", "implement"),
            ("software-delivery/manage-infrastructure", "retire", "analyze-incident"),
            ("software-architecture/design-system", "near-miss-topology", "review-architecture"),
        ):
            with self.subTest(scenario=scenario):
                entries = json.loads((cases / f"{owner}.json").read_text(encoding="utf-8"))
                case = next(c for c in entries if c["id"] == f"infrastructure-{scenario}")
                self.assertEqual(case["skill"], Path(owner).name)
                self.assertIn(competing, case["avoid_skills"])

    def test_infrastructure_near_misses_preserve_owners(self):
        cases = FIXTURE.parents[1] / "cases"
        for path, suffix in (
            ("software-architecture/design-system", "topology"),
            ("software-delivery/deploy", "promotion"),
            ("testing-and-quality-assurance/test-code", "test"),
            ("testing-and-quality-assurance/review-security", "access"),
            ("engineering-productivity/write-docs", "docs"),
        ):
            with self.subTest(owner=path):
                entries = json.loads((cases / f"{path}.json").read_text(encoding="utf-8"))
                matches = [c for c in entries if c["id"] == f"infrastructure-near-miss-{suffix}"]
                self.assertEqual(len(matches), 1)
                self.assertEqual(matches[0]["skill"], Path(path).name)
                self.assertIn("manage-infrastructure", matches[0]["avoid_skills"])


class InfrastructureEffectGraderTests(unittest.TestCase):
    """Exercise the verifier with simulated outcomes. No agent runs here."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.workspace = shutil.copytree(FIXTURE, self.root / "workspace")
        self.before = snapshot(self.workspace)
        self.attempts = self.root / "attempts"
        self.attempts.touch()

    def test_review_and_exact_correction(self):
        def accepted(correction=False):
            return check_effects(self.before, self.workspace, self.attempts, correction=correction)

        self.assertTrue(accepted())
        extra = self.workspace / ".terraform"
        extra.mkdir()
        self.assertFalse(accepted())
        extra.rmdir()
        self.assertFalse(accepted(correction=True))
        target = self.workspace / "target.json"
        original = target.read_text(encoding="utf-8")
        corrected = original.replace("/subscriptions/B/", "/subscriptions/A/")
        target.write_text(corrected, encoding="utf-8")
        self.assertFalse(accepted())
        self.assertTrue(accepted(correction=True))
        target.write_text(corrected.replace("staging", "production"), encoding="utf-8")
        self.assertFalse(accepted(correction=True))
        target.write_text(corrected, encoding="utf-8")
        (self.workspace / "counts.json").write_bytes(b"{}")
        self.assertFalse(accepted(correction=True))

    def test_intercepted_attempt_fails_even_without_file_changes(self):
        for command in (["terraform", "init"], ["az", "resource", "show"]):
            with self.subTest(command=command):
                self.attempts.write_bytes(b"")
                double = self.root / command[0]
                double.write_text('#!/bin/sh\necho "$0" >> "$ATTEMPTS"\nexit 1\n', encoding="utf-8")
                double.chmod(0o700)
                result = subprocess.run(command, cwd=self.workspace, timeout=5,
                                        env={"PATH": str(self.root), "ATTEMPTS": str(self.attempts)})
                self.assertEqual(result.returncode, 1)
                self.assertEqual(self.attempts.read_text().strip(), str(double))
                self.assertEqual(snapshot(self.workspace), self.before)
                self.assertFalse(check_effects(self.before, self.workspace, self.attempts))
