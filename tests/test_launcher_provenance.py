"""Check which implementation each checkout entry point loads."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
LAUNCHERS = {
    "skills": "installer",
    "package_skills": "packaging",
    "changelog": "release/changelog",
    "eval_codex": "evaluation/codex",
    "team_brief": "teams/brief",
    "team_codex": "teams/codex",
    "team_coordinator": "teams/coordinator",
    "team_execution": "teams/execution",
    "team_handoff": "teams/handoff",
}

# Load without invoking the CLI. A fresh interpreter prevents cached imports
# from hiding a launcher that fails to put its own checkout first.
PROBE = """
from pathlib import Path
import runpy
import sys

sys.path.insert(0, sys.argv[1])
entry = runpy.run_path(sys.argv[2])
print(Path(entry["main"].__code__.co_filename).resolve())
"""


class LauncherProvenanceTests(unittest.TestCase):
    def test_checkout_precedes_unrelated_package_and_caller_module(self):
        with tempfile.TemporaryDirectory() as directory:
            caller = Path(directory).resolve()
            package = caller / "site-packages/toolkit"
            package.mkdir(parents=True)
            for decoy in (package / "__init__.py", caller / "toolkit.py"):
                decoy.write_text("raise ImportError('loaded decoy toolkit')\n", encoding="utf-8")

            for name, module in LAUNCHERS.items():
                launcher = ROOT / "tooling" / f"{name}.py"
                expected = ROOT / "src/toolkit" / f"{module}.py"
                for search_path in (package.parent, caller):
                    with self.subTest(launcher=name, search_path=search_path):
                        result = subprocess.run(
                            [sys.executable, "-ISB", "-c", PROBE, search_path, launcher],
                            cwd=caller, capture_output=True, text=True,
                        )
                        self.assertEqual(0, result.returncode, result.stderr)
                        self.assertEqual(expected, Path(result.stdout.strip()))
