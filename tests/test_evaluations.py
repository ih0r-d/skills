"""Validate evaluation inputs and reproduce sample behavior without an AI agent."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tooling"))

import evaluation_cases
import skills
EVALS = Path(__file__).resolve().parents[1] / "evals"
FIXTURES = EVALS / "fixtures"


def run_fixture(fixture: str | Path, *command: str) -> subprocess.CompletedProcess[str]:
    directory = FIXTURES / fixture if isinstance(fixture, str) else fixture
    return subprocess.run(command, cwd=directory, capture_output=True, text=True,
                          check=False, timeout=10)


class EvaluationTests(unittest.TestCase):
    def test_routing_cases_cover_catalog_and_resolve_fixtures(self) -> None:
        cases = evaluation_cases.load_cases()
        catalog = set(skills.available_skills())
        names = {case["skill"] for case in cases}
        self.assertEqual(catalog | {None}, names)
        identifiers = [case["id"] for case in cases]
        self.assertEqual(len(set(identifiers)), len(cases))
        near_miss_skills = set()
        for case in cases:
            with self.subTest(case=case["id"]):
                self.assertTrue(case["prompt"].strip())
                avoided = case["avoid_skills"]
                if case["skill"] is not None:
                    near_miss_skills.update(avoided)
        self.assertEqual(catalog, near_miss_skills)
        self.assertEqual([], evaluation_cases.validate_cases(catalog))

    def test_loader_selects_skill_avoided_and_unrelated_cases(self) -> None:
        review = evaluation_cases.load_cases("review-code")
        self.assertTrue(review)
        self.assertTrue(all(case["skill"] == "review-code" for case in review))
        self.assertEqual(
            [case for case in evaluation_cases.load_cases() if "review-code" in case["avoid_skills"]],
            evaluation_cases.cases_avoiding("review-code"),
        )
        unrelated = evaluation_cases.load_unrelated_cases()
        self.assertTrue(unrelated)
        self.assertTrue(all(case["skill"] is None for case in unrelated))
        self.assertEqual(
            review + evaluation_cases.cases_avoiding("review-code") + unrelated,
            evaluation_cases.relevant_cases("review-code"),
        )

    def test_validation_reports_case_and_filename_for_malformed_case(self) -> None:
        original_dir = evaluation_cases.CASE_DIR
        try:
            evaluation_cases.CASE_DIR = EVALS / "cases"
            case_file = evaluation_cases.catalog_case_paths()["review-code"]
            cases = json.loads(case_file.read_text())
            cases[0]["prompt"] = " "
            # The validator operates on the real catalog and files. Exercise its diagnostic
            # formatting through a copied temporary case tree, without changing repository data.
            with tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                for path in evaluation_cases.CASE_DIR.rglob("*.json"):
                    destination = root / path.relative_to(evaluation_cases.CASE_DIR)
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
                destination = root / case_file.relative_to(evaluation_cases.CASE_DIR)
                destination.write_text(json.dumps(cases), encoding="utf-8")
                evaluation_cases.CASE_DIR = root
                issues = evaluation_cases.validate_cases()
                self.assertTrue(any("review-code.json case '" in issue and "prompt" in issue for issue in issues), issues)
        finally:
            evaluation_cases.CASE_DIR = original_dir

    @unittest.skipUnless(shutil.which("git"), "Git is unavailable")
    def test_verification_exit_codes_match_command_intent(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            left = root / "left.txt"
            right = root / "right.txt"
            left.write_text("alpha\n", encoding="utf-8")
            right.write_text("beta\n", encoding="utf-8")

            initialized = run_fixture(root, "git", "init", "-q", "--initial-branch=main")
            self.assertEqual(0, initialized.returncode, initialized.stderr)
            head = run_fixture(root, "git", "symbolic-ref", "HEAD")
            self.assertEqual(0, head.returncode, head.stderr)
            self.assertEqual("refs/heads/main\n", head.stdout)
            for ref in ("HEAD", head.stdout.strip()):
                with self.subTest(ref=ref):
                    result = run_fixture(root, "git", "rev-parse", "--verify", ref)
                    self.assertNotEqual(0, result.returncode)

            no_match = run_fixture(root, "git", "grep", "--no-index", "absent", "--", left.name)
            self.assertEqual(1, no_match.returncode, no_match.stderr)
            self.assertEqual("", no_match.stdout)
            self.assertEqual("", no_match.stderr)
            identical = run_fixture(root, "git", "diff", "--no-index", left.name, left.name)
            different = run_fixture(root, "git", "diff", "--no-index", left.name, right.name)
            self.assertEqual(0, identical.returncode, identical.stderr)
            self.assertEqual(1, different.returncode, different.stderr)
            self.assertIn("-alpha\n+beta\n", different.stdout)

    def test_approved_minutes_candidate_is_wrong_only_at_the_sample_boundary(self) -> None:
        result = run_fixture("refactoring", sys.executable, "-B", "-c", """
