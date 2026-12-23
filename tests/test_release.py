"""Test release preparation and publication with local commits and a fake remote."""

from __future__ import annotations

import copy
from http.client import IncompleteRead
from io import BytesIO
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
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from toolkit.release import github as github_release
from toolkit.release import publish as release
from toolkit import installer as skills
from toolkit import versioning


class FakeGitHub:
    def __init__(self, tip: str) -> None:
        self.tip = tip
        self.protected = True
        self.reviewers = True
        self.tags: dict[str, str] = {}
        self.records: dict[str, dict] = {}
        self.files: dict[int, dict] = {}
        self.events: list[tuple] = []
        self.fail_upload = False
        self.fail_publish: str | None = None
        self.latest: str | None = None
        self.blocked_ci: set[str] = set()
        self.ci_revisions: list[str] = []

    def default_branch(self) -> tuple[str, str, bool]:
        return "main", self.tip, self.protected

    def has_release_reviewers(self) -> bool:
        return self.reviewers

    def require_source_ci(self, commit: str) -> None:
        self.ci_revisions.append(commit)
        if commit in self.blocked_ci:
            raise skills.SkillError(f"Required CI incomplete for {commit}")

    def tag_commit(self, tag: str, *, annotated: bool = False) -> str | None:
        return self.tags.get(tag)

    def ensure_annotated_tag(self, tag: str, commit: str, message: str) -> None:
        if tag in self.tags and self.tags[tag] != commit:
            raise skills.SkillError(f"Release tag {tag} already points to a different commit")
        if tag not in self.tags:
            self.tags[tag] = commit
            self.events.append(("tag", tag, message))

    def releases(self) -> list[dict]:
        return copy.deepcopy(list(self.records.values()))

    def assets(self, release_id: int) -> list[dict]:
        return copy.deepcopy(list(self.files[release_id].values()))

    def release(self, release_id: int) -> dict:
        return copy.deepcopy(next(record for record in self.records.values() if record["id"] == release_id))

    def create_draft(self, tag: str, commit: str, title: str, notes: Path) -> dict:
        if tag in self.records or self.tags.get(tag) != commit:
            raise AssertionError("Draft creation needs an unused release and the approved tag")
        release_id = len(self.records) + 1
        self.files[release_id] = {}
        self.records[tag] = {"tag_name": tag, "id": release_id, "draft": True, "prerelease": False,
                             "body": notes.read_text(encoding="utf-8"), "published_at": None}
        self.events.append(("draft", tag))
        return copy.deepcopy(self.records[tag])

    def upload(self, release_id: int, path: Path) -> None:
        record = self.release(release_id)
        tag = record["tag_name"]
        if not record["draft"]:
            raise AssertionError("Cannot upload to a published release")
        assets = self.files[release_id]
        if path.name in assets:
            raise AssertionError("Cannot replace an uploaded asset")
        size, digest = release.file_digest(path)
        assets[path.name] = {"name": path.name, "size": size, "digest": digest, "state": "uploaded"}
        self.events.append(("upload", tag, path.name))
        if self.fail_upload:
            self.fail_upload = False
            raise skills.SkillError("fixture upload interrupted")

    def publish(self, release_id: int, *, latest: bool, branch: str) -> dict:
        if branch != "main":
            raise AssertionError("Expected protected default branch")
        record = next(item for item in self.records.values() if item["id"] == release_id)
        tag = record["tag_name"]
        if self.fail_publish == tag:
            self.fail_publish = None
            raise skills.SkillError("fixture publication interrupted")
        if not record["draft"]:
            raise AssertionError("Cannot republish an existing release")
        record.update(draft=False, published_at="2026-11-29T00:00:00Z")
        self.events.append(("publish", tag, latest))
        if latest:
            self.latest = tag
        return copy.deepcopy(record)


