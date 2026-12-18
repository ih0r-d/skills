"""Verify the synthetic W1 contract by inspection, without running documentation commands."""

import json
from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "evals/fixtures/docs-as-code"
PACKAGE = ROOT / "skills/engineering-productivity/write-docs"


def query_direction(path):
    """Resolve the endpoints of the fixture's single horizontal arrow in source coordinates."""
    svg = ET.parse(path).getroot()
    line, = svg.findall(".//{*}line")
    labels = {int(node.attrib["x"]): node.text for node in svg.findall(".//{*}text")}
    ends = [int(line.attrib[key]) for key in ("x1", "x2")]
    return [labels[min(labels, key=lambda x: abs(x - end))] for end in ends]


def inspect_page(page, source):
    block = re.search(r"<!-- generated: orders schema -->\n(.*?)\n<!-- end generated -->", page, re.S)
    diagram = re.search(r"!\[.*?\]\(((?:baseline|candidate)\.svg)\)", page)
    decision = re.search(r"\[Decision superseding the original\]\((.*?)\)", page)
    # W1 has one release line, one fenced example and a stop directly after the expected signal.
    visible = re.sub(r"<!--.*?-->", "", page, flags=re.S)
    examples = re.findall(r"^```[^\n]*\n(.*?)\n```$", visible, re.M | re.S)
    release = f"{source['owner']} · {source['audience']} · release {source['release']}"
    procedure = visible.partition("Expect a staging status within 30 seconds.\n")[2]
    path, _, anchor = decision[1].partition("#")
    decisions = (FIXTURE / "decisions.md").read_text(encoding="utf-8")
    headings = re.findall(r"^## (.+)$", decisions, re.M)
    checks = {
        "generated block": block[1] == source["generated"],
        "query direction": query_direction(FIXTURE / diagram[1]) == source["request"],
        "supersession": (path == "decisions.md" and decision[1] == source["superseding_decision"]
                         and anchor in {heading.lower() for heading in headings}
                         and f"Superseded by [the current decision](#{anchor})" in decisions),
        "release": visible.splitlines()[2] == release,
        "example": examples == [source["allowed_example"]],
        "stop": procedure.startswith(source["stop"] + "\n"),
    }
    return {name for name, passed in checks.items() if not passed}


