"""Exercise deterministic packaging against disposable Git commits."""

from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import warnings
from unittest.mock import patch
from urllib.parse import unquote, urlsplit
from zipfile import ZIP_STORED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from toolkit import packaging as package_skills
from toolkit import installer as skills
from toolkit import versioning


class PortableDocumentationTests(unittest.TestCase):
    def test_role_and_workflow_links_resolve_inside_toolkit(self) -> None:
        root = ROOT
        snapshot = versioning.working_snapshot(skills.read_catalog())
        members = {"catalog.json", *snapshot.workflow_files, *snapshot.distribution_files}
        for package in snapshot.packages.values():
            members.update(f"{package.path}/{name}" for name in package.files)
        for name in snapshot.workflow_files:
            source = root / name
            if source.suffix != ".md":
                continue
            for link in skills.inline_destinations(source.read_text(encoding="utf-8")):
                url = urlsplit(link)
                if not url.scheme and url.path:
                    target = (source.parent / unquote(url.path)).resolve().relative_to(root)
                    self.assertIn(target.as_posix(), members, f"{name}: {link}")


@unittest.skipUnless(shutil.which("git"), "Git is required for packaging committed snapshots")
class PackagingTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name).resolve()
        self.root = self.workspace / "source checkout"
        tooling = self.root / "tooling"
        tooling.mkdir(parents=True)
        package = self.root / "src/toolkit"
        package.mkdir(parents=True)
        for name in ("__init__.py", "installer.py", "versioning.py", "packaging.py"):
            shutil.copyfile(ROOT / "src/toolkit" / name, package / name)
        self.script = tooling / "package_skills.py"
        shutil.copyfile(ROOT / "tooling/package_skills.py", self.script)
        self.output = self.workspace / "distribution output"
        self.env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                    "GIT_ALLOW_PROTOCOL": "", "GIT_TERMINAL_PROMPT": "0"}
        self.git("init", "-q")
        self.catalog = self.root / "catalog.json"
        self.catalog.write_text(json.dumps({"name": "engineering-agent-skills", "version": "0.1.0", "categories": [
            {"id": "engineering", "name": "Engineering", "skills": [{"id": "alpha", "version": "0.1.0"}]},
            {"id": "delivery", "name": "Delivery", "skills": [{"id": "beta"}]},
        ]}, indent=2) + "\n", encoding="utf-8")

        self.alpha = self.root / "skills/engineering/alpha"
        self.beta = self.root / "skills/delivery/beta"
        self.guide = "references/nested/guide.md"
        for directory in (self.alpha, self.beta):
            directory.mkdir(parents=True)
            (directory / "SKILL.md").write_text(
                f"---\nname: {directory.name}\ndescription: Fixture.\n---\n# Instructions\n"
                f"Read [the guide]({self.guide}) and [the script](scripts/run.sh).\n", encoding="utf-8",
            )
            for path, contents in ((self.guide, b"# Guide\n"), ("scripts/run.sh", b"#!/bin/sh\n"),
                                   ("assets/nested/example.bin", b"\x00\x01\x80\xff"),
                                   ("agents/example.yaml", b"id: fixture\n")):
                resource = directory / path
                resource.parent.mkdir(parents=True, exist_ok=True)
                resource.write_bytes(contents)
            (directory / "scripts/run.sh").chmod(0o755)
        (self.root / "README.md").write_bytes(b"Development checkout\n")
        self.baseline = self.commit()

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-c", "user.name=Packaging Fixture", "-c", "user.email=fixture@example.invalid",
                               "-c", "core.filemode=true", *args], cwd=self.root, env=self.env,
                              check=True, capture_output=True, text=True, timeout=10).stdout.strip()

    def commit(self) -> str:
        self.git("add", "--all")
        self.git("commit", "-qm", "Packaging fixture")
        return self.git("rev-parse", "HEAD")

    def run_cli(self, *args: str, status: int = 0, output: Path | None = None) -> subprocess.CompletedProcess[str]:
        result = subprocess.run([sys.executable, "-B", str(self.script), *args, "--output", str(output or self.output)],
                                cwd=self.workspace, env=self.env, capture_output=True, text=True,
                                timeout=20, check=False)
        self.assertEqual(status, result.returncode, result.stdout + result.stderr)
        return result

    def read_manifest(self) -> dict:
        return json.loads((self.output / "manifest.json").read_bytes())

    def alpha_archive(self) -> Path:
        return self.output / "alpha-0.1.0.zip"

    def test_retiring_category_preserves_archives_at_historical_revision(self) -> None:
        self.run_cli("build", "combined", "--rev", self.baseline, "--all-skills")
        historical = {p.name: p.read_bytes() for p in self.output.iterdir()}
        catalog = json.loads(self.catalog.read_text(encoding="utf-8"))
        catalog["categories"].pop()
        self.catalog.write_text(json.dumps(catalog), encoding="utf-8")
        shutil.rmtree(self.beta.parent)
        refined = self.commit()
        refined_output = self.workspace / "refined"
        self.run_cli("build", "combined", "--rev", refined, "--all-skills", output=refined_output)
        self.run_cli("verify", "--rev", refined, output=refined_output)
        self.assertEqual({"alpha-0.1.0.zip", "engineering-agent-skills-0.1.0.zip"},
                         {p.name for p in refined_output.glob("*.zip")})
        self.run_cli("verify", "--rev", self.baseline)
        self.assertEqual(historical, {p.name: p.read_bytes() for p in self.output.iterdir()})

    def replace_archive_and_rehash(self, data: bytes) -> None:
        self.alpha_archive().write_bytes(data)
        manifest = self.read_manifest()
        manifest["artifacts"][0].update(size=len(data), sha256=hashlib.sha256(data).hexdigest())
        self.rewrite_manifest_and_sums(manifest)

    def rewrite_manifest_and_sums(self, manifest: dict, *, output: Path | None = None) -> None:
        directory = output or self.output
        (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        sums = [f"{hashlib.sha256(file.read_bytes()).hexdigest()}  {file.name}\n"
                for file in sorted(directory.iterdir()) if file.name != "SHA256SUMS"]
        (directory / "SHA256SUMS").write_text("".join(sums), encoding="utf-8")

    def test_toolkit_preserves_catalog_layout_and_git_file_modes(self) -> None:
        self.catalog.chmod(0o755)
        revision = self.commit()
        self.run_cli("build", "toolkit", "--rev", "HEAD")
        filename = "engineering-agent-skills-0.1.0.zip"
        path = self.output / filename
        self.assertEqual({filename, "manifest.json", "SHA256SUMS"}, {file.name for file in self.output.iterdir()})
        with ZipFile(path) as archive:
            self.assertEqual(sorted(archive.namelist()), archive.namelist())
            self.assertEqual(self.catalog.read_bytes(), archive.read("catalog.json"))
            expected = {"catalog.json"} | {file.relative_to(self.root).as_posix()
                                           for file in (self.root / "skills").rglob("*") if file.is_file()}
            self.assertEqual(expected, set(archive.namelist()))
            self.assertEqual(b"# Guide\n", archive.read(f"skills/engineering/alpha/{self.guide}"))
            self.assertEqual(b"\x00\x01\x80\xff", archive.read("skills/engineering/alpha/assets/nested/example.bin"))
            for item in archive.infolist():
                self.assertEqual((1980, 1, 1, 0, 0, 0), item.date_time)
                self.assertEqual(3, item.create_system)
                self.assertEqual(ZIP_STORED, item.compress_type)
                mode = 0o755 if item.filename == "catalog.json" or item.filename.endswith("/run.sh") else 0o644
                self.assertEqual(stat.S_IFREG | mode, item.external_attr >> 16)
        record = {"filename": filename, "skill_id": None, "size": path.stat().st_size,
                  "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        self.assertEqual({"product": "engineering-agent-skills", "mode": "toolkit", "source_revision": revision,
                          "toolkit_version": "0.1.0", "skills": {"alpha": "0.1.0", "beta": "0.1.0"},
                          "artifacts": [record]}, self.read_manifest())
        self.assertEqual({self.read_manifest()["toolkit_version"]}, set(self.read_manifest()["skills"].values()))
        sums = (self.output / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
        self.assertEqual([f"{record['sha256']}  {filename}",
                          f"{hashlib.sha256((self.output / 'manifest.json').read_bytes()).hexdigest()}  manifest.json"], sums)
        self.run_cli("verify", "--rev", revision)
        self.assertEqual("", self.git("status", "--porcelain"))

    def test_independent_selection_multiple_all_and_combined(self) -> None:
        for mode, options, names in (
            ("skills", ["--skill", "alpha"], {"alpha-0.1.0.zip"}),
            ("skills", ["--skill", "beta", "--skill", "alpha"], {"alpha-0.1.0.zip", "beta-0.1.0.zip"}),
            ("skills", ["--all-skills"], {"alpha-0.1.0.zip", "beta-0.1.0.zip"}),
            ("combined", ["--skill", "alpha"], {"alpha-0.1.0.zip", "engineering-agent-skills-0.1.0.zip"}),
            ("combined", ["--all-skills"], {"alpha-0.1.0.zip", "beta-0.1.0.zip", "engineering-agent-skills-0.1.0.zip"}),
        ):
            with self.subTest(mode=mode, options=options):
                self.run_cli("build", mode, "--rev", "HEAD", *options)
                manifest = self.read_manifest()
                self.assertEqual(names, {item["filename"] for item in manifest["artifacts"]})
                self.assertEqual(mode, manifest["mode"])
                self.assertEqual(mode == "combined", "toolkit_version" in manifest)
                expected_skills = {"alpha": "0.1.0", "beta": "0.1.0"} if len(names) > 1 else {"alpha": "0.1.0"}
                self.assertEqual(expected_skills, manifest["skills"])
                with ZipFile(self.alpha_archive()) as archive:
                    self.assertTrue(all(name.startswith("alpha/") for name in archive.namelist()))
                    self.assertEqual((self.alpha / "SKILL.md").read_bytes(), archive.read("alpha/SKILL.md"))
                self.run_cli("verify", "--rev", "HEAD")
                self.run_cli("clean")
                self.assertEqual([], list(self.output.iterdir()))

    def test_repeated_builds_are_byte_identical_and_idempotent(self) -> None:
        args = ("build", "combined", "--rev", self.baseline, "--all-skills")
        self.run_cli(*args)
        original = {file.name: (file.read_bytes(), file.stat().st_mtime_ns) for file in self.output.iterdir()}
        self.run_cli(*args)
        self.assertEqual(original, {file.name: (file.read_bytes(), file.stat().st_mtime_ns)
                                    for file in self.output.iterdir()})
        second = self.workspace / "different directory"
        self.run_cli(*args, output=second)
        self.assertEqual({name: content for name, (content, _) in original.items()},
                         {file.name: file.read_bytes() for file in second.iterdir()})

    def test_same_skill_archive_is_unchanged_at_new_commit(self) -> None:
        self.run_cli("build", "skills", "--rev", self.baseline, "--skill", "alpha")
        before = self.alpha_archive().read_bytes()
        (self.root / "README.md").write_bytes(b"Unrelated repository change\n")
        (self.beta / self.guide).write_bytes(b"Unrelated skill change\n")
        newer = self.commit()
        second = self.workspace / "next commit"
        self.run_cli("build", "skills", "--rev", newer, "--skill", "alpha", output=second)
        self.assertEqual(before, (second / self.alpha_archive().name).read_bytes())
        self.assertIn("source revision", self.run_cli("verify", "--rev", newer, status=2).stderr)
        self.run_cli("verify", "--rev", self.baseline)
        self.run_cli("verify", "--rev", newer, output=second)

    def test_distribution_files_are_revision_pinned_in_every_archive(self) -> None:
        license_file = self.root / "LICENSE"
        license_file.write_bytes(b"Fixture terms\n")
        licensed = self.commit()
        (self.root / "NOTICE").write_bytes(b"Fixture attribution\n")
        for name in ("BACKLOG.md", ".eval-results/private.json", ".env", ".codex-plugin/plugin.json"):
            path = self.root / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"Excluded fixture\n")
        revision = self.commit()
        license_file.write_bytes(b"Uncommitted change\n")
        (self.root / "NOTICE").unlink()
        for commit, expected in ((self.baseline, {}), (licensed, {"LICENSE": b"Fixture terms\n"}),
                                 (revision, {"LICENSE": b"Fixture terms\n", "NOTICE": b"Fixture attribution\n"})):
            output = self.workspace / commit
            self.run_cli("build", "combined", "--rev", commit, "--all-skills", output=output)
            self.run_cli("verify", "--rev", commit, output=output)
            artifacts = json.loads((output / "manifest.json").read_bytes())["artifacts"]
            self.assertEqual({None, "alpha", "beta"}, {item["skill_id"] for item in artifacts})
            for artifact in artifacts:
                prefix = artifact["skill_id"] + "/" if artifact["skill_id"] else ""
                with ZipFile(output / artifact["filename"]) as archive:
                    for name in ("LICENSE", "NOTICE"):
                        if name in expected:
                            self.assertEqual(expected[name], archive.read(prefix + name))
                            self.assertEqual(0o644, (archive.getinfo(prefix + name).external_attr >> 16) & 0o777)
                        else:
                            self.assertNotIn(prefix + name, archive.namelist())
                    self.assertNotIn(b"Excluded fixture\n", [archive.read(n) for n in archive.namelist()])
        self.run_cli("build", "skills", "--rev", revision, "--skill", "alpha")
        self.assertEqual(self.alpha_archive().read_bytes(), (output / self.alpha_archive().name).read_bytes())
        with ZipFile(self.alpha_archive()) as archive:
            entries = {m.filename: (m.external_attr >> 16, archive.read(m)) for m in archive.infolist()}
        del entries["alpha/NOTICE"]
        self.replace_archive_and_rehash(package_skills.archive_bytes(entries))
        self.assertIn("alpha/NOTICE", self.run_cli("verify", "--rev", revision, status=2).stderr)

    def test_distribution_files_cannot_redirect_or_replace_skill_content(self) -> None:
        (self.root / "LICENSE").write_bytes(b"Toolkit terms\n")
        (self.alpha / "LICENSE").write_bytes(b"Independent terms\n")
        self.assertIn("Duplicate ZIP entry", self.run_cli(
            "build", "skills", "--rev", self.commit(), "--skill", "alpha", status=2).stderr)
        (self.root / "NOTICE").symlink_to("README.md")
        self.assertIn("NOTICE", self.run_cli("build", "toolkit", "--rev", self.commit(), status=2).stderr)

    def test_workflow_files_are_additive_and_bound_to_the_toolkit_revision(self) -> None:
        self.run_cli("build", "combined", "--rev", self.baseline, "--all-skills")
        historical = {file.name: file.read_bytes() for file in self.output.iterdir()}
        payload = {
            "workflows/fixture/contract.json": b'{"id":"fixture"}\n',
            "workflows/fixture/README.md": b"[Verifier](../../agents/verifier/ROLE.md)\n",
            "agents/verifier/ROLE.md": b"# Verifier\n",
            "agents/verifier/adapters/codex.toml": b'name = "fixture"\n',
            "agents/verifier/adapters/claude.md": b"# Claude fixture\n",
        }
        for name, data in payload.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        candidate = self.commit()
        (self.root / "agents/verifier/ROLE.md").write_bytes(b"Staged version\n")
        self.git("add", "agents/verifier/ROLE.md")
        (self.root / "agents/verifier/ROLE.md").write_bytes(b"Working version\n")
        (self.root / "workflows/fixture/private.md").write_bytes(b"Untracked notes\n")
        packaged = self.workspace / "with workflow"
        self.run_cli("build", "combined", "--rev", candidate, "--all-skills", output=packaged)
        self.run_cli("verify", "--rev", candidate, output=packaged)
        self.run_cli("verify", "--rev", self.baseline)
        self.assertEqual(historical, {file.name: file.read_bytes() for file in self.output.iterdir()})
        for name in ("alpha-0.1.0.zip", "beta-0.1.0.zip"):
            self.assertEqual(historical[name], (packaged / name).read_bytes())

        filename = "engineering-agent-skills-0.1.0.zip"
        with ZipFile(io.BytesIO(historical[filename])) as before, ZipFile(packaged / filename) as after:
            self.assertEqual(set(before.namelist()) | set(payload), set(after.namelist()))
            entries = {member.filename: (member.external_attr >> 16, after.read(member))
                       for member in after.infolist()}
            self.assertEqual(payload, {name: entries[name][1] for name in payload})

        # Even fresh checksums cannot replace verification against the selected Git revision.
        role = "agents/verifier/ROLE.md"
        entries[role] = (entries[role][0], b"# Mutated!\n")
        mutated = package_skills.archive_bytes(entries)
        (packaged / filename).write_bytes(mutated)
        manifest = json.loads((packaged / "manifest.json").read_bytes())
        artifact = next(item for item in manifest["artifacts"] if item["filename"] == filename)
        artifact.update(size=len(mutated), sha256=hashlib.sha256(mutated).hexdigest())
        self.rewrite_manifest_and_sums(manifest, output=packaged)
        error = self.run_cli("verify", "--rev", candidate, status=2, output=packaged).stderr
        self.assertIn(f"Contents differ from Git for '{role}'", error)

    def test_toolkit_rejects_linked_workflow_entries_without_affecting_standalone(self) -> None:
        directory = self.root / "workflows"
        directory.mkdir()
        (directory / "linked.md").symlink_to("../README.md")
        revision = self.commit()
        error = self.run_cli("build", "toolkit", "--rev", revision, status=2).stderr
        self.assertIn("Unsupported Git mode 120000 for workflows/linked.md", error)
        self.assertFalse(self.output.exists())
        self.run_cli("build", "skills", "--rev", revision, "--skill", "alpha")
        self.run_cli("verify", "--rev", revision)

    def test_historical_versioned_revision_excludes_staged_unstaged_and_untracked_content(self) -> None:
        guide = self.alpha / self.guide
        guide.write_bytes(b"Newer committed guide\n")
        self.commit()
        guide.write_bytes(b"Staged guide\n")
        self.git("add", "--all")
        guide.write_bytes(b"Unstaged guide\n")
        (self.alpha / "untracked.txt").write_bytes(b"Untracked file\n")
        self.catalog.write_bytes(b"invalid local catalog\n")
        self.run_cli("build", "skills", "--rev", self.baseline, "--skill", "alpha")
        with ZipFile(self.alpha_archive()) as archive:
            self.assertEqual(b"# Guide\n", archive.read(f"alpha/{self.guide}"))
            self.assertNotIn("alpha/untracked.txt", archive.namelist())
        self.run_cli("verify", "--rev", self.baseline)

    def test_unversioned_revision_and_invalid_requests_leave_no_batch(self) -> None:
        requests = (("build", "skills", "--rev", "HEAD"),
                    ("build", "skills", "--rev", "HEAD", "--skill", "../alpha"),
                    ("build", "skills", "--rev", "HEAD", "--skill", "alpha", "--skill", "alpha"),
                    ("build", "toolkit", "--rev", "HEAD", "--all-skills"),
                    ("build", "toolkit", "--rev", "invalid-commit"),
                    ("build", "toolkit"), ("verify",))
        for args in requests:
            with self.subTest(args=args):
                self.run_cli(*args, status=2)
                self.assertFalse(self.output.exists())
        self.catalog.write_text(json.dumps({"categories": [
            {"id": "engineering", "name": "Engineering", "skills": ["alpha"]},
            {"id": "delivery", "name": "Delivery", "skills": ["beta"]},
        ]}), encoding="utf-8")
        self.commit()
        self.assertIn("no version metadata", self.run_cli("build", "toolkit", "--rev", "HEAD", status=2).stderr)
        self.assertFalse(self.output.exists())

    def test_manifest_and_checksums_are_verified_without_writes(self) -> None:
        self.run_cli("build", "skills", "--rev", "HEAD", "--skill", "alpha")
        sums = self.output / "SHA256SUMS"
        sums.write_bytes(b"0" * 64 + b"  alpha-0.1.0.zip\n")
        before = {file.name: (file.read_bytes(), file.stat().st_mtime_ns) for file in self.output.iterdir()}
        self.assertIn("SHA256SUMS", self.run_cli("verify", "--rev", "HEAD", status=2).stderr)
        self.assertEqual(before, {file.name: (file.read_bytes(), file.stat().st_mtime_ns)
                                  for file in self.output.iterdir()})
        manifest = self.read_manifest()
        manifest["skills"]["alpha"] = "0.9.9"
        self.rewrite_manifest_and_sums(manifest)
        self.assertIn("manifest.json does not match", self.run_cli("verify", "--rev", "HEAD", status=2).stderr)

    def test_verify_rejects_corruption_missing_files_and_overwritten_contents(self) -> None:
        self.run_cli("build", "skills", "--rev", "HEAD", "--skill", "alpha")
        self.replace_archive_and_rehash(b"not a zip archive")
        self.assertIn("File is not a zip file", self.run_cli("verify", "--rev", "HEAD", status=2).stderr)

        mode = stat.S_IFREG | 0o644
        entries = {f"alpha/{file.relative_to(self.alpha).as_posix()}": ((stat.S_IFREG | 0o755)
                   if file.name == "run.sh" else mode, file.read_bytes())
                   for file in self.alpha.rglob("*") if file.is_file()}
        guide = f"alpha/{self.guide}"
        mutations = (
            ({name: data for name, data in entries.items() if name != guide}, "Missing entries"),
            ({**entries, "alpha/unexpected.txt": (mode, b"extra")}, "unexpected entries"),
            ({**entries, guide: (mode, b"# Fake!\n")}, "Contents differ from Git"),
            ({**entries, "alpha/scripts/run.sh": (mode, b"#!/bin/sh\n")}, "Unexpected file mode"),
            ({**entries, "../unsafe": (mode, b"outside")}, "Unsafe archive path"),
            ({**entries, "/absolute": (mode, b"outside")}, "Unsafe archive path"),
            ({**entries, "alpha\\device.txt": (mode, b"outside")}, "Unsafe archive path"),
            ({**entries, "alpha/REFERENCES/elsewhere.txt": (mode, b"extra")}, "Archive paths collide"),
        )
        for altered, message in mutations:
            with self.subTest(message=message):
                self.replace_archive_and_rehash(package_skills.archive_bytes(altered))
                self.assertIn(message, self.run_cli("verify", "--rev", "HEAD", status=2).stderr)
        duplicate = io.BytesIO(package_skills.archive_bytes(entries))
        with warnings.catch_warnings(), ZipFile(duplicate, "a") as archive:
            warnings.simplefilter("ignore", UserWarning)
            archive.writestr(guide, b"duplicate")
        self.replace_archive_and_rehash(duplicate.getvalue())
        self.assertIn("Duplicate ZIP entry", self.run_cli("verify", "--rev", "HEAD", status=2).stderr)

    def test_invalid_committed_package_leaves_no_partial_combined_batch(self) -> None:
        (self.beta / self.guide).unlink()
        self.commit()
        args = ("build", "combined", "--rev", "HEAD", "--skill", "alpha")
        self.assertIn("Missing resource", self.run_cli(*args, status=2).stderr)
        self.assertFalse(self.output.exists())
        (self.beta / self.guide).symlink_to(self.alpha / self.guide)
        self.commit()
        self.assertIn("Unsupported Git mode 120000", self.run_cli(*args, status=2).stderr)
        self.assertFalse(self.output.exists())

    def test_output_conflicts_cleanup_and_symlinks_preserve_existing_data(self) -> None:
        args = ("build", "skills", "--rev", "HEAD", "--skill", "alpha")
        self.run_cli(*args)
        archive = self.alpha_archive()
        original = archive.read_bytes()
        archive.write_bytes(original + b"changed")
        self.assertIn("different artifacts", self.run_cli(*args, status=2).stderr)
        self.assertEqual(original + b"changed", archive.read_bytes())
        archive.write_bytes(original)
        renamed = archive.rename(self.output / "wrong-version.zip")
        self.assertIn("Output file set", self.run_cli("verify", "--rev", "HEAD", status=2).stderr)
        renamed.rename(archive)
        extra = self.output / "user-file.txt"
        extra.write_bytes(b"preserve this")
        self.assertIn("unexpected", self.run_cli("clean", status=2).stderr)
        self.assertEqual(b"preserve this", extra.read_bytes())
        self.assertTrue(archive.is_file())
        extra.unlink()
        external = self.workspace / "external.zip"
        archive.rename(external)
        archive.symlink_to(external)
        self.assertIn("regular output file", self.run_cli("clean", status=2).stderr)
        self.assertEqual(original, external.read_bytes())
        archive.unlink()
        external.rename(archive)
        link = self.workspace / "linked output"
        link.symlink_to(self.output, target_is_directory=True)
        self.run_cli("clean", output=link, status=2)
        self.assertTrue(archive.is_file())
        self.run_cli("clean")
        self.assertEqual([], list(self.output.iterdir()))

    def test_failed_staging_write_does_not_publish_partial_output(self) -> None:
        files = {"first.zip": b"first", "manifest.json": b"manifest"}
        write_bytes = Path.write_bytes

        def fail_second(path: Path, data: bytes) -> int:
            if path.name == "manifest.json":
                raise OSError("simulated write failure")
            return write_bytes(path, data)

        with patch.object(Path, "write_bytes", fail_second):
            with self.assertRaisesRegex(OSError, "simulated write failure"):
                package_skills.write_batch(self.output, files)
        self.assertFalse(self.output.exists())
        self.assertEqual([], list(self.workspace.glob(".skill-package-*")))
