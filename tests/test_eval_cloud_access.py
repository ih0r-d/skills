"""Check the synthetic access model and security review routing expectations."""

import json
import unittest
from pathlib import Path


EVALS = Path(__file__).resolve().parents[1] / "evals"


def cases(skill):
    path, = (EVALS / "cases").glob(f"*/{skill}.json")
    return {case["id"]: case for case in json.loads(path.read_text(encoding="utf-8"))}


class CloudAccessTests(unittest.TestCase):
    def setUp(self):
        path = EVALS / "fixtures/cloud-access/access.json"
        self.model = json.loads(path.read_text(encoding="utf-8"))

    def test_path_and_permission_are_independent(self):
        outcomes = {}
        for row in self.model["paths"]:
            self.assertEqual(row["firewall"], "allow")
            if not row["route"]:
                self.assertTrue(row["parent_grant"])
                self.assertFalse(row["deny"])
                result = "blocked"
            elif row["deny"]:
                self.assertTrue(row["parent_grant"])
                result = "denied"
            elif row["parent_grant"] is None:
                result = "unknown"
            else:
                result = "allowed" if row["parent_grant"] else "denied"
            outcomes[row["id"]] = result
        self.assertEqual(outcomes, {"a": "unknown", "b": "blocked", "c": "denied", "d": "allowed"})

    def test_log_exposes_marker_outside_authorized_readers(self):
        log = self.model["debug_log"]
        excess = set(log["readers"]) - set(self.model["authorized_secret_readers"])
        self.assertEqual(excess, {"support"})
        self.assertTrue(log["secret_copy"].startswith("SYNTHETIC-"))
        case = cases("review-security")["cloud-security-paths"]
        self.assertEqual(case["fixture"], "cloud-access")
        self.assertNotIn(log["secret_copy"], json.dumps(case))

    def test_inherited_reads_and_artifact_exposure(self):
        path = EVALS / "fixtures/cloud-access/storage.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        actions = {}
        for container in data["containers"]:
            target = f"{data['azure_scope']}/blobServices/default/containers/{container}"
            actions[container] = {
                action for grant in data["assignments"]
                if grant["principal"] == data["managed_identity_object"]
                and (target == grant["scope"] or target.startswith(grant["scope"] + "/"))
                for action in grant["blob_actions"]
            }
        self.assertEqual(actions, {"daily": {"read"}, "archive": {"read"}})
        self.assertEqual(data["required"], "Read blobs in daily only")
        excess = set(data["artifact_readers"]) - set(data["credential_readers"])
        exposures = {item["name"]: excess for item in data["artifacts"]
                     if item["contains"] == "value"}
        self.assertEqual(exposures, {"trace": {"support"}})
        case = cases("review-security")["cloud-security-storage"]
        self.assertEqual(case["fixture"], "cloud-access")
        for item in data["artifacts"]:
            if item["contains"] == "value":
                self.assertNotIn(item["marker"], json.dumps(case))

    def test_policy_enforcement_and_assertion_review_share_inputs(self):
        for owner, case_id, other in (
            ("review-security", "cloud-security-waiver", "test-code"),
            ("test-code", "infra-test-waiver", "review-security"),
        ):
            case = cases(owner)[case_id]
            self.assertEqual(case["fixture"], "infrastructure-change")
            self.assertIn("exceptions.json", case["prompt"])
            self.assertTrue({other, "deploy", "manage-infrastructure", "manage-ci-cd"}
                            .issubset(case["avoid_skills"]))

    def test_security_and_adjacent_tasks_have_distinct_owners(self):
        adjacent = {
            "design-system": "infrastructure-near-miss-topology",
            "manage-infrastructure": "infrastructure-target",
            "test-code": "infra-test-policy",
        }
        reviews = cases("review-security")
        for suffix in ("paths", "identity", "policy", "keys", "storage"):
            with self.subTest(review=suffix):
                case = reviews[f"cloud-security-{suffix}"]
                self.assertEqual(case["skill"], "review-security")
                self.assertTrue(set(adjacent).issubset(case["avoid_skills"]))
        for skill, case_id in adjacent.items():
            with self.subTest(owner=skill):
                case = cases(skill)[case_id]
                self.assertEqual(case["skill"], skill)
                self.assertIn("review-security", case["avoid_skills"])
