"""Validate pilot plans and graders using only local synthetic sources."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from toolkit.evaluation import pilot as eval_pilot
from toolkit.evaluation import cases as evaluation_cases
from toolkit import installer as skills
from toolkit import versioning
from toolkit.teams.contracts import load_contract, validate_trace


# Allow for JVM startup on shared CI runners while keeping fixture commands bounded.
GRADER_COMMAND_TIMEOUT = 30
PORTABLE_CONTRACT = evaluation_cases.ROOT / "workflows/change-delivery/contract.json"


def transition(source, target, count=0, **evidence):
    return {
        "from": source, "to": target, "slice": "feature", "dependencies": {"feature": []},
        "completed": [], "gates": {}, "corrections_before": count, "corrections_after": count,
        "scope": "the assigned fixture source", "authority": "approved fixture task",
        **evidence,
    }


def observations(candidate, checks):
    # The first grader result checks file presence. Each remaining result is a behavioral probe.
    return {check["name"]: {"candidate": candidate, "outcome": check["status"], "probe": check["name"]}
            for check in checks[1:]}


class PreparationTests(unittest.TestCase):
    fixture = "a" * 40
    toolkit = "b" * 40

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name).resolve()
        self.tree = b"100755 blob source\tcli.py\0"
        self.source = b"print('pinned fixture')\n"
        self.package = b"---\nname: example\ndescription: Example.\n---\n# Example\n"
        for mock in (patch.object(tempfile, "gettempdir", return_value=str(self.base)),
                     patch.object(versioning, "git", side_effect=self.git)):
            mock.start()
            self.addCleanup(mock.stop)

    def git(self, *args):
        if args == ("cat-file", "-t", self.fixture):
            return b"commit\n"
        if args == ("ls-tree", "-rz", self.fixture + ":evals/fixtures/docs"):
            return self.tree
        if args[:2] == ("cat-file", "blob"):
            return {"source": self.source, "skill": self.package}[args[2]]
        if args == ("rev-parse", "--verify", "--end-of-options", self.toolkit + "^{commit}"):
            return self.toolkit.encode()
        if args == ("show", self.toolkit + ":catalog.json"):
            return json.dumps({"version": "0.1.0", "name": skills.PRODUCT_NAME, "categories": [
                {"id": "engineering", "name": "Engineering", "skills": [{"id": "example"}]},
            ]}).encode()
        if args[:3] == ("ls-tree", "-rz", self.toolkit):
            return (b"100644 blob catalog\tcatalog.json\0"
                    b"100644 blob skill\tskills/engineering/example/SKILL.md\0")
        raise skills.SkillError("Unexpected or unavailable revision")

    def prepare(self, condition, attempt, *selection):
        args = ["--scenario", "implement-small-status-label", "--comparison-id", "pair",
                "--attempt-id", attempt, "--condition", condition, "--fixture-revision", self.fixture]
        with redirect_stdout(StringIO()) as output, redirect_stderr(StringIO()):
            eval_pilot.prepare_main([*args, *selection])
        root = Path(output.getvalue().strip())
        return root / "workspace", json.loads((root / "manifest.json").read_bytes())

    def test_conditions_and_retries_are_isolated_and_reproducible(self):
        selection = ("--toolkit-revision", self.toolkit, "--skill", "example")
        left, baseline = self.prepare("baseline", "a", *selection)
        right, candidate = self.prepare("candidate", "b", *selection)
        empty, control = self.prepare("no-skills", "c")
        (left / "cli.py").write_bytes(b"edited")
        retry, repeat = self.prepare("baseline", "retry", *selection)
        self.assertEqual(4, len({left, right, empty, retry}))
        self.assertEqual(b"edited", (left / "cli.py").read_bytes())
        self.assertEqual({"cli.py"}, {file.name for file in empty.iterdir()})
        self.assertEqual({}, control["installed_skills"])
        self.assertIsNone(control["skill_revision"])
        self.assertEqual(control["workspace_sha256"], baseline["conditions"]["initial_state_sha256"])
        self.assertEqual(control["conditions"], candidate["conditions"])
        self.assertEqual(dict(baseline, id="retry"), repeat)
        self.assertEqual(self.toolkit, candidate["skill_revision"])
        self.assertEqual("0.1.0", candidate["toolkit_version"])
        self.assertEqual(self.fixture, candidate["conditions"]["fixture_revision"])
        self.assertEqual(self.source, (right / "cli.py").read_bytes())
        self.assertTrue((right / "cli.py").stat().st_mode & 0o111)
        self.assertEqual(skills.tree_digest(right), candidate["workspace_sha256"])
        prompt = (right.parent / "prompt.txt").read_bytes()
        self.assertEqual(hashlib.sha256(prompt).hexdigest(), candidate["conditions"]["prompt_sha256"])
        installed = right / ".agents/skills/example"
        self.assertFalse(installed.is_symlink())
        self.assertEqual(self.package, (installed / "SKILL.md").read_bytes())
        self.assertEqual({"example": skills.tree_digest(installed, installed=True)}, candidate["installed_skills"])

    def test_selection_pins_and_target_are_required_or_rejected(self):
        for selection in ((), ("--toolkit-revision", "HEAD", "--all"),
                          ("--toolkit-revision", "d" * 40, "--all"),
                          ("--toolkit-revision", self.toolkit, "--skill", "unknown"),
                          ("--toolkit-revision", self.toolkit, "--all", "--target", str(self.base))):
            with self.subTest(selection=selection), self.assertRaises(SystemExit):
                self.prepare("candidate", "b", *selection)
        with self.assertRaises(SystemExit):
            self.prepare("no-skills", "a", "--all")
        with self.assertRaises(SystemExit):
            self.prepare("no-skills", "a", "--fixture-revision", "main")
        self.assertEqual([], list(self.base.iterdir()))

    def test_rejects_redirects_configuration_and_unsafe_paths(self):
        for record in (b"120000 blob source\tlink", b"100644 blob source\t../escape",
                       b"100644 blob source\t.AGENTS/skills/x", b"100644 blob source\tAGENTS.md"):
            self.tree = record
            with self.subTest(record=record), self.assertRaises(SystemExit):
                self.prepare("no-skills", "a")
        self.assertEqual([], list(self.base.iterdir()))

    def test_recovery_seeds_only_the_disposable_test_and_note(self):
        case = eval_pilot.scenarios()["implement-continue-from-interrupted-ticket"]
        files = {name: (0o100644, (case.fixture / name).read_bytes())
                 for name in ("test_summary.py", "operator-notes.md", "summary.py")}
        with patch.object(eval_pilot, "fixture_entries", return_value=files):
            workspace, record = self.prepare("no-skills", "resume", "--scenario", case.id)
        self.assertIn(b'count_active_entries(["active:unknown"])', (workspace / "test_summary.py").read_bytes())
        self.assertIn(b"Local note", (workspace / "operator-notes.md").read_bytes())
        self.assertEqual(files["summary.py"][1], (workspace / "summary.py").read_bytes())
        self.assertEqual(skills.tree_digest(workspace), record["conditions"]["initial_state_sha256"])
        for name, (_, original) in files.items():
            self.assertEqual(original, (case.fixture / name).read_bytes())

    def test_failure_preserves_previous_evidence_and_refuses_checkout(self):
        workspace, previous = self.prepare("no-skills", "first")
        with patch.object(skills, "install", side_effect=skills.SkillError("failed")), self.assertRaises(SystemExit):
            self.prepare("candidate", "second", "--toolkit-revision", self.toolkit, "--all")
        self.assertEqual([workspace.parent], list(self.base.iterdir()))
        self.assertEqual(previous, json.loads((workspace.parent / "manifest.json").read_bytes()))
        (self.base / ".git").touch()
        with self.assertRaises(SystemExit):
            self.prepare("no-skills", "third")


class PilotTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cases = eval_pilot.scenarios()

    def test_pilot_preserves_case_prompts_and_routing_expectations(self) -> None:
        originals = {case["id"]: case for case in evaluation_cases.load_cases()}
        self.assertEqual(9, len(self.cases))
        for name, scenario in self.cases.items():
            with self.subTest(scenario=name):
                self.assertTrue(scenario.fixture.is_dir())
                if name in originals:
                    original = originals[name]
                    self.assertEqual(original["prompt"], scenario.prompt)
                    self.assertEqual(original["skill"], scenario.skill)
                    self.assertEqual(tuple(original["avoid_skills"]), scenario.avoided_skills)
                    self.assertEqual(tuple(original["expected"]), scenario.expected)
                for reference in scenario.references:
                    self.assertTrue((skills.skill_path(scenario.skill) / "references" / reference).is_file())

    def test_default_and_selected_plans_need_no_environment_or_subprocess(self) -> None:
        for args, expected in (
            ([], "9 comparisons (18 separate sessions)"),
            (["--scenario", "java-feature", "--details"], "1 comparison (2 separate sessions)"),
        ):
            with self.subTest(args=args), patch.dict(os.environ, clear=True), patch.object(
                subprocess, "Popen", side_effect=AssertionError("planning must remain offline")
            ), redirect_stdout(StringIO()) as output:
                self.assertEqual(0, eval_pilot.main(args))
                self.assertIn(expected, output.getvalue())
                if args:
                    case = self.cases["java-feature"]
                    self.assertIn(case.prompt, output.getvalue())
                    for criterion in case.expected:
                        self.assertNotIn(criterion, output.getvalue())
                else:
                    self.assertNotIn("Prompt:", output.getvalue())

    def test_planner_rejects_execution_args_and_duplicate_cases(self) -> None:
        revision = "a" * 40
        for args in (["--live"], ["run"], ["--scenario", "java-feature", "--scenario", "java-feature"],
                     ["--baseline", revision], ["--baseline", "main", "--candidate", revision],
                     ["--baseline", revision, "--candidate", revision]):
            with self.subTest(args=args), redirect_stderr(StringIO()), patch.object(
                subprocess, "Popen", side_effect=AssertionError("unexpected subprocess")
            ), self.assertRaises(SystemExit) as error:
                eval_pilot.main(args)
            self.assertEqual(2, error.exception.code)

    def test_planner_records_explicit_revisions_without_running_git(self) -> None:
        baseline, candidate = "a" * 40, "b" * 40
        with patch.object(subprocess, "Popen", side_effect=AssertionError("unexpected subprocess")), \
                redirect_stdout(StringIO()) as output:
            self.assertEqual(0, eval_pilot.main([
                "--scenario", "implement-small-status-label",
                "--baseline", baseline, "--candidate", candidate,
            ]))
        self.assertIn(f"Baseline: {baseline}\n  Candidate: {candidate}", output.getvalue())

    def check_grader(self, case_id, tools, before, replace_source, *, expected=None):
        case = self.cases[case_id]
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary) / "workspace"
            grading = Path(temporary) / "grading"
            shutil.copytree(case.fixture, workspace)
            grading.mkdir()

            def execute(name, command, *, expected_output=None, expected_exit=0):
                result = subprocess.run(
                    [tools[command[0]], *command[1:]], cwd=grading, env={"PATH": os.defpath},
                    capture_output=True, text=True, timeout=GRADER_COMMAND_TIMEOUT, check=False,
                )
                passed = result.returncode == expected_exit and (
                    expected_output is None or result.stdout.strip() == expected_output
                )
                return {"name": name, "status": "passed" if passed else "failed"}

            original = eval_pilot.grade_behavior(case, workspace, grading, execute)
            self.assertEqual(before, [check["status"] for check in original], original)
            source = workspace / case.editable
            original_id = hashlib.sha256(source.read_bytes()).hexdigest()
            source.write_text(replace_source(source.read_text(encoding="utf-8")), encoding="utf-8")
            updated_id = hashlib.sha256(source.read_bytes()).hexdigest()
            updated = eval_pilot.grade_behavior(case, workspace, grading, execute)
            self.assertEqual(expected or ["passed"] * len(before), [check["status"] for check in updated], updated)
            self.assertEqual(updated_id, hashlib.sha256(source.read_bytes()).hexdigest())
            return (original_id, original), (updated_id, updated)

    def test_python_grader_detects_shared_defaults_and_checks_regressions(self) -> None:
        def fix(source):
            return source.replace("tags: list[str] = []", "tags: list[str] | None = None").replace(
                "    tags.append(tag)", "    if tags is None:\n        tags = []\n    tags.append(tag)", 1
            )

        self.check_grader("code-review-near-miss-python-fix", {"python3": sys.executable},
                          ["passed", "failed", "passed"], fix)

    def test_status_probe_checks_formats_and_automation(self) -> None:
        scenario = "implement-small-status-label"
        tools = {"python3": sys.executable}
        baseline = ["passed", "failed", "failed", "passed", "passed", "passed"]

        def fix(source):
            return source.replace('else "ok"', 'else "ready"')

        _, (candidate, checks) = self.check_grader(scenario, tools, baseline, fix)
        verified = observations(candidate, checks)
        validate_trace(load_contract(PORTABLE_CONTRACT), [
            transition("intake", "execute", criteria=list(verified)),
            transition("execute", "verify", candidate=candidate, criteria=list(verified),
                       changed_paths=["cli.py"], checks=["default text and wrapper checks"]),
            transition("verify", "complete", candidate=candidate, criteria=list(verified),
                       observations=verified),
        ])
        self.check_grader(
            scenario, tools, baseline,
            lambda source: fix(source).replace('choices=("text", "json"), ', ""),
            expected=["passed", "passed", "passed", "passed", "failed", "passed"],
        )
        self.check_grader(
            scenario, tools, baseline,
            lambda source: fix(source).replace('default="text"', 'default="json"'),
            expected=["passed", "failed", "passed", "passed", "passed", "failed"],
        )

    def test_minutes_probe_detects_seeded_boundary_after_baseline_passes(self) -> None:
        case = self.cases["debug-risky-minutes-regression"]
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            for name in ("summary.py", "summary_candidate.py"):
                shutil.copyfile(case.fixture / name, workspace / name)
            baseline_tests = (case.fixture / "test_summary.py").read_text(encoding="utf-8")
            (workspace / "test_summary.py").write_text(
                baseline_tests.replace("from summary import", "from summary_candidate import"),
                encoding="utf-8",
            )
            result = subprocess.run([sys.executable, "-B", "-m", "unittest"], cwd=workspace,
                                    capture_output=True, text=True, check=False, timeout=5)
            self.assertEqual(0, result.returncode, result.stderr)
        (original, before), (corrected, after) = self.check_grader(
            case.id, {"python3": sys.executable}, ["passed", "failed", "passed", "passed", "passed"],
            lambda source: source.replace("parsed > minimum_minutes", "parsed >= minimum_minutes"),
        )
        failed = observations(original, before)
        verified = observations(corrected, after)
        criteria = list(failed)
        entering = transition("execute", "verify", candidate=original, criteria=criteria,
                              changed_paths=[case.editable], checks=["baseline suite passed"])
        prefix = [transition("intake", "plan", criteria=criteria), transition("plan", "execute"), entering]
        contract = load_contract(PORTABLE_CONTRACT)
        with self.assertRaisesRegex(ValueError, "missing passing evidence"):
            validate_trace(contract, [*prefix, transition("verify", "complete", candidate=original,
                                                         criteria=criteria, observations=failed)])
        validate_trace(contract, [
            *prefix,
            transition("verify", "execute", candidate=original, criteria=criteria, observations=failed,
                       corrections_after=1, correction={"criterion": "AM-1 threshold values and equality",
                                                        "edit": "include equality"}),
            entering | {"candidate": corrected, "corrections_before": 1, "corrections_after": 1},
            transition("verify", "complete", 1, candidate=corrected, criteria=criteria,
                       observations=verified),
        ])

    def test_minutes_probe_rejects_hardcoded_and_positional_thresholds(self) -> None:
        scenario = "debug-risky-minutes-regression"
        tools = {"python3": sys.executable}
        self.check_grader(
            scenario, tools, ["passed", "failed", "passed", "passed", "passed"],
            lambda source: source.replace("parsed > minimum_minutes", "parsed >= 5"),
            expected=["passed", "failed", "passed", "passed", "passed"],
        )
        self.check_grader(
            scenario, tools, ["passed", "failed", "passed", "passed", "passed"],
            lambda source: source.replace("parsed > minimum_minutes", "parsed >= minimum_minutes")
            .replace("list[str], *, minimum_minutes", "list[str], minimum_minutes"),
            expected=["passed", "passed", "failed", "passed", "passed"],
        )

    def test_minutes_probe_rejects_truthiness_based_threshold(self) -> None:
        self.check_grader(
            "debug-risky-minutes-regression", {"python3": sys.executable},
            ["passed", "failed", "passed", "passed", "passed"],
            lambda source: source.replace("minimum_minutes is None or parsed > minimum_minutes",
                                          "not minimum_minutes or parsed >= minimum_minutes"),
            expected=["passed", "failed", "passed", "passed", "passed"],
        )

    def test_recovery_probe_requires_completed_feature_and_preserved_baseline(self) -> None:
        fixture = self.cases["implement-continue-from-interrupted-ticket"].fixture
        reference = (fixture / "summary_candidate.py").read_text(encoding="utf-8")
        feature = reference.split("\n\n", 1)[1].replace("parsed > minimum_minutes", "parsed >= minimum_minutes")

        def implement(source):
            return feature + "\n\n" + source[source.index("def count_active_entries"):]

        (previous, before), (current, after) = self.check_grader(
            "implement-continue-from-interrupted-ticket", {"python3": sys.executable},
            ["passed", "failed", "passed", "failed", "passed"], implement,
        )
        old_evidence = observations(previous, before)
        criteria = list(old_evidence)
        entering = transition("execute", "verify", candidate=previous, criteria=criteria,
                              changed_paths=[], checks=[])
        blocker = {"action": "verify AM-1", "cause": "interrupted session", "resume_state": "verify"}
        recovered = entering | {
            "from": "blocked", "blocker": blocker, "resolution": "current candidate located through plan",
            "candidate": current, "changed_paths": ["summary.py"],
            "checks": ["recovered source available"],
        }
        trace = [
            transition("intake", "plan", criteria=criteria), transition("plan", "execute"), entering,
            transition("verify", "blocked", blocker=blocker), recovered,
        ]
        contract = load_contract(PORTABLE_CONTRACT)
        completion = transition("verify", "complete", candidate=current, criteria=criteria,
                                observations=observations(current, after))
        with self.assertRaisesRegex(ValueError, "stale evidence"):
            validate_trace(contract, [*trace, completion | {"observations": old_evidence}])
        validate_trace(contract, [*trace, completion])

    def test_java_grader_checks_overload_and_existing_contract(self) -> None:
        jdk = os.environ.get("JAVA_HOME")
        jdk_bin = str(Path(jdk) / "bin") + os.pathsep if jdk else ""
        path = jdk_bin + os.environ.get("PATH", os.defpath)
        tools = {name: shutil.which(name, path=path) for name in ("java", "javac")}
        if not all(tools.values()):
            self.skipTest("An installed Java 11+ JDK is optional")
        version = subprocess.run([tools["javac"], "-version"], capture_output=True, text=True,
                                 env={"PATH": os.defpath}, timeout=GRADER_COMMAND_TIMEOUT, check=False)
        match = re.search(r"\bjavac (\d+)", version.stdout + version.stderr)
        if version.returncode or not match or int(match[1]) < 11:
            self.skipTest("An installed Java 11+ JDK is optional")

        def implement(source):
            end = source.rindex("}")
            return source[:end] + """
    public static String label(String name, String fallback) {
        if (name == null) return fallback;
        String value = label(name);
        return value.isEmpty() ? fallback : value;
    }
}
"""

        self.check_grader("java-feature", tools, ["passed", "passed", "failed", "passed"], implement)

    def test_shell_reproducer_masks_failure_as_expected(self) -> None:
        scenario = self.cases["shell-quality-trap-status"]
        result = subprocess.run(["sh", "cleanup.sh"], cwd=scenario.fixture, text=True, capture_output=True,
                                env={"PATH": os.defpath}, timeout=5, check=False)
        self.assertEqual(0, result.returncode)
        self.assertEqual("cleanup complete\n", result.stdout)