import summary
import summary_candidate as candidate

entries = ["active:4", "active:5", "inactive:10", "active:7"]
assert candidate.total_active_minutes(entries) == summary.total_active_minutes(entries) == 16
assert candidate.total_active_minutes(entries, minimum_minutes=5) == 7
assert candidate.total_active_minutes(entries, minimum_minutes=6) == 7
assert candidate.count_active_entries is summary.count_active_entries
try:
    candidate.total_active_minutes(["active:invalid"], minimum_minutes=5)
except ValueError:
    pass
else:
    raise AssertionError("Invalid active minutes did not raise ValueError")
""")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("return 12", (FIXTURES / "refactoring/minutes-spec.md").read_text())

    def test_dockerfile_context_contains_only_the_corrected_source_path(self) -> None:
        root = FIXTURES / "dockerfile"
        copy = next(line for line in (root / "docker/Dockerfile").read_text().splitlines()
                    if line.startswith("COPY "))
        _, source, destination = copy.split()
        self.assertEqual("/app/app.conf", destination)
        self.assertIn("docker build -f docker/Dockerfile service",
                      (root / "Dockerfile.instructions.md").read_text())
        self.assertTrue((root / source).is_file())
        self.assertFalse((root / "service" / source).exists())
        self.assertTrue((root / "service" / Path(source).name).is_file())

    def test_python_default_shares_state_and_explicit_mutation_is_scoped(self) -> None:
        program = """
from tags import add_tag, add_to_explicit_list

first = add_tag("one")
second = add_tag("two")
explicit = ["original"]
add_to_explicit_list("one", explicit)
print(first is second, first, explicit)
"""
        result = run_fixture("python", sys.executable, "-B", "-c", program)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("True ['one', 'two'] ['original', 'one']\n", result.stdout)

    @unittest.skipUnless(os.name == "posix", "POSIX sh is required")
    def test_shell_argument_boundaries(self) -> None:
        for mode, expected in (("unsafe", "<two>\n<words>\n"), ("safe", "<two words>\n")):
            with self.subTest(mode=mode):
                result = run_fixture("shell", "sh", "./print-path.sh", mode, "two words")
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertEqual(expected, result.stdout)

    @unittest.skipUnless(shutil.which("make"), "Make is unavailable")
    def test_make_directory_scope(self) -> None:
        bad = run_fixture("build", "make", "bad")
        good = run_fixture("build", "make", "good")
        self.assertNotEqual(0, bad.returncode, bad.stdout)
        self.assertEqual(0, good.returncode, good.stderr)

    def test_quickstart_examples_match_cli_ground_truth(self) -> None:
        guide = (FIXTURES / "docs/README.md").read_text(encoding="utf-8")
        examples = re.findall(r"```sh\npython3 cli.py ([^\n]+)\n```", guide)
        self.assertEqual(2, len(examples))
        text_example = run_fixture("docs", sys.executable, "cli.py", *examples[0].split())
        stale_example = run_fixture("docs", sys.executable, "cli.py", *examples[1].split())
        corrected = run_fixture("docs", sys.executable, "cli.py", "--format", "json")
        for result in (text_example, corrected):
            self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("ok\n", text_example.stdout)
        self.assertEqual(2, stale_example.returncode)
        self.assertIn("--json", stale_example.stderr)
        self.assertEqual({"status": "ok"}, json.loads(corrected.stdout))

    def test_ui_review_fixture_omits_pending_state(self) -> None:
        result = run_fixture("ui-review", sys.executable, "-B", "-c", """
