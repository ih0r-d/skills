"""Cover deterministic unified release preparation and scope boundaries."""

import copy
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from toolkit import packaging
from toolkit.release import publish as release
from toolkit.release import candidate as release_candidate
from toolkit.release import prepare as release_prepare
from toolkit import installer as skills
from toolkit import versioning
from toolkit.documentation import BEGIN, END
from test_release import FakeGitHub


def hosted_apply(remote, previous, increment="patch"):
    source = remote.tip
    remote.repository = "example/skills"
    remote.token = "fixture-token"
    head = previous

    def transport(_, args):
        nonlocal head
        if args[0] == "ls-remote":
            return f"{head}\t{release_prepare.REF}\n" if head else ""
        if args[0] == "fetch":
            assert args[-1] == previous
            return ""
        assert args == ["push", "--atomic", "--no-follow-tags", "--no-mirror",
                        f"--force-with-lease={release_prepare.REF}:{head or ''}", "--", "origin", args[-1]]
        head, ref = args[-1].split(":")
        assert ref == release_prepare.REF
        return ""

    env = {"PATH": os.environ.get("PATH", os.defpath),
           "GITHUB_ACTIONS": "true", "GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_REF": "refs/heads/main",
           "GITHUB_SHA": source, "GITHUB_REPOSITORY": remote.repository, "GH_TOKEN": remote.token,
           "PREPARE_APPLY": "true", "PREPARE_VERSIONS": "toolkit=major"}
    with (patch.dict(os.environ, env, clear=True), patch.object(sys, "argv", [
            release_prepare.__file__, "apply", "--increment", increment]),
            patch.object(release_prepare, "GitHub", return_value=remote),
            patch.object(remote, "require_source_ci", create=True) as require_ci,
            patch.object(remote, "preparation_pulls", return_value=[], create=True),
            patch.object(remote, "write_preparation_pull", return_value={"number": 7}, create=True) as write_pull,
            patch.object(release_prepare, "git_transport", side_effect=transport),
            redirect_stdout(StringIO()), redirect_stderr(StringIO()) as errors):
        result = release_prepare.main()
    require_ci.assert_called_once_with(source)
    return result, errors.getvalue(), head, write_pull.call_args