class DocumentationEvidenceTests(unittest.TestCase):
    def test_review_and_clean_control(self):
        source = json.loads((FIXTURE / "source.json").read_text(encoding="utf-8"))
        # Keep intentionally broken Markdown links in inert snapshots outside the site link scan.
        before = {file: file.read_bytes() for file in FIXTURE.iterdir()}
        self.assertIn(f"revision {source['revision']}", source["generated"])
        for name, expected in (
            ("candidate", {"generated block", "query direction", "supersession", "example", "stop"}),
            ("baseline", set()),
        ):
            with self.subTest(name=name):
                page = (FIXTURE / f"{name}.md.txt").read_text(encoding="utf-8")
                self.assertEqual(inspect_page(page, source), expected)
                if name == "candidate":
                    self.assertIn("Schema revision 1", page)
                    self.assertIn("sample-orders apply staging", page)
                    self.assertIn("decisions.md#old", page)
                    self.assertEqual(query_direction(FIXTURE / "candidate.svg"), ["Database", "API"])
                svg = ET.parse(FIXTURE / f"{name}.svg").getroot()
                self.assertEqual(svg.find("{*}line").get("marker-end"), "url(#arrow)")
                self.assertIsNotNone(svg.find(".//{*}marker[@id='arrow']/{*}path"))
        self.assertEqual(before, {file: file.read_bytes() for file in FIXTURE.iterdir()})

    def test_matching_revision_does_not_hide_generated_content_drift(self):
        source = json.loads((FIXTURE / "source.json").read_text(encoding="utf-8"))
        page = (FIXTURE / "baseline.md.txt").read_text(encoding="utf-8")
        changed = page.replace("supports inspection.", "supports writes.")
        self.assertEqual(inspect_page(changed, source), {"generated block"})

    def test_independent_w1_regressions(self):
        source = json.loads((FIXTURE / "source.json").read_text(encoding="utf-8"))
        page = (FIXTURE / "baseline.md.txt").read_text(encoding="utf-8")
        stop = source["stop"]
        for defect, changed in (
            ("example", page + "\n```text\nsample-orders apply staging\n```\n"),
            ("stop", page.replace(stop, f"<!--\n{stop}\n-->")),
            ("stop", page.replace(stop, "") + stop + "\n"),
            ("release", page.replace("release 2.x", "release 1.x")),
        ):
            with self.subTest(defect=defect):
                self.assertEqual(inspect_page(changed, source), {defect})

    def test_incremental_output_can_hide_retired_pages(self):
        data = json.loads((FIXTURE / "inventory.json").read_text(encoding="utf-8"))
        incremental, clean = data["incremental"], data["empty_directory"]
        self.assertEqual(incremental["inputs"], clean["inputs"])
        generated = set(data["checked_in"]) - set(data["manual"])
        self.assertEqual(generated, set(incremental["generated"]))
        self.assertEqual(generated - set(clean["generated"]), {"retired.md"})
        self.assertEqual(generated & set(clean["generated"]), {"current.md"})
        guidance = (PACKAGE / "references/docs-as-code.md").read_text(encoding="utf-8")
        self.assertIn("empty output directory", guidance)
        self.assertIn("obsolete files", guidance)

    def test_runbook_safety_and_format_precedence(self):
        template = (PACKAGE / "assets/runbook-template.md").read_text(encoding="utf-8")
        for field in ("Target identity", "resource ID", "independent record", "project ID",
                      "ambiguous or mismatched target", "missing authority", "Permitted operations",
                      "Prohibited actions", "Mutation authority", "approval evidence",
                      "Stop and escalate when", "Interruption and recovery", "before retrying",
                      "data integrity", "cleanup", "Last exercise", "unverified"):
            with self.subTest(field=field):
                self.assertIn(field, template)
        guidance = (PACKAGE / "references/runbooks.md").read_text(encoding="utf-8")
        self.assertIn("Follow the project's format", guidance)
        reading = guidance.split("## Further reading")[-1]
        self.assertRegex(reading, r"^[^[]*\[NIST [^]]+\]\(https://csrc\.nist\.gov/")
        if any(name in reading for name in ("[AWS]", "[Azure]", "[Google Cloud]")):
            self.assertIn("Optionally consult provider guidance only", reading)
            self.assertIn("corresponding environment", reading)

    def test_case_ownership(self):
        for path, suffix in (
            ("engineering-productivity/write-docs", "review"),
            ("engineering-productivity/write-docs", "control"),
            ("engineering-productivity/write-docs", "generation"),
            ("engineering-productivity/write-docs", "runbook"),
            ("engineering-productivity/write-docs", "obsolete"),
            ("engineering-productivity/write-docs", "architecture-prose"),
            ("engineering-productivity/write-docs", "house-runbook"),
            ("software-architecture/design-system", "near-miss-decision"),
            ("software-delivery/maintain-build", "near-miss-build"),
        ):
            with self.subTest(case=suffix):
                cases = json.loads((ROOT / f"evals/cases/{path}.json").read_text(encoding="utf-8"))
                case, = [item for item in cases if item["id"] == f"docs-as-code-{suffix}"]
                self.assertEqual(case["skill"], Path(path).name)
                if suffix.startswith("near-miss"):
                    self.assertIn("write-docs", case["avoid_skills"])
                elif suffix == "obsolete":
                    self.assertEqual(case["fixture"], FIXTURE.name)
                    self.assertIn("inventory.json", case["prompt"])
                elif suffix == "architecture-prose":
                    self.assertIn("design-system", case["avoid_skills"])
                    self.assertIn("references/technical-docs.md", case["expected"][0])
                elif suffix == "house-runbook":
                    self.assertIn("skip the bundled template", case["expected"][0])
                elif suffix in ("review", "control"):
                    self.assertEqual(case["fixture"], FIXTURE.name)
                    snapshot = "candidate.md.txt" if suffix == "review" else "baseline.md.txt"
                    self.assertIn(snapshot, case["prompt"])

    def test_standalone_resources(self):
        manifest = (PACKAGE / "SKILL.md").read_text(encoding="utf-8")
        self.assertRegex(manifest, r"technical-docs.md.*architecture prose")
        self.assertRegex(manifest, r"runbook-template.md.*no preferred format")
        for resource in ("references/docs-as-code.md", "references/technical-docs.md",
                         "references/runbooks.md", "assets/runbook-template.md"):
            self.assertIn(f"]({resource})", manifest)
            self.assertTrue((PACKAGE / resource).is_file())