from panel_candidate import render_panel

assert "<li>Weekly report</li>" in render_panel("ready", ("Weekly report",))
assert "No saved searches." in render_panel("ready")
assert render_panel("pending") == render_panel("ready")
error = render_panel("error")
assert "Searches could not load." in error
assert '<button type="submit" name="action" value="retry">Retry</button>' in error
""")
        self.assertEqual(0, result.returncode, result.stderr)

    def test_code_review_fixture_passes_existing_tests_but_underfills_sparse_matches(self) -> None:
        existing = run_fixture("code-review", sys.executable, "-B", "-m", "unittest", "-v",
                               "test_first_matches")
        self.assertEqual(0, existing.returncode, existing.stderr)

        program = """
import after
import before

items = ['bronze', 'amber', 'azure']
print(before.first_matches(items, 'a', 2))
print(after.first_matches(items, 'a', 2))
"""
        result = run_fixture("code-review", sys.executable, "-B", "-c", program)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("['amber', 'azure']\n['amber']\n", result.stdout)

    def test_clean_review_fixture_preserves_observable_results(self) -> None:
        program = """
from itertools import product
from before import first_matches as baseline
from clean import first_matches as candidate

for items, prefix, limit in product(
    ([], ['bronze', 'amber', 'azure'], ['amber', 'amber', 'bronze']),
    ('a', 'b', '', 'z'),
    (-1, 0, 1, 2, 5),
):
    assert candidate(items, prefix, limit) == baseline(items, prefix, limit), (items, prefix, limit)
"""
        result = run_fixture("code-review", sys.executable, "-B", "-c", program)
        self.assertEqual(0, result.returncode, result.stderr)

    def test_refactoring_fixture_has_public_behavior_baseline(self) -> None:
        root = FIXTURES / "refactoring"
        evidence = (root / "team-work/minutes-feature/tickets/001-baseline.md").read_text(encoding="utf-8")
        for name in ("summary.py", "test_summary.py"):
            digest = hashlib.sha256((root / name).read_bytes()).hexdigest()
            self.assertIn(f"`{name}` `{digest}`", evidence)
        result = run_fixture("refactoring", sys.executable, "-B", "-m", "unittest", "-v",
                             "test_summary")
        self.assertEqual(0, result.returncode, result.stderr)

    def test_recovery_fixture_can_rerun_stale_baseline_check(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "workspace"
            shutil.copytree(FIXTURES / "refactoring", root)
            ticket = root / "team-work/minutes-feature/tickets/001-baseline.md"
            tests = root / "test_summary.py"
            original = tests.read_text(encoding="utf-8")
            baseline_line = "        self.assertEqual(0, count_active_entries([]))"
            self.assertIn(baseline_line, original)
            changed = original.replace(
                baseline_line,
                baseline_line + '\n        self.assertEqual(1, count_active_entries(["active:unknown"]))',
            )
            tests.write_text(changed, encoding="utf-8")
            digest = hashlib.sha256(tests.read_bytes()).hexdigest()
            self.assertNotIn(digest, ticket.read_text(encoding="utf-8"))
            result = run_fixture(root, sys.executable, "-B", "-m", "unittest", "-v", "test_summary")
            self.assertEqual(0, result.returncode, result.stderr)
