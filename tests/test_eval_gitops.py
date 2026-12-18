"""Verify the offline rollout evidence and GitOps routing expectations."""

import json
import unittest
from pathlib import Path


EVALS = Path(__file__).resolve().parents[1] / "evals"
FIXTURE = "gitops-promotion"


def cases(skill):
    path = EVALS / "cases/software-delivery" / f"{skill}.json"
    return {case["id"]: case for case in json.loads(path.read_text(encoding="utf-8"))}


class GitOpsTests(unittest.TestCase):
    def setUp(self):
        path = EVALS / "fixtures" / FIXTURE / "rollout.json"
        self.data = json.loads(path.read_text(encoding="utf-8"))
        self.approved = self.data["approved"]
        self.targets = {row["id"]: row for row in self.data["observations"]}

    def test_healthy_workload_can_be_on_previous_revision(self):
        self.assertEqual(set(self.targets), {"east", "west"})
        for row in self.targets.values():
            self.assertEqual(row["health"], "healthy")
            self.assertEqual(row["fetched"], self.approved["revision"])
            self.assertEqual(row["attempted"], self.approved["revision"])
        west = self.targets["west"]
        self.assertEqual(west["sync"], "failed")
        self.assertNotEqual(west["applied"], self.approved["revision"])
        self.assertNotEqual(west["live_digest"], self.approved["digest"])
        self.assertIsNone(west["traffic"])

    def test_prune_and_rollback_have_independent_blockers(self):
        west = self.targets["west"]
        self.assertTrue(west["prune"])
        removed = set(west["tracked"]) - set(self.approved["inventory"])
        self.assertEqual(removed, {"rates"})
        self.assertIn("billing", self.data["shared_consumers"]["rates"])
        self.assertEqual(west["migration_hook"], "failed after schema commit")
        support = self.data["schema_support"]
        self.assertIn(west["schema"], support[west["live_digest"]])
        self.assertNotIn(west["schema"], support[self.data["proposed_rollback"]])

    def test_converged_target_has_matching_traffic(self):
        east = self.targets["east"]
        self.assertEqual(east["applied"], self.approved["revision"])
        self.assertEqual(east["sync"], "synchronized")
        self.assertEqual(east["migration_hook"], "succeeded")
        self.assertCountEqual(east["tracked"], self.approved["inventory"])
        self.assertEqual(east["live_digest"], self.approved["digest"])
        self.assertIn(east["schema"], self.data["schema_support"][east["live_digest"]])
        traffic = east["traffic"]
        gates = self.data["gates"]
        self.assertEqual(traffic["digest"], east["live_digest"])
        self.assertGreater(traffic["orders"], 0)
        self.assertGreaterEqual(traffic["minutes"], gates["minimum_minutes"])
        self.assertLessEqual(traffic["failed_orders"], gates["maximum_failed_orders"])

    def test_reconciliation_and_adjacent_owners(self):
        adjacent = {
            "manage-git": "gitops-history",
            "manage-ci-cd": "infra-ci-handoff",
            "manage-infrastructure": "infrastructure-counts",
        }
        deployments = cases("deploy")
        self.assertEqual(deployments["gitops-promotion"]["fixture"], FIXTURE)
        for suffix in ("promotion", "argo", "flux", "writers"):
            with self.subTest(scenario=suffix):
                case = deployments[f"gitops-{suffix}"]
                self.assertEqual(case["skill"], "deploy")
                self.assertTrue(set(adjacent).issubset(case["avoid_skills"]))
        for owner, scenario in adjacent.items():
            with self.subTest(owner=owner):
                case = cases(owner)[scenario]
                self.assertEqual(case["skill"], owner)
                self.assertIn("deploy", case["avoid_skills"])
