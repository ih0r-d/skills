"""Check category membership against the canonical filesystem layout."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from toolkit import installer as skills

APPROVED_PUBLIC_CATALOG = {
    "software-engineering": {"implement", "prototype", "review-code", "refactor-code"},
    "software-architecture": {"design-system", "review-architecture"},
    "bug-fixing-and-reliability": {"debug", "analyze-performance", "analyze-incident"},
    "testing-and-quality-assurance": {"test-code", "review-security"},
    "software-delivery": {
        "maintain-build", "maintain-containers", "manage-ci-cd", "manage-git", "release-software", "deploy",
        "manage-infrastructure",
    },
    "engineering-productivity": {
        "clarify-requirements", "write-spec", "plan-work", "bootstrap-project", "write-docs", "handoff",
    },
}


class CatalogTests(unittest.TestCase):
    def test_repository_catalog_matches_approved_public_assignments(self) -> None:
        catalog = json.loads(skills.CATALOG.read_text(encoding="utf-8"))
        self.assertEqual(APPROVED_PUBLIC_CATALOG, {
            category["id"]: {entry["id"] for entry in category["skills"]} for category in catalog["categories"]
        })

    def test_repository_catalog_covers_filesystem(self) -> None:
        self.assertEqual(24, len(skills.available_skills()))
        self.assertEqual([], skills.validate_catalog(
            skills.CATALOG, set(skills.available_skills()), skills.discover_skill_locations()))

    def test_bundled_references_are_directly_discoverable(self) -> None:
        for name in skills.available_skills():
            with self.subTest(skill=name):
                package = skills.skill_path(name)
                manifest = package / "SKILL.md"
                _, body = skills.split_manifest(manifest.read_text(encoding="utf-8"))
                links = {(package / unquote(urlsplit(link).path)).resolve()
                         for link in skills.inline_destinations(body) if not urlsplit(link).scheme}
                references = set((package / "references").rglob("*.md"))
                self.assertFalse(references - links, references - links)

    def test_rejects_category_misplacement_and_unregistered_directories(self) -> None:
        misplaced = skills.SKILLS / "software-architecture/review-code"
        extra = skills.SKILLS / "software-engineering/unregistered-skill"
        issues = skills.validate_catalog(
            skills.CATALOG, set(skills.available_skills()),
            [misplaced, extra],
        )
        self.assertTrue(any("must be under category 'software-engineering'" in issue for issue in issues), issues)
        self.assertTrue(any("unregistered skill directory" in issue for issue in issues), issues)

    def test_empty_categories_are_valid(self) -> None:
        self.assertEqual([], self.issues(["review-code"], [], {"review-code"}))

    def test_rejects_missing_and_unknown_skill_ids(self) -> None:
        issues = self.issues(["unlisted-quality"], [], {"review-code"})
        self.assertEqual(["catalog.json: unknown skill 'unlisted-quality'",
                          "catalog.json: missing skill 'review-code'"], issues)

    def test_rejects_duplicate_skill_ids_within_and_across_categories(self) -> None:
        for first, second in ((["review-code", "review-code"], []), (["review-code"], ["review-code"])):
            with self.subTest(first=first, second=second):
                self.assertEqual(["catalog.json: duplicate skill 'review-code'"],
                                 self.issues(first, second, {"review-code"}))

    def test_rejects_invalid_skill_ids(self) -> None:
        issues = self.issues(["review-code", "../implement", False], [], {"review-code"})
        self.assertEqual(["catalog.json: invalid skill ID '../implement' in 'engineering'",
                          "catalog.json: invalid skill ID False in 'engineering'"], issues)

    def test_validates_initial_product_and_skill_versions(self) -> None:
        data = self.sample_catalog(["review-code"], [])
        catalog = skills.parse_catalog(json.dumps(data).encode())
        self.assertEqual("engineering-agent-skills", catalog["name"])
        self.assertEqual("0.1.0", catalog["version"])
        self.assertEqual([("engineering", {"id": "review-code"})],
                         list(skills.catalog_entries(catalog)))

    def test_rejects_missing_and_malformed_catalog_fields(self) -> None:
        cases = (
            ({"name": "other"}, {}, "product name"),
            ({"version": "v0.1.0"}, {}, "product version"),
            ({"version": None}, {}, "product version"),
            ({}, {"version": "0.01.0"}, "expected a skill object"),
            ({}, {"version": None}, "expected a skill object"),
            ({}, {"path": "redundant"}, "expected a skill object"),
            ({"categories": []}, {}, "nonempty categories list"),
        )
        for root, entry, message in cases:
            with self.subTest(root=root, entry=entry):
                data = self.sample_catalog(["review-code"], [])
                data["categories"][0]["skills"][0].update(entry)
                data.update(root)
                with self.assertRaisesRegex(skills.SkillError, message):
                    skills.parse_catalog(json.dumps(data).encode())
        data = self.sample_catalog(["review-code"], [])
        del data["version"]
        with self.assertRaisesRegex(skills.SkillError, "product version"):
            skills.parse_catalog(json.dumps(data).encode())
        data = self.sample_catalog(["review-code"], [])

    def test_rejects_duplicate_fields_and_string_based_current_catalog(self) -> None:
        with self.assertRaisesRegex(skills.SkillError, "duplicate JSON key 'version'"):
            skills.parse_catalog(b'{"version":"0.1.0","version":"0.2.0"}')
        legacy = b'{"categories":[{"id":"engineering","name":"Engineering","skills":["review-code"]}]}'
        with self.assertRaisesRegex(skills.SkillError, "expected a skill object"):
            skills.parse_catalog(legacy)
        with self.assertRaisesRegex(skills.SkillError, "expected a skill object"):
            skills.parse_catalog(b'{"name":"engineering-agent-skills","version":"0.1.0",' + legacy[1:],
                                 allow_legacy=True)

    def issues(self, first: list, second: list, available: set[str]) -> list[str]:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "catalog.json"
            path.write_text(json.dumps(self.sample_catalog(first, second)), encoding="utf-8")
            return skills.validate_catalog(path, available)

    @staticmethod
    def sample_catalog(first: list, second: list) -> dict:
        categories = [
            {"id": category, "name": category.title(),
             "skills": [{"id": entry} for entry in entries]}
            for category, entries in (("engineering", first), ("architecture", second))
        ]
        return {"name": "engineering-agent-skills", "version": "0.1.0", "categories": categories}
