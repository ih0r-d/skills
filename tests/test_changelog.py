"""Verify git-cliff rendering ranges and toolkit changelog membership."""

from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from toolkit.release import changelog
from toolkit.release import candidate as release_candidate
from toolkit import installer as skills
from toolkit import versioning


class ChangelogTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        root = patch.object(skills, "REPOSITORY", self.root)
        root.start()
        self.addCleanup(root.stop)
        env = patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                                      "GIT_AUTHOR_NAME": "Changelog Fixture", "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
                                      "GIT_COMMITTER_NAME": "Changelog Fixture",
                                      "GIT_COMMITTER_EMAIL": "fixture@example.invalid"})
        env.start()
        self.addCleanup(env.stop)
        versioning.git("init", "-q")
        (self.root / "skills/first/alpha").mkdir(parents=True)
        (self.root / "skills/first/alpha/SKILL.md").write_text("Initial alpha\n")
        (self.root / "cliff.toml").write_bytes(changelog.CONFIG.read_bytes())
        self.first = self.record("feat(alpha): add alpha @fixture")
        (self.root / "skills/next").mkdir()
        versioning.git("mv", "skills/first/alpha", "skills/next/alpha")
        self.move = self.record("refactor(alpha): relocate alpha")
        (self.root / "skills/next/alpha/examples.txt").write_text("An example\n")
        self.revision = self.record("fix(alpha): add example")
        versioning.git("tag", "v0.1.0", self.move)
        versioning.git("tag", "alpha/v0.1.0", self.move)
        (self.root / "README.md").write_text("Development notes\n")
        self.head = self.record("docs: later change")
        (self.root / "README.md").write_text("Formatted development notes\n")
        self.noise = self.record("chore: format Markdown")
        (self.root / "README.md").write_text("Adjusted validation notes\n")
        self.noise = self.record("ci: tune validation gate")

    def record(self, message: str) -> str:
        versioning.git("add", ".")
        versioning.git("commit", "-qm", message)
        return versioning.git("rev-parse", "HEAD").decode().strip()

    def test_cli_preserves_committed_changelog_without_regenerating_history(self) -> None:
        path = self.root / "CHANGELOG.md"
        original = "# Changelog\n\n## v0.1.0\n\n- Initial toolkit\n"
        path.write_text(original)
        revision = self.record("docs: summarize initial toolkit")
        path.write_text("# Changelog\n")
        with (patch.object(sys, "argv", ["changelog.py", "--rev", revision]),
              patch.object(changelog, "render_changes") as render, redirect_stdout(StringIO())):
            self.assertEqual(0, changelog.main())
        render.assert_not_called()
        self.assertEqual(original, path.read_text())

    def test_git_cliff_command_uses_resolved_range_and_historical_paths(self) -> None:
        real_run = subprocess.run

        def run_command(command, **kwargs):
            if command[0] == "git-cliff":
                return subprocess.CompletedProcess(command, 0, "notes")
            return real_run(command, **kwargs)

        with patch.object(changelog.subprocess, "run", side_effect=run_command) as run:
            self.assertEqual("notes", changelog.render_changes(self.revision, self.first, skill="alpha",
                                                               path="skills/next/alpha"))
        command = run.call_args.args[0]
        self.assertIn("--no-exec", command)
        self.assertIn("--offline", command)
        self.assertIn("skills/first/alpha/**", command)
        self.assertIn("skills/next/alpha/**", command)
        self.assertEqual(f"{self.first}..{self.revision}", command[-1])

    @unittest.skipUnless(shutil.which("git-cliff"), "git-cliff integration tool is unavailable")
    def test_git_cliff_ignores_coincident_bare_tags_and_honors_historical_bound(self) -> None:
        rendered = changelog.render_changes(self.revision, None, skill="alpha", path="skills/next/alpha")
        self.assertIn("add alpha (at)fixture", rendered)
        self.assertIn("relocate alpha", rendered)
        self.assertIn("add example", rendered)
        self.assertNotIn("later change", rendered)
        toolkit = changelog.render_changes(self.head, self.first)
        self.assertIn("later change", toolkit)
        self.assertNotIn("add alpha", toolkit)
        public = changelog.render_changes(self.noise, self.first)
        self.assertNotIn("format Markdown", public)
        self.assertNotIn("tune validation gate", public)
        self.assertNotIn("### Maintenance", public)

    @unittest.skipUnless(shutil.which("git-cliff"), "git-cliff integration tool is unavailable")
    def test_committed_fallback_includes_breaking_notes_and_filters_maintenance(self) -> None:
        config = self.root / "cliff.toml"
        (self.root / "README.md").write_text("Adjusted workflow fixture\n")
        self.record("fix(ci): repair runner setup")
        (self.root / "README.md").write_text("New option spelling\n")
        revision = self.record("feat(cli)!: rename the option\n\nBREAKING CHANGE: use the new flag")
        config.write_text("invalid working-tree configuration")
        with patch.object(changelog, "CONFIG", config):
            notes = changelog.render_changes(revision, self.first)
            self.assertEqual(notes, changelog.render_changes(revision, self.first))
        self.assertIn("**BREAKING:** rename the option", notes)
        self.assertIn("use the new flag", notes)
        self.assertNotIn("repair runner setup", notes)
        self.assertNotIn("tune validation gate", notes)
        self.assertNotIn("add alpha", notes)

    def test_duplicate_and_empty_curation_fails_before_preparation(self) -> None:
        for notes in ("", "- Change the default.\n- Change the\n  default.", "Freeform release note"):
            with self.subTest(notes=notes), self.assertRaises(skills.SkillError):
                release_candidate.unreleased_notes(f"# Changelog\n\n## Unreleased\n\n{notes}\n")