@unittest.skipUnless(shutil.which("git"), "Git is required for release preparation")
class PreparationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name)
        self.root = self.workspace / "source"
        self.root.mkdir()
        self.mock(patch.object(skills, "REPOSITORY", self.root))
        self.mock(patch.dict(os.environ, {
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_AUTHOR_NAME": "Fixture", "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
            "GIT_COMMITTER_NAME": "Fixture", "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
        }))
        self.git("init", "-q", "-b", "main")
        self.git("remote", "add", "origin", "https://github.com/example/skills.git")
        self.plugin = self.root / ".codex-plugin/plugin.json"
        self.plugin.parent.mkdir()
        self.plugin.write_text('{"name":"fixture","version":"0.1.0","skills":"./skills/"}\n')
        (self.root / "catalog.json").write_text(json.dumps({
            "name": "engineering-agent-skills", "version": "0.1.0",
            "categories": [{"id": "engineering", "name": "Engineering",
                            "skills": [{"id": name} for name in ("alpha", "beta")]}],
        }) + "\n")
        (self.root / "README.md").write_text(
            f"# Fixture\n\n{BEGIN}\n\n**Development version:** `0.1.0`\n\n{END}\n")
        (self.root / "CHANGELOG.md").write_text("# Changelog\n\nNo toolkit releases have been published.\n")
        for name in ("alpha", "beta"):
            path = self.root / f"skills/engineering/{name}/SKILL.md"
            path.parent.mkdir(parents=True)
            path.write_text(f"---\nname: {name}\ndescription: Fixture\n---\n# Fixture\n")
        self.source = self.commit("feat: add fixture packages")
        self.remote = FakeGitHub(self.source)
        self.mock(patch.object(release.changelog, "render_changes", return_value="### Changes\n\n- Add feature"))

    def mock(self, manager):
        manager.start()
        self.addCleanup(manager.stop)

    def git(self, *args):
        return versioning.git(*args).decode().strip()

    def commit(self, message):
        self.git("add", ".")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def propose(self, **options):
        env = {"PREPARE_VERSIONS": "toolkit=patch", **{f"PREPARE_{key.upper()}": value
                                                         for key, value in options.items()}}
        return release_prepare.prepare_proposal(self.source, self.remote, env)

    def test_next_patch_updates_only_release_metadata(self):
        proposal = self.propose()
        self.assertEqual({"toolkit": "0.1.1"}, proposal.candidate.versions)
        self.assertEqual(["v0.1.1"], [target.tag for target in proposal.candidate.targets])
        catalog = json.loads(proposal.files["catalog.json"])
        self.assertEqual("0.1.1", catalog["version"])
        self.assertTrue(all(set(entry) == {"id"} for _, entry in skills.catalog_entries(catalog)))
        self.assertIn("## v0.1.1", proposal.files["CHANGELOG.md"])
        self.assertEqual({"CHANGELOG.md", "README.md", "catalog.json", ".codex-plugin/plugin.json"},
                         proposal.files.keys())
        self.assertEqual("0.1.0", skills.read_catalog(self.root / "catalog.json")["version"])

    def test_prepare_already_bumped_catalog(self):
        result, errors, head, pull = hosted_apply(FakeGitHub(self.source), None, increment="keep")
        self.assertEqual(0, result, errors)
        title = "chore(release): prepare v0.1.0"
        self.assertEqual(title, pull.args[0]["title"])
        self.assertEqual(title, self.git("show", "-s", "--format=%s", head))

    def test_increment_choice_and_invalid_dispatch(self):
        for increment, expected in (("patch", "0.1.1"), ("minor", "0.2.0"), ("major", "1.0.0")):
            with self.subTest(increment=increment):
                proposal = self.propose(versions=f"toolkit={increment}")
                self.assertEqual({"toolkit": expected}, proposal.candidate.versions)
                self.assertEqual(expected, json.loads(proposal.files["catalog.json"])["version"])
                self.assertEqual({"name": "fixture", "version": expected, "skills": "./skills/"},
                                 json.loads(proposal.files[".codex-plugin/plugin.json"]))
                self.assertIn(f"**Development version:** `{expected}`", proposal.files["README.md"])
                self.assertIn(f"## v{expected}\n", proposal.files["CHANGELOG.md"])
        with (patch.object(sys, "argv", [release_prepare.__file__, "apply", "--increment", "invalid"]),
              patch.object(release_prepare, "GitHub") as remote, redirect_stderr(StringIO()),
              self.assertRaises(SystemExit) as error):
            release_prepare.main()
        self.assertEqual(2, error.exception.code)
        remote.assert_not_called()

    def test_preparation_requires_committed_plugin(self):
        self.plugin.unlink()
        self.source = self.commit("Remove plugin")
        with self.assertRaisesRegex(skills.SkillError, "plugin.json"):
            self.propose()

    def test_independent_skill_release_selection_is_rejected(self):
        with self.assertRaises(skills.SkillError):
            self.propose(mode="skills", skills="alpha", versions="alpha=patch")

    def test_hosted_apply_reuses_published_legacy_preparation_branch(self):
        catalog = skills.read_catalog(self.root / "catalog.json")
        legacy = json.loads(json.dumps(catalog))
        for _, entry in skills.catalog_entries(legacy):
            entry["version"] = "0.1.0"
        files = {"catalog.json": json.dumps(legacy) + "\n",
                 "CHANGELOG.md": release_candidate.PREPARATION_HEADER + json.dumps({
                     "source": self.source, "versions": {"toolkit": "0.1.0", "alpha": "0.1.0"},
                     "baselines": {},
                 }) + " -->\n\n## v0.1.0\n\n- Initial toolkit\n\n## alpha/v0.1.0\n\n- Initial alpha\n"}
        candidate = release_candidate.Candidate(self.source, {"toolkit": "0.1.0"}, {}, {})
        previous = release_prepare.make_commit(release_prepare.Proposal(candidate, files, "", ""), None)
        baseline = self.git("commit-tree", f"{previous}^{{tree}}", "-p", self.source, "-m", "chore: publish baseline")
        self.git("reset", "--hard", baseline)
        (self.root / "catalog.json").write_text(json.dumps(catalog) + "\n")
        (self.root / "CHANGELOG.md").write_text("# Changelog\n\n## v0.1.0\n\n- Initial toolkit\n")
        source = self.commit("feat: add unified toolkit workflows")
        remote = FakeGitHub(source)
        remote.tags["v0.1.0"] = baseline
        digest = "sha256:" + "a" * 64
        remote.records["v0.1.0"] = {
            "tag_name": "v0.1.0", "id": 1, "draft": False, "prerelease": False,
            "published_at": "2026-11-29T00:00:00Z",
            "body": f"<!-- engineering-agent-skills-release {baseline} {digest} -->",
        }
        remote.files[1] = {name: {"name": name, "size": 1, "state": "uploaded", "digest": digest}
                           for name in release.Target(None, "0.1.0").filenames}

        modified_files = files | {"README.md": "# Unpublished alteration\n"}
        modified = release_prepare.make_commit(release_prepare.Proposal(candidate, modified_files, "", ""), None)
        result, errors, head, pull = hosted_apply(remote, modified)
        self.assertEqual(2, result)
        self.assertIn("does not match a verified published toolkit tree", errors)
        self.assertEqual(modified, head)
        self.assertIsNone(pull)
        self.assertEqual([], remote.events)

        result, errors, head, pull = hosted_apply(remote, previous, increment="minor")
        self.assertEqual(0, result, errors)
        title = "chore(release): prepare v0.2.0"
        self.assertEqual(title, pull.args[0]["title"])
        self.assertEqual(f"{head} {source}", self.git("rev-list", "--parents", "-1", head))
        self.assertEqual(title, self.git("log", "--no-merges", "--format=%s", f"{source}..{head}"))
        self.assertEqual({"CHANGELOG.md", "README.md", "catalog.json", ".codex-plugin/plugin.json"},
                         set(self.git("diff", "--name-only", source, head).splitlines()))
        _, prepared = versioning.baseline_snapshot(head)
        self.assertEqual(catalog | {"version": "0.2.0"}, prepared.catalog)
        self.assertEqual({"0.2.0"}, {package.version for package in prepared.packages.values()})
        self.assertIn("| alpha | 0.1.0 | 0.1.0 | 0.2.0 |", pull.args[0]["body"])
        self.assertEqual({"v0.1.0": baseline}, remote.tags)
        self.assertEqual([], remote.events)

    def test_prepared_candidate_verifies_catalog_and_generated_files_without_license(self):
        proposal = self.propose()
        commit = release_prepare.make_commit(proposal, None)
        _, snapshot = versioning.baseline_snapshot(commit)
        plan = release.Plan(commit, snapshot, proposal.candidate.targets)
        candidate = release_candidate.verify(plan, release.History({}, None, {}), regenerate=True)
        self.assertEqual("0.1.1", candidate.versions["toolkit"])
        self.assertEqual("", self.git("status", "--porcelain"))

    def test_generated_changelog_round_trips_into_preparation(self):
        path = self.root / "CHANGELOG.md"
        path.write_text("# Changelog\n\n## v0.1.0\n\nPrepared candidate. Verify publication.\n"
                        "\n## alpha/v0.1.0\n\nPublished from an obsolete workflow.\n")
        baseline = self.commit("chore: record legacy preparation")
        toolkit_section = "## v0.1.0\n\n- Initial toolkit with 21 skills.\n"
        path.write_text(f"# Changelog\n\n{toolkit_section}")
        catalog_path = self.root / "catalog.json"
        catalog = skills.read_catalog(catalog_path)
        catalog["categories"][0]["skills"].append({"id": "gamma"})
        catalog_path.write_text(json.dumps(catalog) + "\n")
        skill_path = self.root / "skills/engineering/gamma/SKILL.md"
        skill_path.parent.mkdir()
        skill_path.write_text("---\nname: gamma\ndescription: Fixture\n---\n# Fixture\n")
        source = self.commit("feat: improve the toolkit")
        published = release.Published(baseline, versioning.baseline_snapshot(baseline)[1])
        baselines = {"v0.1.0": baseline, "alpha/v0.1.0": baseline}
        history = release.History({}, published, {}, dict.fromkeys(baselines, published))
        candidate = release_candidate.Candidate(source, {"toolkit": "0.1.1"}, baselines, {})
        snapshot = versioning.baseline_snapshot(source)[1]
        original = path.read_text()
        path.write_text("# Changelog\n")
        with (patch.object(sys, "argv", ["changelog.py", "--rev", source]),
              redirect_stdout(StringIO())):
            self.assertEqual(0, release.changelog.main())
        self.assertEqual(original, path.read_text())
        self.assertEqual("", self.git("status", "--porcelain"))
        generate = release.changelog.render_changes
        generate.reset_mock()
        rendered = release_candidate.render(candidate, snapshot, history)
        generate.assert_called_once_with(source, baseline, skill=None, path="")
        self.assertIn("## v0.1.1\n\n### Changes\n\n- Add feature", rendered)
        self.assertIn("### Added skills\n\n- `gamma`", rendered)
        self.assertTrue(rendered.endswith(toolkit_section))
        self.assertNotIn("## alpha/v0.1.0", rendered)
        self.assertNotIn("Prepared candidate", rendered)
        self.assertNotIn("Published from", rendered)
        self.assertEqual(baselines, release_candidate.read_candidate(rendered).baselines)

        path.write_text("# Changelog\n")
        missing_history = self.commit("docs: remove the historical section")
        candidate = release_candidate.Candidate(missing_history, candidate.versions, baselines, {})
        with self.assertRaisesRegex(skills.SkillError, "must match verified published releases"):
            release_candidate.render(candidate, snapshot, history)


    def test_consecutive_lifecycles_preserve_history_and_retry_each_candidate(self):
        catalog_path = self.root / "catalog.json"
        log_path = self.root / "CHANGELOG.md"
        original = skills.read_catalog(catalog_path)
        legacy = copy.deepcopy(original)
        for _, entry in skills.catalog_entries(legacy):
            entry["version"] = "0.1.0"
        catalog_path.write_text(json.dumps(legacy) + "\n")
        log_path.write_text("# Changelog\n\n## v0.1.0\n\n- Previously published.\n")
        baseline = self.commit("chore: historical release fixture")
        old_target = release.Target(None, "0.1.0")
        archived = self.workspace / "historical"
        packaging.build_batch(packaging.plan(baseline, "toolkit", []), archived)
        old_bytes = {path.name: path.read_bytes() for path in archived.iterdir()}
        remote = FakeGitHub(baseline)
        remote.tags[old_target.tag] = baseline
        remote.files[1] = {path.name: {"name": path.name, "state": "uploaded",
                                      "size": size, "digest": digest}
                           for path in archived.iterdir() for size, digest in [release.file_digest(path)]}
        remote.records[old_target.tag] = {
            "tag_name": old_target.tag, "id": 1, "draft": False, "prerelease": False,
            "published_at": "2026-11-29T00:00:00Z",
            "body": f"<!-- engineering-agent-skills-release {baseline} "
                    f"{remote.files[1][packaging.SUMS]['digest']} -->",
        }
        previous_release = copy.deepcopy((remote.records, remote.files, remote.tags))

        catalog_path.write_text(json.dumps(original) + "\n")
        log_path.write_text("# Changelog\n\n## Unreleased\n\n- Verify public behavior.\n"
                            "- **BREAKING:** Replace the old option.\n\n"
                            "## v0.1.0\n\n- Previously published.\n")
        self.source = self.commit("feat: support public checks")
        remote.tip = self.source
        proposal = release_prepare.prepare_proposal(self.source, remote, {"PREPARE_VERSIONS": "toolkit=minor"})
        target, = proposal.candidate.targets
        self.assertEqual("v0.2.0", target.tag)
        self.assertEqual(1, proposal.files["CHANGELOG.md"].count("## v0.1.0\n"))
        self.assertEqual(1, proposal.files["CHANGELOG.md"].count("## v0.2.0\n"))
        self.assertIn("- Previously published.", proposal.files["CHANGELOG.md"])
        self.assertNotIn("Unreleased", proposal.files["CHANGELOG.md"])
        self.assertNotIn("Add feature", proposal.files["CHANGELOG.md"])
        self.assertIn("**Development version:** `0.2.0`", proposal.files["README.md"])
        self.assertEqual({"v0.1.0": baseline}, proposal.candidate.baselines)

        for name, content, error in (
            ("CHANGELOG.md", proposal.files["CHANGELOG.md"].replace("## v0.2.0", "## v1.0.0"),
             "Invalid release preparation metadata"),
            ("CHANGELOG.md", proposal.files["CHANGELOG.md"].replace(
                "## v0.2.0", "## Unreleased\n\n- Premature notes.\n\n## v0.2.0"),
             "Invalid release preparation metadata"),
            ("CHANGELOG.md", proposal.files["CHANGELOG.md"].replace("Verify public behavior", "Manual edit"),
             "does not match its verified history"),
            ("catalog.json", proposal.files["catalog.json"].replace('"0.2.0"', '"0.2.1"'),
             "Catalog changes disagree"),
            (".codex-plugin/plugin.json", self.plugin.read_text(), "plugin.json does not match"),
        ):
            with self.subTest(name=name, error=error):
                bad = release_prepare.Proposal(proposal.candidate, proposal.files | {name: content}, "", "")
                revision = release_prepare.make_commit(bad, None)
                _, snapshot = versioning.baseline_snapshot(revision)
                with self.assertRaisesRegex(skills.SkillError, error):
                    release_candidate.verify(release.Plan(revision, snapshot, [target]), release.released_history(remote),
                                             regenerate=True)

        result, errors, minor, pull = hosted_apply(remote, None, increment="minor")
        self.assertEqual(0, result, errors)
        self.assertEqual("chore(release): prepare v0.2.0", pull.args[0]["title"])
        self.assertEqual(proposal.files["CHANGELOG.md"], self.git("show", f"{minor}:CHANGELOG.md") + "\n")
        self.verify_release_cycle(
            remote, minor, "0.2.0", ("Verify public behavior.", "**BREAKING:** Replace the old option."),
            ("Previously published.",))
        minor_history = release_candidate.sections(log_path.read_text())
        published_minor = copy.deepcopy(remote.records["v0.2.0"])
        minor_assets = copy.deepcopy(remote.files[published_minor["id"]])

        # Start development on main by adding the next Unreleased entry to the published changelog.
        next_notes = "Clarify the public check diagnostic."
        log_path.write_text(log_path.read_text().replace(
            "## v0.2.0\n", f"## Unreleased\n\n- {next_notes}\n\n## v0.2.0\n"))
        development = self.commit("docs: record the next diagnostic change")
        remote.tip = development
        with patch.object(remote, "releases", return_value=list(previous_release[0].values())):
            with self.assertRaisesRegex(skills.SkillError, "unfinished release preparation"):
                release_prepare.prepare_proposal(development, remote, {"PREPARE_VERSIONS": "toolkit=patch"})
        self.verify_changelog_cli(development, remote)

        result, errors, patch_revision, pull = hosted_apply(remote, minor, increment="patch")
        self.assertEqual(0, result, errors)
        self.assertEqual("chore(release): prepare v0.2.1", pull.args[0]["title"])
        self.verify_release_cycle(
            remote, patch_revision, "0.2.1", (next_notes,), ("Verify public behavior.", "Previously published."))
        changelog_text = log_path.read_text()
        self.assertEqual({"v0.2.1": f"- {next_notes}", **minor_history}, release_candidate.sections(changelog_text))
        candidate = release_candidate.read_candidate(changelog_text)
        self.assertEqual({"v0.1.0": baseline, "v0.2.0": minor}, candidate.baselines)
        self.assertEqual(1, changelog_text.count(release_candidate.PREPARATION_HEADER))
        self.assertEqual(published_minor, remote.records["v0.2.0"])
        self.assertEqual(minor_assets, remote.files[published_minor["id"]])
        self.assertEqual(minor, remote.tags["v0.2.0"])
        self.assertEqual(previous_release[0][old_target.tag], remote.records[old_target.tag])
        self.assertEqual(previous_release[1][1], remote.files[1])
        self.assertEqual(previous_release[2][old_target.tag], remote.tags[old_target.tag])
        packaging.verify_batch(archived, baseline)
        self.assertEqual(old_bytes, {path.name: path.read_bytes() for path in archived.iterdir()})

    def verify_changelog_cli(self, revision, remote):
        path = self.root / "CHANGELOG.md"
        original = path.read_bytes()
        with (patch.object(release.changelog, "GitHub", return_value=remote),
              patch.object(sys, "argv", ["changelog.py", "--rev", revision]),
              redirect_stdout(StringIO()), redirect_stderr(StringIO()) as errors):
            self.assertEqual(0, release.changelog.main(), errors.getvalue())
            sys.argv.append("--check")
            self.assertEqual(0, release.changelog.main(), errors.getvalue())
        self.assertEqual(original, path.read_bytes())
        self.assertEqual("", self.git("status", "--porcelain"))

    def verify_release_cycle(self, remote, revision, version, expected_notes, historical_notes):
        self.git("merge", "--ff-only", revision)
        remote.tip = revision
        self.verify_changelog_cli(revision, remote)
        plan = release.plan_for_revision(revision, "toolkit", [], False)
        target, = plan.targets
        self.assertEqual(version, plan.snapshot.catalog["version"])
        self.assertEqual({version}, {package.version for package in plan.snapshot.packages.values()})
        self.assertEqual([], versioning.released_toolkit_issues(
            release.released_history(remote).toolkit.snapshot, plan.snapshot))
        bundle = self.workspace / f"bundle-{version}"
        duplicate = self.workspace / f"duplicate-{version}"
        release.prepare(plan, remote, bundle)
        release.prepare(plan, remote, duplicate)
        self.assertEqual(release.bundle_files(plan, bundle), release.bundle_files(plan, duplicate))
        assets = bundle / target.directory / release.ASSETS
        manifest = json.loads((assets / packaging.MANIFEST).read_text())
        self.assertEqual((revision, version), (manifest["source_revision"], manifest["toolkit_version"]))
        self.assertEqual({"alpha": version, "beta": version}, manifest["skills"])
        self.assertTrue((assets / target.zip_name).is_file())
        for file in bundle.rglob("*"):
            if file.is_file():
                self.assertEqual(file.read_bytes(), (duplicate / file.relative_to(bundle)).read_bytes())
        notes = (bundle / target.directory / release.NOTES).read_text()
        for note in expected_notes:
            self.assertIn(note, notes)
        self.assertIn(f"--rev {revision}", notes)
        for note in historical_notes:
            self.assertNotIn(note, notes)

        env = {"RELEASE_PUBLICATION_ENABLED": "true", "GITHUB_ACTIONS": "true",
               "GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_REF": "refs/heads/main", "GITHUB_SHA": revision}
        publish_plan = release.Plan(revision, plan.snapshot, plan.targets, publish=True)
        original_events = remote.events[:]
        start_ci = len(remote.ci_revisions)
        remote.blocked_ci.add(revision)
        with self.assertRaisesRegex(skills.SkillError, "Required CI incomplete"):
            release.publish(publish_plan, remote, bundle, env)
        self.assertEqual(original_events, remote.events)
        remote.blocked_ci.clear()
        remote.tags[target.tag] = release.released_history(remote).toolkit.commit
        with self.assertRaisesRegex(skills.SkillError, "points to a different commit"):
            release.publish(publish_plan, remote, bundle, env)
        self.assertEqual(original_events, remote.events)
        del remote.tags[target.tag]
        remote.fail_upload = True
        with self.assertRaisesRegex(skills.SkillError, "fixture upload interrupted"):
            release.publish(publish_plan, remote, bundle, env)
        release.publish(publish_plan, remote, bundle, env)
        events = remote.events[:]
        release.publish(publish_plan, remote, bundle, env)
        self.assertEqual(events, remote.events)
        self.assertEqual(revision, remote.tags[target.tag])
        self.assertEqual([revision] * 5, remote.ci_revisions[start_ci:])
        self.verify_changelog_cli(revision, remote)


if __name__ == "__main__":
    unittest.main()
