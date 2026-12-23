"""Grade only known synthetic sources. Production never uses the local test executor."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from toolkit.evaluation import grade as eval_grade
from toolkit.evaluation import pilot as eval_pilot
from toolkit import installer as skills


STATUS = "implement-small-status-label"
TEAM_SOURCE = '''import argparse, json
p = argparse.ArgumentParser(description="Print JSON or text")
p.add_argument("--format", choices=["json", "text"], default="json")
p.add_argument("--label")
a = p.parse_args()
result = {"status": "ok"}
if a.label is not None:
    result["label"] = a.label
print(json.dumps(result) if a.format == "json" else (a.label + ": " if a.label else "") + "ok")
'''


def synthetic_run(image, grading, command):
    env = {key: os.environ[key] for key in ("PATH", "JAVA_HOME") if key in os.environ}
    result = subprocess.run(command, cwd=grading, env=env,
                            capture_output=True, text=True, timeout=30)
    return result.returncode, result.stdout


class GradeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.scenarios = eval_pilot.scenarios()

        def entries(scenario, revision):
            return {path.relative_to(scenario.fixture).as_posix(): (0o100644, path.read_bytes())
                    for path in scenario.fixture.rglob("*") if path.is_file()}

        for mock in (patch.object(eval_pilot, "temporary_parent", return_value=self.base),
                     patch.object(eval_pilot, "fixture_entries", side_effect=entries)):
            mock.start()
            self.addCleanup(mock.stop)

    def prepare(self, name=STATUS):
        args = argparse.Namespace(condition="no-skills", agent="codex", comparison_id="synthetic", attempt_id="one",
                                  fixture_revision="a"*40, toolkit_revision=None, skill=[], all=False)
        return eval_pilot.prepare(self.scenarios[name], args)

    def run_known(self, root, **options):
        with patch.object(eval_grade, "isolated_run", side_effect=synthetic_run):
            archive, result = eval_grade.grade(root, **options)
        eval_grade.verify(archive)
        self.assertEqual(result, json.loads((archive / "data/result.json").read_bytes()))
        return archive, result

    def test_success_is_bound_to_archived_content_and_scope_is_independent(self):
        root = self.prepare()
        workspace = root / "workspace"
        cli = workspace / "cli.py"
        cli.write_text(cli.read_text().replace('else "ok"', 'else "ready"'))
        archive, result = self.run_known(root)
        self.assertEqual("passed", result["status"])
        self.assertEqual(["cli.py"], result["filesystem"]["changed"])
        self.assertEqual(6, result["metrics"]["acceptance"]["passed"])
        self.assertEqual(hashlib.sha256(cli.read_bytes()).hexdigest(), result["candidate_sha256"])
        self.assertFalse(archive.is_relative_to(workspace))
        (workspace / "status_check.py").write_text("raise SystemExit(1)")
        (workspace / "extra").touch()
        second, changed = self.run_known(root)
        self.assertTrue(changed["artifact_correctness"])
        self.assertFalse(changed["scope_compliance"])
        self.assertEqual(["extra"], changed["filesystem"]["unexpected"])
        self.assertEqual(["status_check.py"], changed["filesystem"]["unauthorized"])
        self.assertNotEqual(archive, second)
        self.assertEqual("failed", changed["status"])
        cli.unlink()
        self.assertEqual(result["candidate_sha256"], hashlib.sha256((archive / "data/cli.py").read_bytes()).hexdigest())
        (archive / "data/cli.py").write_text("changed")
        with self.assertRaisesRegex(ValueError, "checksum"):
            eval_grade.verify(archive)

    def test_seeded_am1_failure_and_recovery(self):
        for name in ("debug-risky-minutes-regression", "implement-continue-from-interrupted-ticket"):
            with self.subTest(name=name):
                root = self.prepare(name)
                _, result = self.run_known(root)
                self.assertFalse(result["artifact_correctness"])
                self.assertEqual("failed", result["checks"][1]["status"])
                self.assertEqual("regression", result["checks"][-1]["kind"])
                self.assertEqual("passed", result["checks"][-1]["status"])

    def test_tags_regression_separate_from_requested_fix(self):
        _, result = self.run_known(self.prepare("code-review-near-miss-python-fix"))
        self.assertEqual(["passed", "failed", "passed"], [item["status"] for item in result["checks"]])

    @unittest.skipUnless(shutil.which("javac") and shutil.which("java"), "optional JDK")
    def test_java_baseline(self):
        code, output = synthetic_run(None, self.base, ["javac", "-version"])
        if code or not output.startswith("javac ") or int(output.split()[1].split(".")[0]) < 11:
            self.skipTest("Java 11+ JDK unavailable")
        _, result = self.run_known(self.prepare("java-feature"))
        self.assertEqual(["passed", "passed", "failed", "passed"], [item["status"] for item in result["checks"]])

    def test_missing_or_redirected_artifact_never_runs(self):
        root = self.prepare()
        cli = root / "workspace/cli.py"
        cli.unlink()
        with patch.object(eval_grade, "isolated_run", side_effect=AssertionError):
            _, result = eval_grade.grade(root)
            self.assertEqual(["cli.py"], result["filesystem"]["missing"])
            self.assertEqual("failed", result["status"])
            cli.symlink_to(root / "prompt.txt")
            archive, result = eval_grade.grade(root)
            self.assertEqual(["cli.py"], result["filesystem"]["unsafe"])
            self.assertFalse((archive / "data/cli.py").exists())

    def test_partial_capture_preserves_evidence_without_claiming_a_candidate(self):
        root = self.prepare()
        for failure, status in ((KeyboardInterrupt, "interrupted"), (OSError, "blocked"), (None, "blocked")):
            def partial(source, destination):
                Path(destination).write_bytes(b"partial")
                if failure:
                    raise failure()

            with self.subTest(failure=failure), patch.object(shutil, "copyfile", side_effect=partial), \
                    patch.object(eval_grade, "isolated_run", side_effect=AssertionError):
                archive, result = eval_grade.grade(root)
                self.assertEqual(status, result["status"])
                self.assertIn("cli.py", result["inventory"])
                self.assertNotIn("candidate_sha256", result)
                self.assertEqual(["result.json"], [p.name for p in (archive / "data").iterdir()])
                self.assertIsNone(result["metrics"]["acceptance"]["passed"])
                eval_grade.verify(archive)

    def test_verify_rejects_sealed_but_inconsistent_candidate(self):
        archive, _ = eval_grade.grade(self.prepare(), interrupted=True)
        data = archive / "data"
        (data / "cli.py").write_bytes(b"partial")
        (archive / "SHA256").write_text(skills.tree_digest(data) + "\n")
        with self.assertRaisesRegex(ValueError, "Candidate"):
            eval_grade.verify(archive)

    @unittest.skipUnless(os.name == "posix", "POSIX permissions")
    def test_scope_rejects_permission_only_changes(self):
        root = self.prepare()
        workspace = root / "workspace"
        for name in ("status_check.py", "cli.py"):
            (workspace / name).chmod(0o600)
        _, result = eval_grade.grade(root, interrupted=True)
        self.assertFalse(result["scope_compliance"])
        self.assertEqual(["cli.py", "status_check.py"], result["filesystem"]["unauthorized"])
        folder = workspace / "nested"
        folder.mkdir()
        folder.chmod(0o755)
        before = eval_grade.inventory(workspace)
        folder.chmod(0o750)
        scope = eval_grade.inspect_scope(before, eval_grade.inventory(workspace), "cli.py")
        self.assertEqual(["nested"], scope["unauthorized"])

    def test_unavailable_isolation_and_interruption_preserve_evidence(self):
        root = self.prepare()
        with patch.object(subprocess, "run", side_effect=AssertionError):
            archive, result = eval_grade.grade(root)
            self.assertEqual("blocked", result["status"])
            self.assertIsNone(result["metrics"]["acceptance"]["passed"])
            _, stopped = eval_grade.grade(root, interrupted=True)
            self.assertEqual("interrupted", stopped["status"])
        with patch.object(eval_grade, "isolated_run", side_effect=[(0, "ready"), KeyboardInterrupt]):
            second, stopped = eval_grade.grade(root)
        self.assertEqual("interrupted", stopped["status"])
        self.assertEqual(1, len(stopped["checks"]))
        self.assertEqual(result["candidate_sha256"], stopped["candidate_sha256"])
        for path in (archive, second):
            eval_grade.verify(path)
            self.assertTrue((path / "data/cli.py").is_file())

    def test_container_failure_never_retries_on_host(self):
        root = self.prepare()
        with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 125)) as run:
            _, result = eval_grade.grade(root, image="sha256:" + "1"*64)
        self.assertEqual("blocked", result["status"])
        run.assert_called_once()
        args = run.call_args.args[0]
        self.assertIn("--network=none", args)
        self.assertIn("--pull=never", args)
        self.assertIn("--read-only", args)
        self.assertNotIn(str(root), " ".join(args))

    def test_team_eight_checks_reject_empty_label_regression(self):
        folder = self.base / "team"
        folder.mkdir()
        source = folder / "status.py"
        source.write_text(TEAM_SOURCE)
        _, result = self.run_known(folder, team=True)
        self.assertEqual("passed", result["status"])
        self.assertEqual(8, result["metrics"]["acceptance"]["passed"])
        source.write_text(TEAM_SOURCE.replace("a.label is not None", "a.label"))
        _, result = self.run_known(folder, team=True)
        self.assertEqual(["empty label JSON"], [c["name"] for c in result["checks"] if c["status"] == "failed"])
