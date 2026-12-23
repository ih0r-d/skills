"""Tests for offline, safe skill installation."""

from __future__ import annotations

import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from toolkit import installer as skills

COMMAND = [sys.executable, str(ROOT / "tooling/skills.py")]


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(COMMAND + list(args), capture_output=True, text=True, check=False, timeout=10)


class InstallerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.project = Path(self.directory.name).resolve() / "project with spaces"
        self.project.mkdir()
        self.target = self.project / ".agents/skills/review-code"

    def args(self, *args: str) -> tuple[str, ...]:
        return ("--agent", "codex", "--target", str(self.project), "--skill", "review-code", *args)

    def test_skill_validation(self) -> None:
        completed = run_cli("validate")
        self.assertEqual(0, completed.returncode, completed.stderr)

    def test_compatibility_guide_installer_examples_use_the_current_cli(self) -> None:
        guide = (ROOT / "docs/compatibility.md").read_text(encoding="utf-8").replace("\\\n", " ")
        installer = guide.split("## Python installer\n", 1)[1].split("## Migrating to v2\n", 1)[0]
        examples = re.findall(r"^python3 (\S+/skills\.py) (.+)$", installer, re.MULTILINE)
        self.assertEqual(5, len(examples))
        home = self.project.parent / "home"
        home.mkdir()
        for script, example in examples:
            with self.subTest(example=example):
                script = script.removeprefix("/tmp/skills/")
                script = script.removeprefix(".tooling/skills/")
                self.assertEqual("tooling/skills.py", script)
                args = [part if part != "$PWD" else str(self.project) for part in shlex.split(example)]
                if args[0] != "list":
                    self.assertIn("--dry-run", args)
                result = subprocess.run(
                    COMMAND + args, cwd=self.project, env={**os.environ, "HOME": str(home)},
                    capture_output=True, text=True, check=False, timeout=10,
                )
                self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual([], list(self.project.iterdir()))
        self.assertEqual([], list(home.iterdir()))

    def test_each_skill_installs_alone_with_complete_resources_in_both_modes(self) -> None:
        for name in skills.available_skills():
            source = skills.skill_path(name)
            expected = {path.relative_to(source): path for path in source.rglob("*")}
            for mode in ("copy", "symlink"):
                with self.subTest(skill=name, mode=mode):
                    args = ("--agent", "all", "--target", str(self.project), "--skill", name)
                    result = run_cli("install", *args, "--mode", mode)
                    self.assertEqual(0, result.returncode, result.stderr)
                    for agent in (".agents", ".claude"):
                        target = self.project / agent / "skills" / name
                        self.assertEqual([name], sorted(path.name for path in target.parent.iterdir()))
                        self.assertEqual(mode == "symlink", target.is_symlink())
                        if mode == "symlink":
                            self.assertEqual(os.path.relpath(source, target.parent), os.readlink(target))
                        self.assertEqual(set(expected), {path.relative_to(target) for path in target.rglob("*")
                                                         if path != target / skills.MARKER})
                        for relative, original in expected.items():
                            installed = target / relative
                            if original.is_file():
                                self.assertEqual(original.read_bytes(), installed.read_bytes(), str(relative))
                            else:
                                self.assertTrue(installed.is_dir(), str(relative))

                    if mode == "copy":
                        standalone = self.project / "standalone" / name
                        standalone.parent.mkdir(exist_ok=True)
                        shutil.copytree(target, standalone, ignore=shutil.ignore_patterns(skills.MARKER))
                        self.assertEqual([], skills.validate_skill(standalone))
                    removed = run_cli("uninstall", *args)
                    self.assertEqual(0, removed.returncode, removed.stderr)

    def test_general_engineering_skills_install_and_uninstall_for_both_agents(self) -> None:
        names = ("review-code", "implement")
        listing = run_cli("list")
        self.assertEqual(0, listing.returncode, listing.stderr)
        self.assertTrue(set(names) <= set(listing.stdout.splitlines()))
        args = ("--agent", "all", "--target", str(self.project), "--skill", ",".join(names))
        for mode in ("symlink", "copy"):
            with self.subTest(mode=mode):
                installed = run_cli("install", *args, "--mode", mode)
                self.assertEqual(0, installed.returncode, installed.stderr)
                targets = [self.project / path / name for path in (".agents/skills", ".claude/skills")
                           for name in names]
                for target in targets:
                    manifest = target / "SKILL.md"
                    self.assertEqual(mode == "symlink", target.is_symlink())
                    self.assertEqual(skills.skill_path(target.name).joinpath("SKILL.md").read_bytes(),
                                     manifest.read_bytes())
                removed = run_cli("uninstall", *args)
                self.assertEqual(0, removed.returncode, removed.stderr)
                self.assertFalse(any(os.path.lexists(target) for target in targets))

    def test_retired_packages_leave_catalog_but_support_explicit_uninstall(self) -> None:
        retired = ("author-skills", "evaluate-skills", "manage-agent-context")
        args = ("--agent", "all", "--target", str(self.project))
        listing = run_cli("list")
        self.assertEqual(0, listing.returncode, listing.stderr)
        self.assertTrue(set(retired).isdisjoint(listing.stdout.splitlines()))
        paths = []
        for name in retired:
            source = self.project.parent / "old-snapshot" / name
            source.mkdir(parents=True)
            (source / "SKILL.md").write_text(f"Historical fixture for {name}\n", encoding="utf-8")
            copied = self.project / ".claude/skills" / name
            skills.install(source, copied, "copy", skills.tree_digest(source))
            linked = self.project / ".agents/skills" / name
            linked.parent.mkdir(parents=True, exist_ok=True)
            original_path = skills.SKILLS / "ai-engineering" / name
            linked.symlink_to(os.path.relpath(original_path, linked.parent), target_is_directory=True)
            self.assertFalse(linked.exists())
            paths.extend((linked, copied))
        selection = (*args, "--skill", ",".join(retired))
        self.assertNotEqual(0, run_cli("install", *selection, "--dry-run").returncode)
        for command in ("install", "uninstall"):
            defaults = run_cli(command, *args, "--all", "--dry-run")
            self.assertEqual(0, defaults.returncode, defaults.stderr)
            self.assertTrue(all(name not in defaults.stdout for name in retired))
        preview = run_cli("uninstall", *selection, "--dry-run")
        self.assertEqual(0, preview.returncode, preview.stderr)
        self.assertTrue(all(os.path.lexists(path) for path in paths))
        removed = run_cli("uninstall", *selection)
        self.assertEqual(0, removed.returncode, removed.stderr)
        self.assertFalse(any(os.path.lexists(path) for path in paths))

    def test_retired_uninstall_preserves_modified_copies_and_unmanaged_paths(self) -> None:
        name = "evaluate-skills"
        source = self.project.parent / name
        source.mkdir()
        (source / "SKILL.md").write_text("Historical fixture\n", encoding="utf-8")
        copied = self.project / ".agents/skills" / name
        skills.install(source, copied, "copy", skills.tree_digest(source))
        unmanaged = self.project / ".claude/skills" / name
        unmanaged.mkdir(parents=True)
        (unmanaged / "SKILL.md").write_text("Local user content\n", encoding="utf-8")
        args = ("--target", str(self.project), "--skill", name)
        conflict = run_cli("uninstall", *args, "--agent", "all")
        self.assertIn("unmanaged", conflict.stderr)
        self.assertNotEqual(0, conflict.returncode)
        self.assertTrue((copied / skills.MARKER).is_file())
        (copied / "SKILL.md").write_text("Local edit\n", encoding="utf-8")
        conflict = run_cli("uninstall", *args, "--agent", "codex")
        self.assertIn("local changes", conflict.stderr)
        self.assertNotEqual(0, conflict.returncode)
        self.assertEqual("Local edit\n", (copied / "SKILL.md").read_text(encoding="utf-8"))
        self.assertEqual("Local user content\n", (unmanaged / "SKILL.md").read_text(encoding="utf-8"))

    def test_bundled_script_and_asset_survive_copy_and_symlink_installation(self) -> None:
        for mode in ("symlink", "copy"):
            with self.subTest(mode=mode):
                args = ("--agent", "codex", "--target", str(self.project), "--skill", "manage-git",
                        "--mode", mode)
                installed = run_cli("install", *args)
                self.assertEqual(0, installed.returncode, installed.stderr)
                target = self.project / ".agents/skills/manage-git"
                script = target / "scripts/validate-commit.py"
                self.assertTrue(script.is_file())
                self.assertTrue(script.stat().st_mode & 0o111)
                check = subprocess.run(
                    [str(script), "--message", "feat: installed script works"],
                    capture_output=True, text=True, check=False, timeout=10,
                )
                self.assertEqual(0, check.returncode, check.stderr)
                self.assertIn("valid", check.stdout)
                uninstall = ("--agent", "codex", "--target", str(self.project), "--skill", "manage-git")
                self.assertEqual(0, run_cli("uninstall", *uninstall).returncode)

        args = ("--agent", "codex", "--target", str(self.project), "--skill", "design-system",
                "--mode", "copy")
        installed = run_cli("install", *args)
        self.assertEqual(0, installed.returncode, installed.stderr)
        asset = self.project / ".agents/skills/design-system/assets/adr-template.md"
        self.assertTrue(asset.is_file())
        uninstall = ("--agent", "codex", "--target", str(self.project), "--skill", "design-system")
        self.assertEqual(0, run_cli("uninstall", *uninstall).returncode)

    def test_migrates_legacy_flat_symlinks_and_removes_dangling_legacy_link(self) -> None:
        source = skills.skill_path("review-code")
        legacy_source = skills.SKILLS / "review-code"
        legacy_target = os.path.relpath(legacy_source, start=self.target.parent)
        self.target.parent.mkdir(parents=True, exist_ok=True)
        self.target.symlink_to(legacy_target, target_is_directory=True)
        self.assertFalse(self.target.exists())

        installed = run_cli("install", *self.args())
        self.assertEqual(0, installed.returncode, installed.stderr)
        self.assertIn("MIGRATED", installed.stdout)
        self.assertEqual(os.path.relpath(source, start=self.target.parent), os.readlink(self.target))
        self.assertTrue((self.target / "SKILL.md").is_file())
        removed = run_cli("uninstall", *self.args())
        self.assertEqual(0, removed.returncode, removed.stderr)
        self.assertFalse(os.path.lexists(self.target))

    def test_legacy_python_entrypoint_matches_current_cli(self) -> None:
        for args, status in (
            (("list",), 0),
            (("install", *self.args("--mode", "copy", "--dry-run")), 0),
            (("uninstall", *self.args("--dry-run")), 0),
            (("install", "--agent", "codex"), 2),
        ):
            current = run_cli(*args)
            self.assertEqual(status, current.returncode)
            for directory in (".scripts", "scripts"):
                with self.subTest(directory=directory, args=args):
                    command = [sys.executable, str(ROOT / directory / "skills.py"), *args]
                    result = subprocess.run(command, cwd=self.project, capture_output=True,
                                            text=True, check=False, timeout=10)
                    self.assertEqual((current.returncode, current.stdout, current.stderr),
                                     (result.returncode, result.stdout, result.stderr))
        self.assertFalse((self.project / ".agents").exists())

    def test_legacy_symlink_migration_dry_run_leaves_link_untouched(self) -> None:
        name = "review-code"
        link = self.project / ".agents/skills" / name
        legacy_target = os.path.relpath(skills.SKILLS / name, link.parent)
        link.parent.mkdir(parents=True)
        link.symlink_to(legacy_target, target_is_directory=True)
        args = ("--agent", "codex", "--target", str(self.project), "--skill", name, "--dry-run")
        result = run_cli("install", *args)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(legacy_target, os.readlink(link))
        self.assertIn("DRY RUN migrate", result.stdout)

    @unittest.skipUnless(shutil.which("bash"), "Bash is required for the shell wrappers")
    def test_wrappers_resolve_their_checkout_with_cdpath_set(self) -> None:
        lookup = self.project.parent / "cdpath"
        for directory in (".scripts", "scripts"):
            (lookup / directory).mkdir(parents=True)
            for script, args, status, message in (
                ("validate.sh", (), 0, "PASS:"),
                ("install.sh", self.args("--dry-run"), 0, "DRY RUN install"),
                ("install.sh", self.args(), 0, "INSTALLED"),
                ("uninstall.sh", self.args("--dry-run"), 0, "DRY RUN remove"),
                ("uninstall.sh", self.args(), 0, "REMOVED"),
                ("install.sh", ("--agent", "unknown"), 2, "invalid choice"),
            ):
                with self.subTest(directory=directory, script=script, args=args):
                    result = subprocess.run(
                        [f"{directory}/{script}", *args],
                        cwd=ROOT,
                        env={**os.environ, "CDPATH": str(lookup)},
                        capture_output=True,
                        text=True,
                        check=False,
                        timeout=10,
                    )
                    self.assertEqual(status, result.returncode, result.stderr)
                    self.assertIn(message, result.stdout if status == 0 else result.stderr)
                    if "--dry-run" in args:
                        self.assertEqual(script == "uninstall.sh", self.target.is_symlink())
        self.assertFalse(os.path.lexists(self.target))

    def test_symlink_installation_is_relative_and_reversible(self) -> None:
        installed = run_cli("install", *self.args())
        self.assertEqual(0, installed.returncode, installed.stderr)
        link = self.project / ".agents/skills/review-code"
        self.assertTrue(link.is_symlink())
        self.assertFalse(link.readlink().is_absolute())
        self.assertTrue((link / "SKILL.md").is_file())
        self.assertEqual(0, run_cli("install", *self.args()).returncode)
        self.assertEqual(0, run_cli("uninstall", *self.args()).returncode)
        self.assertFalse(link.exists())

    def test_copy_installation_is_reversible(self) -> None:
        result = run_cli("install", *self.args("--mode", "copy"))
        self.assertEqual(0, result.returncode, result.stderr)
        target = self.project / ".agents/skills/review-code"
        self.assertTrue(target.is_dir())
        self.assertFalse(target.is_symlink())
        marker = json.loads((target / ".engineering-agent-skills.json").read_text())
        self.assertEqual("review-code", marker["skill"])
        self.assertEqual(1, marker["format"])
        self.assertTrue((target / "references/java/boundaries.md").is_file())
        repeated = run_cli("install", *self.args("--mode", "copy"))
        self.assertEqual(0, repeated.returncode, repeated.stderr)
        self.assertIn("SKIP", repeated.stdout)
        preview = run_cli("uninstall", *self.args("--dry-run"))
        self.assertEqual(0, preview.returncode, preview.stderr)
        self.assertIn("DRY RUN remove", preview.stdout)
        self.assertTrue(target.is_dir())
        self.assertEqual(0, run_cli("uninstall", *self.args()).returncode)
        self.assertEqual(0, run_cli("uninstall", *self.args()).returncode)
        self.assertFalse(target.exists())

    def test_offline_copy_accepts_standard_optional_frontmatter(self) -> None:
        checkout = self.project.parent / "checkout"
        source = checkout / "software-engineering/sample-skill"
        source.mkdir(parents=True)
        catalog_file = checkout / "catalog.json"
        catalog_file.write_text(json.dumps({
            "name": "engineering-agent-skills", "version": "0.1.0",
            "categories": [{"id": "software-engineering", "name": "Software Engineering",
                            "skills": [{"id": "sample-skill"}]}],
        }), encoding="utf-8")
        manifest = ("---\nname: sample-skill\ndescription: >-\n  Review sample changes.\n"
                    "compatibility: Requires Git\nmetadata: {author: 'Example team'}\n"
                    "allowed-tools: Read\n---\n# Instructions\n")
        (source / "SKILL.md").write_text(manifest, encoding="utf-8")
        args = ["--agent", "codex", "--target", str(self.project), "--skill", source.name]
        with patch.object(skills, "SKILLS", checkout), patch.object(skills, "CATALOG", catalog_file), redirect_stdout(io.StringIO()):
            skills.apply_selection(skills.create_parser().parse_args(["install", *args, "--mode", "copy"]))
            target = self.target.with_name(source.name)
            self.assertEqual(manifest, (target / "SKILL.md").read_text(encoding="utf-8"))
            skills.apply_selection(skills.create_parser().parse_args(["uninstall", *args]))
        self.assertFalse(target.exists())

    def test_unmanaged_files_are_never_overwritten_or_deleted(self) -> None:
        target = self.project / ".agents/skills/review-code"
        target.mkdir(parents=True)
        (target / "SKILL.md").write_text("User content\n", encoding="utf-8")
        self.assertNotEqual(0, run_cli("install", *self.args()).returncode)
        self.assertNotEqual(0, run_cli("uninstall", *self.args()).returncode)
        self.assertEqual("User content\n", (target / "SKILL.md").read_text())

    def test_dry_run_makes_no_changes(self) -> None:
        result = run_cli("install", *self.args("--dry-run"))
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertFalse((self.project / ".agents").exists())

    def test_selective_install_and_removal_preserve_consumer_instructions(self) -> None:
        consumer_files = {
            "AGENTS.md": b"# Consumer Codex instructions\n",
            "CLAUDE.md": b"# Consumer Claude instructions\n",
            ".claude/CLAUDE.md": b"# Consumer local configuration\n",
            "README.md": b"# Consumer project\n",
        }
        for relative, content in consumer_files.items():
            path = self.project / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)

        manifest = skills.skill_path("review-code").joinpath("SKILL.md").read_bytes()
        args = ("--agent", "all", "--target", str(self.project), "--skill", "review-code")
        for mode in ("symlink", "copy"):
            with self.subTest(mode=mode):
                installed = run_cli("install", *args, "--mode", mode)
                self.assertEqual(0, installed.returncode, installed.stderr)
                for relative in (".agents/skills", ".claude/skills"):
                    directory = self.project / relative
                    self.assertEqual(["review-code"], sorted(entry.name for entry in directory.iterdir()))
                    skill = directory / "review-code"
                    self.assertEqual(mode == "symlink", skill.is_symlink())
                    self.assertEqual(manifest, (skill / "SKILL.md").read_bytes())
                for relative, content in consumer_files.items():
                    self.assertEqual(content, (self.project / relative).read_bytes())

                removed = run_cli("uninstall", *args)
                self.assertEqual(0, removed.returncode, removed.stderr)
                for relative, content in consumer_files.items():
                    self.assertEqual(content, (self.project / relative).read_bytes())

    def test_unknown_skill_is_rejected(self) -> None:
        result = run_cli("install", "--agent", "codex", "--target", str(self.project), "--skill", "missing-quality")
        self.assertNotEqual(0, result.returncode)
        self.assertFalse((self.project / ".agents").exists())

    def test_conflict_preflights_both_agents_and_all_selected_skills(self) -> None:
        conflict = self.project / ".claude/skills/implement"
        conflict.parent.mkdir(parents=True)
        conflict.write_text("unrelated file")
        args = ("--agent", "all", "--target", str(self.project),
                "--skill", "implement,review-code", "--skill", "review-code")
        for options in ((), ("--dry-run",)):
            with self.subTest(options=options):
                result = run_cli("install", *args, *options)
                self.assertEqual(2, result.returncode, result.stderr)
                self.assertIn(str(conflict.resolve()), result.stderr)
                self.assertFalse(self.target.parent.exists())
                self.assertFalse((conflict.parent / "review-code").exists())
                self.assertEqual("unrelated file", conflict.read_text())

    def test_uninstall_preflights_all_paths_before_removing_any(self) -> None:
        args = ("--agent", "all", "--target", str(self.project), "--all")
        installed = run_cli("install", *args, "--mode", "copy")
        self.assertEqual(0, installed.returncode, installed.stderr)
        edited = self.project / ".claude/skills/implement/references/local.md"
        edited.write_text("Keep this.")
        refused = run_cli("uninstall", *args)
        self.assertEqual(2, refused.returncode, refused.stderr)
        self.assertIn("local changes", refused.stderr)
        self.assertEqual("Keep this.", edited.read_text())
        self.assertTrue(self.target.is_dir())

    def test_modified_copy_is_protected(self) -> None:
        self.assertEqual(0, run_cli("install", *self.args("--mode", "copy")).returncode)
        manifest = self.target / "SKILL.md"
        manifest.write_text("Local edits.\n")
        for command, options in (("install", ("--mode", "copy")), ("uninstall", ())):
            with self.subTest(command=command):
                result = run_cli(command, *self.args(*options))
                self.assertEqual(2, result.returncode, result.stderr)
                self.assertIn("local changes", result.stderr)
                self.assertEqual("Local edits.\n", manifest.read_text())

    def test_unmanaged_or_looping_links_are_protected(self) -> None:
        self.target.parent.mkdir(parents=True)
        self.target.symlink_to(self.target.name, target_is_directory=True)
        for command in ("install", "uninstall"):
            with self.subTest(command=command):
                result = run_cli(command, *self.args())
                self.assertEqual(2, result.returncode, result.stderr)
                self.assertIn("unmanaged", result.stderr)
                self.assertTrue(self.target.is_symlink())

    def test_rejects_linked_parent_directories(self) -> None:
        outside = self.project.parent / "outside"
        outside.mkdir()
        for parent in (self.target.parent.parent, self.target.parent):
            with self.subTest(parent=parent):
                parent.parent.mkdir(parents=True, exist_ok=True)
                parent.symlink_to(outside, target_is_directory=True)
                for command in ("install", "uninstall"):
                    result = run_cli(command, *self.args())
                    self.assertEqual(2, result.returncode, result.stderr)
                    self.assertIn("real directory", result.stderr)
                self.assertEqual([], list(outside.iterdir()))
                parent.unlink()

    def test_rejects_skills_parent_file_with_clean_error(self) -> None:
        self.target.parent.parent.mkdir()
        self.target.parent.write_text("unrelated")
        result = run_cli("install", *self.args())
        self.assertEqual(2, result.returncode, result.stderr)
        self.assertIn("real directory", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_mode_change_requires_explicit_removal(self) -> None:
        self.assertEqual(0, run_cli("install", *self.args()).returncode)
        result = run_cli("install", *self.args("--mode", "copy"))
        self.assertEqual(2, result.returncode, result.stderr)
        self.assertIn("already installed in symlink mode", result.stderr.lower())
        self.assertTrue(self.target.is_symlink())

    def test_user_scope_uses_agent_homes(self) -> None:
        simulated_user = self.project.parent / "user"
        simulated_user.mkdir()
        args = ["--agent", "all", "--scope", "user", "--skill", "implement"]
        with patch.object(Path, "home", return_value=simulated_user), redirect_stdout(io.StringIO()):
            skills.apply_selection(skills.create_parser().parse_args(["install", *args, "--mode", "copy"]))
            for agent_path in (".agents/skills", ".claude/skills"):
                self.assertTrue((simulated_user / agent_path / "implement/SKILL.md").is_file())
            skills.apply_selection(skills.create_parser().parse_args(["uninstall", *args]))
        self.assertFalse((simulated_user / ".agents/skills/implement").exists())
        self.assertFalse((simulated_user / ".claude/skills/implement").exists())
        self.assertFalse((self.project / ".agents").exists())

    def test_rejects_user_scope_target(self) -> None:
        result = run_cli("install", *self.args("--scope", "user"))
        self.assertEqual(2, result.returncode, result.stderr)
        self.assertIn("project scope", result.stderr)

    def test_exact_relative_link_survives_project_relocation_and_dangling_source(self) -> None:
        checkout_path = Path(".tooling/engineering-agent-skills")
        checkout = self.project / checkout_path
        skill_path = checkout_path / "skills/software-engineering/review-code"
        targets = (".agents/skills/review-code", ".claude/skills/review-code")
        shutil.copytree(skills.skill_path("review-code"), self.project / skill_path)
        shutil.copy2(ROOT / "catalog.json", checkout / "catalog.json")
        installer = checkout / "tooling/skills.py"
        installer.parent.mkdir()
        shutil.copy2(ROOT / "tooling/skills.py", installer)
        command = [sys.executable, "-ISB", str(installer)]
        options = ["--agent", "all", "--skill", "review-code"]
        installed = subprocess.run(
            command + ["install", *options],
            cwd=self.project,
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
        self.assertEqual(0, installed.returncode, installed.stderr)
        self.assertIn("INSTALLED", installed.stdout)
        for target in targets:
            self.assertEqual(Path("../..") / skill_path, (self.project / target).readlink())
        moved = self.project.rename(self.project.with_name("relocated"))
        for target in targets:
            self.assertEqual(moved / skill_path, (moved / target).resolve(strict=True))
            self.assertTrue((moved / target / "SKILL.md").is_file())
            self.assertTrue((moved / target / "references/java/quality-rubric.md").is_file())

        (moved / skill_path).rename(moved / skill_path.with_name("old-name"))
        for target in targets:
            self.assertTrue((moved / target).is_symlink())
            self.assertFalse((moved / target).exists())
        subprocess.run(
            [sys.executable, "-ISB", str(moved / checkout_path / "tooling/skills.py"), "uninstall", *options],
            cwd=moved,
            capture_output=True,
            check=True,
            timeout=10,
        )
        for target in targets:
            self.assertFalse(os.path.lexists(moved / target))

    def test_legacy_copy_requires_matching_content(self) -> None:
        source = skills.skill_path("review-code")
        shutil.copytree(source, self.target)
        marker = self.target / skills.MARKER
        marker.write_text(json.dumps({"source": str(source), "skill": source.name}))
        added = self.target / "local.md"
        added.write_text("Keep this.")
        self.assertEqual(2, run_cli("uninstall", *self.args()).returncode)
        self.assertTrue(added.is_file())
        added.unlink()
        self.assertEqual(0, run_cli("uninstall", *self.args()).returncode)
        self.assertFalse(self.target.exists())

    def test_marker_symlink_cannot_claim_ownership(self) -> None:
        self.assertEqual(0, run_cli("install", *self.args("--mode", "copy")).returncode)
        marker = self.target / skills.MARKER
        saved = marker.rename(self.project / "marker.json")
        marker.symlink_to(saved)
        result = run_cli("uninstall", *self.args())
        self.assertEqual(2, result.returncode, result.stderr)
        self.assertTrue(marker.is_symlink())
        self.assertTrue(saved.is_file())

    def test_copy_failure_removes_partial_destination(self) -> None:
        def failed_copy(source, destination, **kwargs):
            destination.write_text("partial")
            raise OSError("simulated write failure")

        args = skills.create_parser().parse_args(["install", *self.args("--mode", "copy")])
        with patch.object(skills.shutil, "copy2", side_effect=failed_copy):
            with self.assertRaisesRegex(OSError, "simulated write failure"):
                skills.apply_selection(args)
        self.assertFalse(self.target.exists())
        self.assertEqual(0, run_cli("install", *self.args("--mode", "copy")).returncode)

    def test_prevents_installation_inside_skill_source(self) -> None:
        catalog = self.project / "catalog"
        source = catalog / "software-engineering/review-code"
        shutil.copytree(skills.skill_path("review-code"), source)
        with patch.object(skills, "SKILLS", catalog):
            args = skills.create_parser().parse_args([
                "install", "--agent", "codex", "--target", str(source), "--skill", "review-code",
            ])
            with self.assertRaisesRegex(skills.SkillError, "outside the source catalog"):
                skills.apply_selection(args)
        self.assertFalse((source / ".agents").exists())

    def test_copies_from_read_only_source_with_removable_directory_modes(self) -> None:
        catalog = self.project / "catalog"
        source = catalog / "software-engineering/review-code"
        shutil.copytree(skills.skill_path("review-code"), source)
        directories = [source, source / "references"]
        for directory in directories:
            directory.chmod(0o555)
        try:
            with patch.object(skills, "SKILLS", catalog), redirect_stdout(io.StringIO()):
                install = skills.create_parser().parse_args(["install", *self.args("--mode", "copy")])
                skills.apply_selection(install)
                self.assertTrue((self.target / "SKILL.md").is_file())
                skills.apply_selection(skills.create_parser().parse_args(["uninstall", *self.args()]))
            self.assertFalse(self.target.exists())
        finally:
            for directory in directories:
                directory.chmod(0o755)


if __name__ == "__main__":
    unittest.main()
