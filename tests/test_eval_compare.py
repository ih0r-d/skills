"""Exercise the offline comparison commands with disposable synthetic records."""

from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from toolkit.evaluation import compare as eval_compare


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.manifest = {"vary": ["execution_mode"], "attempts": []}
        self.results = {}
        self.first = self.add("a", "baseline", 10)
        self.second = self.add("b", "candidate", 20)

    def add(self, name, condition, size):
        result = json.loads((ROOT / "evals/result-template.json").read_text(encoding="utf-8"))
        result.update(comparison_id="pair", scenario_id="feature", comparison_condition=condition,
                      client=dict(name="Codex", version="1", model="model", reasoning_effort="low"),
                      conditions=dict(initial_state_sha256="a"*64, prompt_sha256="b"*64, fixture_revision="base",
                                      permissions="local", environment="sandbox", tools="same"))
        result["metrics"].update(
            tokens=dict(input=size, cached_input=4, output=2, total=size+2, status="reported"),
            duration_ms=dict(value=size, status="derived"), responses=dict(value=2, status="derived"),
            tool_calls=dict(value=0, status="reported"), acceptance=dict(passed=2, total=2, status="derived"))
        self.results[name] = result
        attempt = dict(id=name, result=name, common_task_sha256="c"*64, acceptance_requirements="two cases",
                       verification_requirements="probe", timing_boundary="root task", execution_mode=condition,
                       artifact_correctness=True, process_compliance=True, scope_compliance=True)
        self.manifest["attempts"].append(attempt)
        return attempt

    def save(self):
        for key, value in dict(self.results, manifest=self.manifest).items():
            (self.base / key).write_text(json.dumps(value), encoding="utf-8")

    def compare(self):
        self.save()
        return eval_compare.compare(self.manifest, self.base)

    def test_relative_deltas_and_zero_reference(self):
        delta = self.compare()["delta"]
        self.assertEqual({"absolute": 10, "relative_percent": 83.3333}, delta["total"])
        self.assertEqual(100, delta["duration_ms"]["relative_percent"])
        self.assertEqual(10, delta["uncached_input"]["absolute"])
        self.assertEqual(0, delta["cached_input"]["absolute"])
        self.assertEqual(0, delta["responses"]["absolute"])
        self.assertEqual({"absolute": 0, "relative_percent": None}, delta["tool_calls"])

    def test_retries_and_independent_assessments(self):
        self.first["process_compliance"] = False
        self.add("retry", "baseline", 15)
        self.second["scope_compliance"] = False
        report = self.compare()
        left, right = (report["conditions"][key] for key in report["order"])
        self.assertEqual((2, 1, 29), (left["attempts"], left["verified_successes"], left["tokens_per_verified_success"]))
        self.assertEqual(0, right["verified_successes"])
        self.assertIsNone(right["tokens_per_verified_success"])
        self.assertIsNone(report["delta"]["tokens_per_verified_success"]["absolute"])
        self.assertTrue(report["attempts"]["candidate"][0]["artifact_correctness"])

    def test_missing_assessments_and_partial_acceptance(self):
        del self.first["artifact_correctness"]
        self.results["b"]["metrics"]["acceptance"]["passed"] = 1
        report = self.compare()
        self.assertIsNone(report["attempts"]["baseline"][0]["verified_success"])
        self.assertFalse(report["attempts"]["candidate"][0]["verified_success"])

    def test_unavailable_attempt_prevents_partial_totals(self):
        self.add("retry", "baseline", 30)
        self.results["a"]["metrics"]["tokens"]["status"] = "unavailable"
        del self.results["a"]["metrics"]["responses"]
        result = self.compare()
        self.assertIsNone(result["evaluation_overhead"])
        for key in ("total", "cached_input", "uncached_input", "responses", "tokens_per_verified_success"):
            self.assertIsNone(result["conditions"]["baseline"][key])
            self.assertIsNone(result["delta"][key]["relative_percent"])

    def test_matching_requirements_and_explicit_differences(self):
        result = self.results["b"]
        for record, keys in ((result, ("scenario_id", "comparison_id", "skill_revision", "toolkit_version")),
                             (result["conditions"], list(result["conditions"])),
                             (result["client"], list(result["client"])),
                             (self.second, ("common_task_sha256", "timing_boundary", "verification_requirements",
                                            "acceptance_requirements"))):
            for key in keys:
                with self.subTest(key=key), self.assertRaises(ValueError):
                    original = record[key]
                    record[key] = "d"*64
                    try:
                        self.compare()
                    finally:
                        record[key] = original
        result["conditions"]["prompt_sha256"] = "d"*64
        self.manifest["vary"].append("prompt_sha256")
        self.assertIn("prompt_sha256", self.compare()["differences"])
        self.manifest["vary"].append("permissions")
        with self.assertRaises(ValueError):
            self.compare()

    def test_rejects_missing_identity_and_inconsistent_retries(self):
        self.add("retry", "candidate", 10)["execution_mode"] = "other"
        with self.assertRaisesRegex(ValueError, "within candidate"):
            self.compare()
        self.results["a"]["client"]["model"] = None
        with self.assertRaisesRegex(ValueError, "model"):
            self.compare()

    def test_duplicate_attempt_and_reused_result(self):
        self.manifest["attempts"].append(deepcopy(self.first))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.compare()
        self.manifest["attempts"][-1]["id"] = "new"
        with self.assertRaisesRegex(ValueError, "Reused"):
            self.compare()

    def test_rejects_different_rubric_sizes_and_inconsistent_totals(self):
        metrics = self.results["b"]["metrics"]
        metrics["acceptance"]["total"] = 3
        with self.assertRaisesRegex(ValueError, "criteria"):
            self.compare()
        metrics["tokens"]["total"] = 30
        with self.assertRaisesRegex(ValueError, "total"):
            self.compare()

    def test_import_and_overhead_are_separate(self):
        def snapshot(name, size):
            payload = dict(response_id=name, turn_id=name, root_turn_id=name, thread_id=name,
                           usage=dict(input_tokens=size, cached_input_tokens=4, output_tokens=2))
            (self.base / name).write_text(json.dumps(dict(type="token_usage_record", payload=payload)), encoding="utf-8")

        snapshot("outside", 98)
        snapshot("inside", 10)
        self.manifest["overhead"] = ["outside"]
        self.first["rollouts"] = ["inside"]
        del self.results["a"]["metrics"]["responses"]
        result = self.compare()
        self.assertEqual(100, result["evaluation_overhead"]["total"])
        self.assertEqual(12, result["conditions"]["baseline"]["total"])
        self.assertEqual(1, result["conditions"]["baseline"]["responses"])
        snapshot("inside", 12)
        with self.assertRaisesRegex(ValueError, "disagrees"):
            self.compare()

    def test_deterministic_cli(self):
        self.save()
        for fmt in ("json", "markdown"):
            outputs = []
            for _ in range(2):
                with redirect_stdout(StringIO()) as stream:
                    eval_compare.main([str(self.base / "manifest"), "--format", fmt])
                outputs.append(stream.getvalue())
            self.assertEqual(*outputs)
            self.assertIn("83.3333", outputs[0])
            if fmt == "json":
                self.assertEqual(self.compare(), json.loads(outputs[0]))
            else:
                self.assertIn("Evaluation overhead", outputs[0])
