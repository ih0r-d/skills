"""Tests for deterministic README catalog rendering and freshness checks."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from toolkit import documentation as generator


class ReadmeGeneratorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.catalog = {"name": "engineering-agent-skills", "version": "0.1.0", "categories": [
            {"id": "software-engineering", "name": "Software | Engineering",
             "skills": [{"id": "sample-skill", "version": "0.1.0"}]},
        ]}
        self.inventory = {"skills": 1, "categories": 1, "references": 2, "assets": 1, "scripts": 0,
                          "evaluation_cases": 3}

    def test_catalog_render_is_deterministic_and_escapes_table_delimiters(self) -> None:
        result = generator.render_catalog(self.catalog, self.inventory)
        self.assertEqual(result, generator.render_catalog(self.catalog, self.inventory))
        self.assertIn("[`sample-skill`](skills/software-engineering/sample-skill/SKILL.md)", result)
        self.assertIn("Software \\| Engineering", result)

    def test_replacement_is_idempotent_and_preserves_handwritten_sections(self) -> None:
        original = f"# Project\n\n{generator.BEGIN}\n\nold\n\n{generator.END}\n\n## Manual section\n"
        generated = generator.render_catalog(self.catalog, self.inventory)
        updated = generator.replace_generated_section(original, generated)
        self.assertEqual(updated, generator.replace_generated_section(updated, generated))
        self.assertIn("## Manual section", updated)
        self.assertEqual(1, updated.count(generator.BEGIN))
        self.assertEqual(1, updated.count(generator.END))

    def test_rejects_missing_or_misordered_markers(self) -> None:
        for text in ("# Missing markers", f"{generator.END}\n{generator.BEGIN}"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                generator.replace_generated_section(text, "generated")

    def test_check_mode_does_not_modify_stale_readme(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            readme = Path(temporary) / "README.md"
            original = f"{generator.BEGIN}\nold\n{generator.END}\n"
            readme.write_text(original, encoding="utf-8")
            catalog_content = (self.catalog, self.inventory)
            with patch.object(generator, "README", readme), \
                    patch.object(generator, "load_catalog_content", return_value=catalog_content), \
                    patch.object(sys, "argv", ["generate_readme.py", "--check"]):
                self.assertEqual(1, generator.main())
            self.assertEqual(original, readme.read_text(encoding="utf-8"))

    def test_write_mode_updates_only_generated_section(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            readme = Path(temporary) / "README.md"
            original = f"# Intro\n\n{generator.BEGIN}\nold\n{generator.END}\n\n## Notes\n"
            readme.write_text(original, encoding="utf-8")
            catalog_content = (self.catalog, self.inventory)
            with patch.object(generator, "README", readme), \
                    patch.object(generator, "load_catalog_content", return_value=catalog_content), \
                    patch.object(sys, "argv", ["generate_readme.py"]):
                self.assertEqual(0, generator.main())
            updated = readme.read_text(encoding="utf-8")
            self.assertTrue(updated.startswith("# Intro\n"))
            self.assertTrue(updated.endswith("## Notes\n"))
            self.assertIn("sample-skill", updated)

    def test_repository_generated_block_lists_each_catalog_skill_once_by_category(self) -> None:
        catalog = json.loads((ROOT / "catalog.json").read_text(encoding="utf-8"))
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        block = readme.split(generator.BEGIN, 1)[1].split(generator.END, 1)[0]
        self.assertIn(f"**Development version:** `{catalog['version']}`", block)
        skill_ids = [entry["id"] for category in catalog["categories"] for entry in category["skills"]]
        self.assertEqual(len(skill_ids), len(set(skill_ids)))
        table_rows = [line for line in block.splitlines() if line.startswith("| ")][2:]
        self.assertEqual(len(catalog["categories"]), len(table_rows))
        for category, row in zip(catalog["categories"], table_rows):
            self.assertTrue(row.startswith(f"| {category['name']} | "))
            for entry in category["skills"]:
                skill = entry["id"]
                link = f"[`{skill}`](skills/{category['id']}/{skill}/SKILL.md)"
                self.assertIn(link, row)
                self.assertEqual(1, block.count(link))


if __name__ == "__main__":
    unittest.main()