@unittest.skipUnless(shutil.which("git"), "Git is required for release planning")
class ReleaseTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name).resolve()
        self.root = self.workspace / "source"
        self.root.mkdir()
        root = patch.object(skills, "REPOSITORY", self.root)
        root.start()
        self.addCleanup(root.stop)
        renderer = patch.object(release.changelog, "render_changes", return_value="")
        renderer.start()
        self.addCleanup(renderer.stop)
        # These fixtures exercise historic bundles and the existing publication
        # protocol. The merged-preparation gate is exercised end-to-end separately.
        gate = patch.object(release.release_candidate, "verify", return_value=None)
        gate.start()
        self.addCleanup(gate.stop)
        self.git_env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                        "GIT_ALLOW_PROTOCOL": "", "GIT_TERMINAL_PROMPT": "0"}
        self.git("init", "-q")
        self.catalog = {"name": "engineering-agent-skills", "version": "0.1.0", "categories": [
            {"id": "engineering", "name": "Engineering", "skills": [
                {"id": "alpha"}, {"id": "beta"},
            ]},
        ]}
        for skill in ("alpha", "beta"):
            folder = self.root / "skills/engineering" / skill
            folder.mkdir(parents=True)
            (folder / "SKILL.md").write_text(f"---\nname: {skill}\ndescription: Fixture.\n---\n# Instructions\n",
                                             encoding="utf-8")
        self.commit = self.record_commit()
        self.remote = FakeGitHub(self.commit)
        self.bundle = self.workspace / "bundle"

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-c", "user.name=Release Fixture", "-c", "user.email=fixture@example.invalid",
                               *args], cwd=self.root, env=self.git_env, capture_output=True, check=True,
                              text=True, timeout=10).stdout.strip()

    def record_commit(self, message: str = "Fixture snapshot") -> str:
        (self.root / "catalog.json").write_text(json.dumps(self.catalog), encoding="utf-8")
        self.git("add", "--all")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def change(self, skill: str, version: str) -> None:
        self.catalog["version"] = version
        with (self.root / "skills/engineering" / skill / "SKILL.md").open("a", encoding="utf-8") as file:
            file.write(f"Change for {version}.\n")

    def env(self, **overrides: str) -> dict[str, str]:
        return {"GITHUB_ACTIONS": "true", "GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_SHA": self.commit,
                "GITHUB_REF": "refs/heads/main", **overrides}

    def authorized(self, *tags: str, **options: str) -> tuple[release.Plan, dict]:
        env = self.env(RELEASE_PUBLISH="true", RELEASE_PUBLICATION_ENABLED="true",
                       **options)
        plan = release.plan_from_env(env)
        self.remote.tags.update({tag: plan.commit for tag in tags})
        return plan, env

    def seed(self, commit: str, target: release.Target) -> None:
        """Seed a historical record using canonical per-target artifact bytes."""
        _, snapshot = versioning.baseline_snapshot(commit)
        plan = release.Plan(commit, snapshot, [target])
        bundle = self.workspace / f"seed-{len(self.remote.records)}"
        release.prepare(plan, FakeGitHub(commit), bundle)
        directory = bundle / target.directory
        self.remote.tags[target.tag] = commit
        self.remote.create_draft(target.tag, commit, target.title, directory / release.NOTES)
        release_id = self.remote.records[target.tag]["id"]
        for path in (directory / release.ASSETS).iterdir():
            self.remote.upload(release_id, path)
        self.remote.publish(release_id, latest=target.skill is None, branch="main")
        self.remote.events.clear()

    def test_initial_toolkit_prepare_needs_no_tags_or_publication_permissions(self) -> None:
        plan = release.plan_from_env(self.env())
        self.assertEqual(["v0.1.0"], [target.tag for target in plan.targets])
        release.prepare(plan, self.remote, self.bundle)
        self.assertEqual(1, len(release.bundle_files(plan, self.bundle)))
        notes = (self.bundle / "toolkit/notes.md").read_text(encoding="utf-8")
        self.assertIn("No user-facing changes in this release", notes)
        self.assertNotIn("Included skill versions", notes)
        self.assertNotIn("`alpha` `0.1.0`", notes)
        self.assertEqual([], self.remote.events)
        self.assertEqual({}, self.remote.tags)
        self.assertEqual("", self.git("status", "--porcelain"))

    def test_unavailable_github_history_blocks_release_preparation_and_publication(self) -> None:
        plan, env = self.authorized("v0.1.0")
        release.prepare(plan, self.remote, self.bundle)
        with patch.object(self.remote, "releases", side_effect=release.GitHubError("Release history unavailable")):
            with self.assertRaisesRegex(release.GitHubError, "Release history unavailable"):
                release.prepare(plan, self.remote, self.workspace / "blocked")
            with self.assertRaisesRegex(release.GitHubError, "Release history unavailable"):
                release.publish(plan, self.remote, self.bundle, env)
        self.assertFalse((self.workspace / "blocked").exists())
        self.assertEqual([], self.remote.events)

    def test_independent_skill_release_modes_are_rejected(self) -> None:
        for mode, options in (("skills", {"RELEASE_SKILLS": "beta,alpha"}),
                              ("combined", {"RELEASE_ALL_SKILLS": "true"})):
            with self.subTest(mode=mode), self.assertRaisesRegex(skills.SkillError, "unified toolkit version"):
                release.plan_from_env(self.env(RELEASE_MODE=mode, **options))
    def test_retiring_skill_keeps_historical_toolkit_snapshot_and_tag_protection(self) -> None:
        historical = release.plan_for_revision(self.commit, "toolkit", [], False)
        self.catalog["categories"][0]["skills"].pop()
        shutil.rmtree(self.root / "skills/engineering/beta")
        refined = self.record_commit()
        current = release.plan_for_revision(refined, "toolkit", [], False)
        self.assertEqual(["v0.1.0"], [target.tag for target in current.targets])
        self.assertEqual({"alpha", "beta"}, set(historical.snapshot.packages))
        self.remote.tags["v0.1.0"] = self.commit
        with self.assertRaisesRegex(skills.SkillError, r"Tag v0\.1\.0 already points to a different commit"):
            release.prepare(current, self.remote, self.bundle)
        self.assertFalse(self.bundle.exists())
    def test_input_validation_rejects_missing_selection_injection_and_wrong_approval(self) -> None:
        for options in ({"RELEASE_REVISION": "HEAD"}, {"RELEASE_MODE": "other"}, {"RELEASE_MODE": "skills"},
                        {"RELEASE_MODE": "skills", "RELEASE_SKILLS": "alpha; echo unsafe"},
                        {"RELEASE_MODE": "combined", "RELEASE_SKILLS": "alpha,,beta"},
                        {"RELEASE_MODE": "combined", "RELEASE_SKILLS": "alpha", "RELEASE_ALL_SKILLS": "true"},
                        {"RELEASE_ALL_SKILLS": "true"},
                        {"RELEASE_PUBLISH": "maybe"}):
            with self.subTest(options=options), self.assertRaises(skills.SkillError):
                release.plan_from_env(self.env(**options))

    def test_publication_gate_requires_manual_authorization_and_protected_ancestry(self) -> None:
        plan, env = self.authorized("v0.1.0")
        release.prepare(plan, self.remote, self.bundle)
        for overrides in ({"RELEASE_PUBLICATION_ENABLED": "false"}, {"GITHUB_EVENT_NAME": "push"},
                          {"GITHUB_ACTIONS": "false"}, {"GITHUB_REF": "refs/heads/topic"}):
            with self.subTest(overrides=overrides), self.assertRaises(skills.SkillError):
                release.publish(plan, self.remote, self.bundle, {**env, **overrides})
        self.remote.protected = False
        with self.assertRaisesRegex(skills.SkillError, "protected default branch"):
            release.publish(plan, self.remote, self.bundle, env)
        self.remote.protected = True
        self.remote.reviewers = False
        with self.assertRaisesRegex(skills.SkillError, "required reviewers"):
            release.publish(plan, self.remote, self.bundle, env)
        self.remote.reviewers = True
        self.remote.tip = "a" * 40
        with self.assertRaisesRegex(skills.SkillError, "reachable"):
            release.publish(plan, self.remote, self.bundle, env)
        self.assertEqual([], self.remote.events)

    def test_publication_creates_tag_automatically_and_retry_preserves_it(self) -> None:
        plan, env = self.authorized("v0.1.0")
        release.prepare(plan, self.remote, self.bundle)
        self.remote.tags.clear()
        release.publish(plan, self.remote, self.bundle, env)
        self.assertEqual(plan.commit, self.remote.tags["v0.1.0"])
        self.assertIn(("tag", "v0.1.0", "v0.1.0\n"), self.remote.events)
        events = self.remote.events.copy()
        release.publish(plan, self.remote, self.bundle, env)
        self.assertEqual(events, self.remote.events)
        self.remote.tags["v0.1.0"] = "a" * 40
        with self.assertRaisesRegex(skills.SkillError, "no longer resolves to its recorded commit"):
            release.publish(plan, self.remote, self.bundle, env)
    def test_toolkit_history_uses_unified_skill_versions(self) -> None:
        self.seed(self.commit, release.Target(None, "0.1.0"))
        self.change("alpha", "0.1.1")
        newer = self.record_commit("feat: update alpha")
        self.seed(newer, release.Target(None, "0.1.1"))
        history = release.released_history(self.remote)
        self.assertEqual(newer, history.toolkit.commit)
        self.assertEqual({"0.1.1"}, {item.version for item in history.toolkit.snapshot.packages.values()})
    def test_release_notes_are_toolkit_level_and_preserve_integrity_marker(self) -> None:
        self.seed(self.commit, release.Target(None, "0.1.0"))
        self.change("alpha", "0.1.1")
        commit = self.record_commit("feat: improve alpha")
        history = release.released_history(self.remote)
        plan = release.plan_for_revision(commit, "toolkit", [], False)
        sums = self.workspace / "SHA256SUMS"
        sums.write_text("Fixture checksum file", encoding="utf-8")
        target = plan.targets[0]
        notes = release.release_notes(plan, target, history, sums)
        self.assertEqual((commit, release.file_digest(sums)[1]), release.marker(notes, target.tag))
        self.assertIn("No user-facing changes in this release", notes)
        self.assertNotIn("Included skill versions", notes)
        self.assertNotIn("Independent skill release", notes)
    def test_renamed_repository_resolves_published_toolkit_baseline(self) -> None:
        self.seed(self.commit, release.Target(None, "0.1.0"))
        record = self.remote.records["v0.1.0"]
        record["html_url"] = "https://github.com/example/former-name/releases/tag/v0.1.0"
        responses = {"/releases?per_page=100&page=1": self.remote.releases(),
                     "/git/ref/tags/v0.1.0": {"ref": "refs/tags/v0.1.0",
                     "object": {"type": "commit", "sha": self.remote.tags["v0.1.0"]}},
                     f"/releases/{record['id']}/assets?per_page=100&page=1": [
                         {"id": index, **asset} for index, asset in enumerate(self.remote.assets(record["id"]), 1)]}
        api = "https://api.github.com/repos/ih0r-d/skills"
        remote = github_release.GitHub("ih0r-d/skills", "mock-token")
        def respond(request, *, timeout):
            self.assertTrue(request.full_url.startswith(api + "/"))
            return BytesIO(json.dumps(responses[request.full_url.removeprefix(api)]).encode())
        with patch.object(remote.opener, "open", side_effect=respond):
            history = release.released_history(remote)
        self.assertEqual(self.commit, history.toolkit.commit)
    def test_same_version_product_snapshot_is_immutable(self) -> None:
        self.seed(self.commit, release.Target(None, "0.1.0"))
        self.change("alpha", "0.1.0")
        changed = self.record_commit("feat: changed without version bump")
        plan = release.plan_from_env(self.env(RELEASE_REVISION=changed))
        with self.assertRaisesRegex(skills.SkillError, "already released version 0.1.0"):
            release.prepare(plan, self.remote, self.bundle)
    def test_incomplete_or_inconsistent_published_history_fails_closed(self) -> None:
        self.seed(self.commit, release.Target(None, "0.1.0"))
        self.remote.tags["v0.1.0"] = "a" * 40
        with self.assertRaisesRegex(skills.SkillError, "no longer resolves"):
            release.released_history(self.remote)
        self.remote.tags["v0.1.0"] = self.commit
        self.remote.files[1].pop("manifest.json")
        with self.assertRaisesRegex(skills.SkillError, "Incomplete or conflicting assets"):
            release.released_history(self.remote)

    def test_history_rejects_inconsistent_skill_content_at_one_published_version(self) -> None:
        self.seed(self.commit, release.Target(None, "0.1.0"))
        self.change("alpha", "0.1.0")
        self.seed(self.record_commit(), release.Target("alpha", "0.1.0"))
        with self.assertRaisesRegex(skills.SkillError, "Published history reused alpha 0.1.0"):
            release.released_history(self.remote)

    def test_drafts_and_unrelated_tags_are_not_baselines(self) -> None:
        self.remote.tags["v0.2.0"] = "a" * 40  # A tag without a GitHub Release.
        self.remote.records["v0.9.0"] = {"id": 1, "tag_name": "v0.9.0", "draft": True}
        self.remote.records["docs-2026"] = {"id": 2, "tag_name": "docs-2026", "draft": False}
        history = release.released_history(self.remote)
        self.assertIsNone(history.toolkit)
        self.assertEqual({}, history.skills)
        release.prepare(release.plan_from_env(self.env()), self.remote, self.bundle)
        self.assertEqual([], self.remote.events)

    def test_duplicate_published_release_is_idempotent_and_preserves_latest(self) -> None:
        toolkit, env = self.authorized("v0.1.0")
        release.prepare(toolkit, self.remote, self.bundle)
        release.publish(toolkit, self.remote, self.bundle, env)
        actions = self.remote.events.copy()
        release.publish(toolkit, self.remote, self.bundle, env)
        self.assertEqual(actions, self.remote.events)
        self.assertEqual("v0.1.0", self.remote.latest)
    def test_retry_resumes_partial_upload_and_publication_without_replacing_assets(self) -> None:
        plan, env = self.authorized("v0.1.0")
        release.prepare(plan, self.remote, self.bundle)
        self.remote.fail_upload = True
        with self.assertRaisesRegex(skills.SkillError, "upload interrupted"):
            release.publish(plan, self.remote, self.bundle, env)
        self.assertTrue(self.remote.records["v0.1.0"]["draft"])
        self.remote.fail_publish = "v0.1.0"
        with self.assertRaisesRegex(skills.SkillError, "publication interrupted"):
            release.publish(plan, self.remote, self.bundle, env)
        self.assertTrue(self.remote.records["v0.1.0"]["draft"])
        release.publish(plan, self.remote, self.bundle, env)
        self.assertFalse(self.remote.records["v0.1.0"]["draft"])
        self.assertEqual(3, sum(event[0] == "upload" for event in self.remote.events))
    def test_starter_asset_blocks_retry_until_manually_removed(self) -> None:
        plan, env = self.authorized("v0.1.0")
        release.prepare(plan, self.remote, self.bundle)
        upload = self.remote.upload

        def interrupted_upload(release_id, path):
            if self.remote.files[release_id]:
                self.remote.files[release_id][path.name] = {
                    "name": path.name, "size": 0, "state": "starter", "digest": None,
                }
                raise release.GitHubError("upstream upload failed", status=502, transient=True)
            upload(release_id, path)

        with patch.object(self.remote, "upload", side_effect=interrupted_upload):
            with self.assertRaisesRegex(skills.SkillError, "incomplete, failed, or duplicate release asset"):
                release.publish(plan, self.remote, self.bundle, env)
        record = self.remote.records["v0.1.0"]
        self.assertTrue(record["draft"])
        assets = self.remote.files[record["id"]]
        starter, = (name for name, asset in assets.items() if asset["state"] == "starter")
        uploaded, = (name for name, asset in assets.items() if asset["state"] == "uploaded")
        original = assets[uploaded].copy()
        events = self.remote.events.copy()
        with self.assertRaisesRegex(skills.SkillError, "incomplete, failed, or duplicate release asset"):
            release.publish(plan, self.remote, self.bundle, env)
        self.assertEqual(events, self.remote.events)

        del assets[starter]  # Simulate the maintainer removing only the empty starter asset.
        release.publish(plan, self.remote, self.bundle, env)
        self.assertFalse(record["draft"])
        self.assertEqual(original, assets[uploaded])
        self.assertEqual(1, self.remote.events.count(("upload", "v0.1.0", uploaded)))

    def test_create_uses_id_even_if_drafts_are_missing_from_listing(self) -> None:
        plan, env = self.authorized("v0.1.0")
        release.prepare(plan, self.remote, self.bundle)
        with patch.object(self.remote, "releases", return_value=[]) as listings:
            release.publish(plan, self.remote, self.bundle, env)
        listings.assert_called_once()
        self.assertEqual([("draft", "v0.1.0")], [event for event in self.remote.events if event[0] == "draft"])
        self.assertFalse(self.remote.records["v0.1.0"]["draft"])

    def test_truncated_creation_response_reconciles_without_repeating_post(self) -> None:
        plan, env = self.authorized("v0.1.0")
        release.prepare(plan, self.remote, self.bundle)
        original = self.remote.create_draft

        api = github_release.GitHub("example/project", "fixture-token")

        def create_then_truncate(*args):
            original(*args)
            api.request("/releases", method="POST", fields={"draft": True})

        with patch.object(api.opener, "open", return_value=TruncatedResponse()) as request:
            with patch.object(self.remote, "releases", side_effect=[[], [], self.remote.records.values()]):
                with patch.object(self.remote, "create_draft", side_effect=create_then_truncate) as create:
                    with patch.object(release.time, "sleep") as sleep:
                        release.publish(plan, self.remote, self.bundle, env)
        request.assert_called_once()
        self.assertEqual("POST", request.call_args.args[0].get_method())
        create.assert_called_once()
        self.assertEqual(1, sum(event[0] == "draft" for event in self.remote.events))
        self.assertFalse(self.remote.records["v0.1.0"]["draft"])
        sleep.assert_called_once()

    def test_unknown_creation_outcome_stops_after_bounded_read_checks(self) -> None:
        plan, env = self.authorized("v0.1.0")
        release.prepare(plan, self.remote, self.bundle)
        api = github_release.GitHub("example/project", "fixture-token")
        api.tag_commit = self.remote.tag_commit
        with patch.object(api.opener, "open", return_value=TruncatedResponse()) as request:
            with patch.object(self.remote, "create_draft", wraps=api.create_draft) as create:
                with patch.object(release.time, "sleep") as sleep:
                    with self.assertRaisesRegex(skills.SkillError, "outcome is unknown"):
                        release.publish(plan, self.remote, self.bundle, env)
        request.assert_called_once()
        create.assert_called_once()
        self.assertEqual(3, sleep.call_count)
        self.assertEqual([], self.remote.events)

    def test_recovery_id_preserves_existing_draft_and_assets_for_historical_source(self) -> None:
        plan, env = self.authorized("v0.1.0")
        release.prepare(plan, self.remote, self.bundle)
        directory = self.bundle / "toolkit"
        draft = self.remote.create_draft("v0.1.0", self.commit, "Toolkit", directory / release.NOTES)
        self.remote.upload(draft["id"], directory / release.ASSETS / "manifest.json")
        (self.root / "workflow.txt").write_text("Updated tooling\n", encoding="utf-8")
        self.remote.tip = self.record_commit("fix(ci): use updated workflow tooling")
        env.update(GITHUB_SHA=self.remote.tip, RELEASE_REVISION=self.commit, RELEASE_RECOVER_DRAFTS="v0.1.0=1")
        recovery = release.plan_from_env(env)
        self.assertEqual(plan, recovery)
        with patch.object(self.remote, "releases", return_value=[]):
            release.publish(recovery, self.remote, self.bundle, env)
        self.assertFalse(self.remote.records["v0.1.0"]["draft"])
        self.assertEqual(3, sum(event[0] == "upload" for event in self.remote.events))
        self.assertEqual(1, sum(event[0] == "draft" for event in self.remote.events))

    def test_unrelated_draft_and_tampered_transfer_are_preserved(self) -> None:
        plan, env = self.authorized("v0.1.0")
        release.prepare(plan, self.remote, self.bundle)
        asset = self.bundle / "toolkit/assets/manifest.json"
        original = asset.read_bytes()
        asset.write_bytes(original + b" ")
        with self.assertRaisesRegex(skills.SkillError, "manifest.json"):
            release.publish(plan, self.remote, self.bundle, env)
        asset.write_bytes(original)
        self.remote.records["v0.1.0"] = {"tag_name": "v0.1.0", "id": 1, "draft": True,
                                        "prerelease": False, "body": "New draft from elsewhere"}
        with self.assertRaisesRegex(skills.SkillError, "no verified source"):
            release.publish(plan, self.remote, self.bundle, env)
        self.assertEqual([], self.remote.events)


