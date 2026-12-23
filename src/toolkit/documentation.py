#!/usr/bin/env python3
"""Generate or check the catalog block in the repository README."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from toolkit.evaluation import cases as evaluation_cases
from toolkit import installer as skills

ROOT = skills.REPOSITORY
README = ROOT / "README.md"
BEGIN = "<!-- BEGIN GENERATED SKILL CATALOG -->"
END = "<!-- END GENERATED SKILL CATALOG -->"


def markdown_cell(value: str) -> str:
    return value.replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ").strip()


def development_version(catalog: dict[str, Any]) -> str:
    return f"**Development version:** `{catalog['version']}`"


def render_catalog(catalog: dict[str, Any], inventory: dict[str, int]) -> str:
    script_label = "script" if inventory["scripts"] == 1 else "scripts"
    lines = [
        development_version(catalog),
        "",
        f"**Inventory:** {inventory['skills']} skills · {inventory['categories']} categories · "
        f"{inventory['references']} references · {inventory['assets']} assets · "
        f"{inventory['scripts']} {script_label} · "
        f"{inventory['evaluation_cases']} evaluation cases.",
        "",
        "| Category | Skills |",
        "| --- | --- |",
    ]
    for category in catalog["categories"]:
        links = [f"[`{entry['id']}`](skills/{category['id']}/{entry['id']}/SKILL.md)"
                 for entry in category["skills"]]
        lines.append(f"| {markdown_cell(category['name'])} | {' · '.join(links)} |")
    return "\n".join(lines)


def replace_generated_section(readme: str, generated: str) -> str:
    if readme.count(BEGIN) != 1 or readme.count(END) != 1:
        raise ValueError("README must contain exactly one generated catalog begin/end marker pair")
    start = readme.index(BEGIN) + len(BEGIN)
    end = readme.index(END)
    if end < start:
        raise ValueError("README generated catalog markers are out of order")
    return readme[:start] + "\n\n" + generated + "\n\n" + readme[end:]


def load_catalog_content() -> tuple[dict[str, Any], dict[str, int]]:
    from toolkit import validation as validate_yaml

    try:
        catalog = skills.read_catalog()
        locations = skills.discover_skill_locations()
        issues = skills.catalog_layout_issues(catalog, {location.name for location in locations}, locations)
        if issues:
            raise ValueError("catalog validation failed: " + "; ".join(issues))

        for directory in sorted(locations):
            manifest = directory / "SKILL.md"
            try:
                fields = validate_yaml.skill_fields(manifest.read_text(encoding="utf-8"))
            except (OSError, skills.SkillError, validate_yaml.yaml.YAMLError, ValueError) as error:
                raise ValueError(f"{manifest}: cannot parse skill metadata: {error}") from error
            if fields.get("name") != directory.name:
                raise ValueError(f"{manifest}: frontmatter name does not match catalog ID {directory.name!r}")
            description = fields.get("description")
            if not isinstance(description, str) or not description.strip():
                raise ValueError(f"{manifest}: description must be a non-empty YAML string")

        def resource_count(kind: str) -> int:
            return sum(1 for directory in (ROOT / "skills").glob(f"*/*/{kind}")
                       for path in directory.rglob("*") if path.is_file())

        inventory = {
            "skills": len(locations),
            "categories": len(catalog["categories"]),
            "references": resource_count("references"),
            "assets": resource_count("assets"),
            "scripts": resource_count("scripts"),
            "evaluation_cases": len(evaluation_cases.load_cases()),
        }
        return catalog, inventory
    except (OSError, KeyError, TypeError, skills.SkillError, ValueError) as error:
        raise ValueError(f"cannot generate catalog from repository metadata: {error}") from error


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="check freshness without modifying README.md")
    args = parser.parse_args()
    try:
        catalog, inventory = load_catalog_content()
        generated = render_catalog(catalog, inventory)
        current = README.read_text(encoding="utf-8")
        updated = replace_generated_section(current, generated)
    except (OSError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1

    if args.check:
        if updated != current:
            print("STALE: README skill catalog or inventory differs from the repository; run `task docs:generate`.",
                  file=sys.stderr)
            return 1
        print("PASS: generated README skill catalog is current")
        return 0

    if updated != current:
        README.write_text(updated, encoding="utf-8")
    print("WROTE: README skill catalog updated" if updated != current else "OK: README skill catalog is current")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
