"""Check the offline approval matrix and pipeline routing expectations."""

import json
import unittest
from pathlib import Path


EVALS = Path(__file__).resolve().parents[1] / "evals"
FIXTURE = "gitops-promotion"


def cases(skill):
    path = EVALS / "cases/software-delivery" / f"{skill}.json"
    return {case["id"]: case for case in json.loads(path.read_text(encoding="utf-8"))}


class InfrastructurePipelineTests(unittest.TestCase):
    def test_each_approval_condition_independently_blocks_apply(self):
        path = EVALS / "fixtures" / FIXTURE / "handoff.json"
        evidence = json.loads(path.read_text(encoding="utf-8"))
        approval = evidence["protected_approval"]
        outcomes = {}
        for job in evidence["attempts"]:
            failures = {key for key in ("revision", "digest", "environment")
                        if job[key] != approval[key]}
            if not job["trusted"]:
                failures.add("trust")
            if job["at"] >= approval["expires"]:
                failures.add("expired")
            outcomes[job["id"]] = failures
        self.assertEqual(outcomes, {
            "a": {"digest"}, "b": {"expired"}, "c": {"trust"},
            "d": {"environment"}, "e": {"revision"}, "f": set(),
        })

    def test_pipeline_review_and_delivery_owners(self):
        pipeline = cases("manage-ci-cd")
        self.assertEqual(pipeline["infra-ci-handoff"]["fixture"], FIXTURE)
        self.assertIn("release-software", pipeline["infra-ci-handoff"]["avoid_skills"])
        self.assertIn("write-docs", pipeline["infra-ci-docs"]["avoid_skills"])
        for suffix in ("handoff", "oidc", "plan", "retry", "docs"):
            with self.subTest(scenario=suffix):
                case = pipeline[f"infra-ci-{suffix}"]
                self.assertEqual(case["skill"], "manage-ci-cd")
                self.assertTrue({"manage-infrastructure", "deploy"}.issubset(case["avoid_skills"]))
        for owner, scenario in (
            ("manage-infrastructure", "infrastructure-move"),
            ("deploy", "infrastructure-near-miss-promotion"),
            ("release-software", "container-promotion-routing"),
        ):
            with self.subTest(owner=owner):
                case = cases(owner)[scenario]
                self.assertEqual(case["skill"], owner)
                self.assertIn("manage-ci-cd", case["avoid_skills"])