class TruncatedResponse(BytesIO):
    def read(self, *args):
        raise IncompleteRead(b'{"id":', 3)


class GitHubProtocolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.remote = github_release.GitHub("example/project", "mock-token")

    def test_source_ci_requires_exact_main_push_and_all_required_jobs(self) -> None:
        commit = "a" * 40
        run = {"id": 42, "head_sha": commit, "head_branch": "main", "event": "push",
               "run_number": 8, "run_attempt": 2, "status": "completed", "conclusion": "success"}
        jobs = [
            {"id": number, "run_id": 42, "head_sha": commit, "name": name,
             "status": "completed", "conclusion": "success"}
            for number, name in enumerate(("validate (ubuntu-latest, 3.10)", "static-checks"), start=1)
        ]

        def check(runs, checks):
            return patch.object(self.remote, "request", side_effect=[
                {"total_count": len(runs), "workflow_runs": runs},
                {"total_count": len(checks), "jobs": checks},
            ])

        with check([run], jobs) as request:
            self.remote.require_source_ci(commit)
        self.assertEqual(
            [f"/actions/workflows/validate.yml/runs?branch=main&event=push&head_sha={commit}&per_page=100",
             "/actions/runs/42/attempts/2/jobs?per_page=100"],
            [entry.args[0] for entry in request.call_args_list],
        )
        # An earlier workflow could fail overall because an optional job failed.
        with check([run | {"conclusion": "failure"}], jobs):
            self.remote.require_source_ci(commit)
        for runs in ([], [run | {"head_sha": "b" * 40}], [run | {"event": "pull_request"}],
                     [run | {"head_branch": "feature"}], [run | {"status": "in_progress"}],
                     [run, run | {"id": 43, "run_number": 9, "status": "in_progress"}]):
            with self.subTest(runs=runs), check(runs, jobs) as request:
                with self.assertRaisesRegex(skills.SkillError, "Validate skills"):
                    self.remote.require_source_ci(commit)
                request.assert_called_once()
        for required in jobs:
            other = [job for job in jobs if job != required]
            for checks in (other, other + [required | {"conclusion": "skipped"}],
                           other + [required | {"head_sha": "b" * 40}]):
                with self.subTest(required=required["name"], checks=checks), check([run], checks):
                    with self.assertRaisesRegex(skills.SkillError, re.escape(required["name"])):
                        self.remote.require_source_ci(commit)
        with patch.object(self.remote, "request", return_value={"total_count": 2, "workflow_runs": [run]}):
            with self.assertRaisesRegex(skills.SkillError, "Incomplete GitHub Actions listing"):
                self.remote.require_source_ci(commit)

    def test_pagination_and_incomplete_pages(self) -> None:
        records = [{"id": number} for number in range(100)]
        with patch.object(self.remote, "request", side_effect=[records, [{"id": 100}]]):
            self.assertEqual(101, len(self.remote.releases()))
        with patch.object(self.remote, "request", side_effect=[records, [{"id": 2}]]):
            with self.assertRaisesRegex(skills.SkillError, "duplicated"):
                self.remote.releases()

    def test_upload_uses_current_repository_and_release_id(self) -> None:
        remote = github_release.GitHub("ih0r-d/skills", "mock-token")
        with patch.object(Path, "read_bytes", return_value=b"zip"):
            with patch.object(remote.opener, "open", return_value=BytesIO(b"{}")) as opener:
                remote.upload(42, Path("artifact.zip"))
        request = opener.call_args.args[0]
        self.assertEqual("https://uploads.github.com/repos/ih0r-d/skills/releases/42/assets?name=artifact.zip",
                         request.full_url)
        self.assertEqual("POST", request.get_method())
        self.assertEqual(b"zip", request.data)

    def test_repository_redirect_fails_with_current_name_guidance(self) -> None:
        url = "https://api.github.com/repos/example/project/releases?per_page=100&page=1"
        redirect = HTTPError(url, 301, "Moved Permanently",
                             {"Location": "https://api.github.com/repositories/123/releases"}, None)
        with patch.object(self.remote.opener, "open", side_effect=redirect) as opener:
            with self.assertRaisesRegex(skills.SkillError, "Use the repository's current owner/name"):
                self.remote.releases()
        opener.assert_called_once()

    def test_annotated_tag_is_peeled_and_exact_ref_checked(self) -> None:
        target = "alpha/v0.1.0"
        ref = {"ref": "refs/tags/" + target, "object": {"type": "tag", "sha": "a" * 40}}
        tag = {"object": {"type": "commit", "sha": "b" * 40}}
        with patch.object(self.remote, "request", side_effect=[ref, tag]):
            self.assertEqual("b" * 40, self.remote.tag_commit(target, annotated=True))
        lightweight = ref | {"object": tag["object"]}
        with patch.object(self.remote, "request", return_value=lightweight):
            with self.assertRaisesRegex(skills.SkillError, "must be annotated"):
                self.remote.tag_commit(target, annotated=True)
        with patch.object(self.remote, "request", return_value=ref):
            with self.assertRaisesRegex(skills.SkillError, "exact tag"):
                self.remote.tag_commit("beta/v0.1.0")

    def test_pull_listing_scopes_and_encodes_head_filter(self) -> None:
        with patch.object(self.remote, "request", return_value=[]) as request:
            self.assertEqual([], self.remote.preparation_pulls("release/prepare"))
        owner = self.remote.repository.split("/")[0]
        request.assert_called_once_with(f"/pulls?state=open&head={owner}%3Arelease%2Fprepare&per_page=100&page=1")

    def test_create_requires_exact_existing_tag_and_captures_rest_response(self) -> None:
        with patch.object(self.remote, "tag_commit", return_value=None):
            with patch.object(self.remote, "request") as request:
                with self.assertRaisesRegex(skills.SkillError, "existing tag"):
                    self.remote.create_draft("v0.1.0", "a" * 40, "Toolkit", Path("notes.md"))
                request.assert_not_called()
        with patch.object(self.remote, "tag_commit", return_value="a" * 40):
            with patch.object(Path, "read_text", return_value="fixture body"):
                with patch.object(self.remote, "request", return_value={"id": 42}) as request:
                    record = self.remote.create_draft("v0.1.0", "a" * 40, "Toolkit", Path("notes.md"))
        self.assertEqual(42, record["id"])
        self.assertEqual(("/releases",), request.call_args.args)
        self.assertEqual("POST", request.call_args.kwargs["method"])
        self.assertEqual({"tag_name": "v0.1.0", "name": "Toolkit", "body": "fixture body",
                          "draft": True, "prerelease": False, "make_latest": "false"},
                         request.call_args.kwargs["fields"])

    def test_automatic_annotated_tag_creation_is_idempotent_and_never_moves_refs(self) -> None:
        commit = "a" * 40
        tag_object = "b" * 40
        with patch.object(self.remote, "tag_commit", side_effect=[None, commit, commit]) as read:
            with patch.object(self.remote, "request", side_effect=[{"sha": tag_object}, {"ref": "refs/tags/v0.1.1"}]) as write:
                self.remote.ensure_annotated_tag("v0.1.1", commit, "v0.1.1\n")
        self.assertEqual([("/git/tags",), ("/git/refs",)], [call.args for call in write.call_args_list])
        self.assertEqual("POST", write.call_args_list[0].kwargs["method"])
        self.assertEqual({"tag": "v0.1.1", "message": "v0.1.1\n", "object": commit, "type": "commit"},
                         write.call_args_list[0].kwargs["fields"])
        self.assertEqual({"ref": "refs/tags/v0.1.1", "sha": tag_object}, write.call_args_list[1].kwargs["fields"])
        self.assertEqual(2, read.call_count)
        with patch.object(self.remote, "tag_commit", return_value=commit):
            with patch.object(self.remote, "request") as write:
                self.remote.ensure_annotated_tag("v0.1.1", commit, "v0.1.1\n")
                write.assert_not_called()
        with patch.object(self.remote, "tag_commit", return_value="c" * 40):
            with self.assertRaisesRegex(skills.SkillError, "different commit"):
                self.remote.ensure_annotated_tag("v0.1.1", commit, "v0.1.1\n")

    def test_reads_retry_transient_errors_and_writes_are_sent_once(self) -> None:
        def outage():
            return HTTPError("https://api.github.com/", 503, "Fixture outage", {}, None)

        with patch.object(github_release.time, "sleep") as sleep:
            with patch.object(self.remote.opener, "open", side_effect=[outage(), BytesIO(b"[]")]) as opener:
                self.assertEqual([], self.remote.releases())
            self.assertEqual(2, opener.call_count)
            sleep.assert_called_once()
        with patch.object(self.remote.opener, "open", side_effect=outage()) as opener:
            with self.assertRaisesRegex(github_release.GitHubError, "PATCH /releases/42"):
                self.remote.publish(42, latest=False, branch="main")
            opener.assert_called_once()

    def test_direct_read_waits_for_release_id_visibility(self) -> None:
        with patch.object(github_release.time, "sleep"):
            with patch.object(self.remote, "request", side_effect=[None, None, {"id": 42}]) as request:
                self.assertEqual({"id": 42}, self.remote.release(42))
        self.assertEqual([("/releases/42",)] * 3, [call.args for call in request.call_args_list])

    def test_truncated_get_uses_bounded_read_retries(self) -> None:
        attempts = (*github_release.RETRY_DELAYS, None)
        with patch.object(github_release.time, "sleep") as sleep:
            responses = [TruncatedResponse() for _ in github_release.RETRY_DELAYS] + [BytesIO(b"[]")]
            with patch.object(self.remote.opener, "open", side_effect=responses) as opener:
                self.assertEqual([], self.remote.releases())
            self.assertEqual(len(attempts), opener.call_count)
            self.assertEqual(len(github_release.RETRY_DELAYS), sleep.call_count)
        with patch.object(github_release.time, "sleep"):
            responses = [TruncatedResponse() for _ in attempts]
            with patch.object(self.remote.opener, "open", side_effect=responses) as opener:
                with self.assertRaisesRegex(github_release.GitHubError, "GET /releases"):
                    self.remote.releases()
            self.assertEqual(len(attempts), opener.call_count)

    def test_approval_environment_must_have_required_reviewers(self) -> None:
        environment = {"name": "release-publication", "protection_rules": []}
        with patch.object(self.remote, "request", return_value=environment):
            self.assertFalse(self.remote.has_release_reviewers())
            environment["protection_rules"] = [{"type": "required_reviewers", "reviewers": [{"type": "Team"}]}]
            self.assertTrue(self.remote.has_release_reviewers())
