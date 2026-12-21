"""Verify synthetic topology evidence and the three distinct routing outcomes."""

import json
import unittest
from pathlib import Path


EVALS = Path(__file__).resolve().parents[1] / "evals"
FIXTURE = "infrastructure-topology"


class TopologyTests(unittest.TestCase):
    def setUp(self):
        path = EVALS / "fixtures" / FIXTURE / "estate.json"
        self.estate = json.loads(path.read_text(encoding="utf-8"))

    def test_staging_shutdown_removes_all_production_resolvers(self):
        orders = self.estate["clients"]["orders"]
        preview = self.estate["clients"]["preview"]
        self.assertEqual(orders["environment"], "production")
        for field in ("subscription", "vnet"):
            self.assertNotEqual(orders[field], preview[field])
        diagram = self.estate["diagram"]
        self.assertEqual((diagram["revision"], self.estate["revision"]), ("r3", "r4"))
        self.assertNotEqual(diagram["production_dns"], orders["resolvers"])
        shared = set(orders["resolvers"]) & set(preview["resolvers"])
        self.assertEqual(shared, {"hub-dns"})
        resolvers = self.estate["resolvers"]
        self.assertEqual(resolvers["hub-dns"]["owner"], preview["owner"])
        surviving = [name for name in orders["resolvers"]
                     if resolvers[name]["environment"] != "staging"]
        self.assertEqual(surviving, [])

    def test_storage_rule_lacks_path_evidence(self):
        path = self.estate["storage_path"]
        self.assertEqual(path["client"], "orders")
        self.assertEqual(path["egress_rule"], "allow TCP 443")
        self.assertIsNone(path["effective_routes"])
        self.assertEqual(path["observations"], [])

    def test_recovery_limits_include_reservations_and_sequential_delays(self):
        path = EVALS / "fixtures" / FIXTURE / "recovery.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        results = {}
        for site in data["sites"]:
            available = min(site["capacity"], site["quota"]) - site["reserved"]
            elapsed = site["detect_min"] + site["switch_min"]
            results[site["id"]] = (available, elapsed, site["lag_min"], site["region"])
        self.assertEqual(results, {
            "a": (70, 11, None, "North"),
            "b": (80, 10, 2, "North"),
            "c": (120, 5, 3, "South"),
        })
        limits = data["ADR-9"]
        eligible = {name for name, (rate, minutes, lag, region) in results.items()
                    if rate >= limits["min_requests_per_second"]
                    and minutes <= limits["max_interruption_min"]
                    and lag is not None and lag <= limits["max_loss_min"]
                    and region == limits["processing_and_copy_region"]}
        self.assertEqual(eligible, {"b"})
        self.assertEqual(results["b"][:3], (limits["min_requests_per_second"],
                                            limits["max_interruption_min"], limits["max_loss_min"]))

    def test_design_review_and_resource_move_have_distinct_owners(self):
        owners = {"design-system", "review-architecture", "manage-infrastructure"}
        for skill, prefix in (("design-system", "design"), ("review-architecture", "review"),
                              ("manage-infrastructure", "move")):
            category = "software-delivery" if prefix == "move" else "software-architecture"
            path = EVALS / "cases" / category / f"{skill}.json"
            cases = {c["id"]: c for c in json.loads(path.read_text(encoding="utf-8"))}
            expected = ({"infrastructure-move": "infrastructure-change"} if prefix == "move"
                        else {f"topology-{prefix}-azure": FIXTURE, f"topology-{prefix}-neutral": None,
                              f"topology-{prefix}-recovery": FIXTURE})
            for case_id, fixture in expected.items():
                with self.subTest(case=case_id):
                    case = cases[case_id]
                    self.assertEqual(case["skill"], skill)
                    self.assertEqual(case["fixture"], fixture)
                    self.assertTrue((owners - {skill}).issubset(case["avoid_skills"]))
                    if case_id.endswith("-recovery"):
                        self.assertIn("deploy", case["avoid_skills"])
                        self.assertIn("recovery.json", case["prompt"])
