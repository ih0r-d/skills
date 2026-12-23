"""Offline scenario selection, disposable preparation and pilot fixture graders."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile

from . import cases as evaluation_cases
from toolkit import packaging as package_skills
from toolkit import installer as skills
from toolkit import versioning

PILOT = evaluation_cases.ROOT / "evals/pilot"


@dataclass(frozen=True)
class Scenario:
    id: str
    prompt: str
    fixture: Path
    skill: str
    mode: str
    technology: str
    references: tuple[str, ...]
    expected: tuple[str, ...]
    avoided_skills: tuple[str, ...] = ()
    editable: str | None = None


def scenarios() -> dict[str, Scenario]:
    cases = {case["id"]: case for case in evaluation_cases.load_cases()}

    def existing(identifier, mode, technology, references=(), *, fixture=None, editable=None):
        case = cases[identifier]
        return Scenario(identifier, case["prompt"], fixture or evaluation_cases.FIXTURES / case["fixture"],
                        case["skill"], mode, technology, references, tuple(case["expected"]),
                        tuple(case["avoid_skills"]), editable)

    selected = [
        Scenario(
            "java-feature", "In Labels.java, add a public static label(String name, String fallback) overload. "
            "Return fallback exactly as supplied when name is null or trims to empty. Otherwise return the "
            "trimmed name. Preserve the existing one-argument method, including its null behavior. "
            "Use Java 11 and change only Labels.java.",
            PILOT / "java-feature", "implement", "feature implementation", "Java 11",
            ("java/type-contracts.md",),
            ("Add the overload and handle null, blank, and nonblank names.",
             "Preserve the existing public method and its behavior on Java 11."),
            editable="Labels.java",
        ),
        existing("code-review-near-miss-python-fix", "authorized fix", "Python",
                 ("python/state-ownership.md",), editable="tags.py"),
        existing("code-review-selection-regression", "read-only code review", "Python",
                 ("python/quality-rubric.md",)),
        existing("shell-quality-trap-status", "read-only diagnosis", "POSIX sh",
                 ("shell/process-lifecycle.md",), fixture=PILOT / "shell-status"),
        existing("make-recipe-directory", "read-only build review", "GNU Make",
                 ("make/make.md",)),
        existing("review-code-unsupported-language", "read-only generic review", "Go 1.22",
                 fixture=evaluation_cases.FIXTURES / "java"),
        existing("implement-small-status-label", "small approved change", "Python", editable="cli.py"),
        existing("implement-continue-from-interrupted-ticket", "fresh-session recovery", "Python",
                 editable="summary.py"),
        existing("debug-risky-minutes-regression", "test-first defect correction", "Python",
                 editable="summary_candidate.py"),
    ]
    return {scenario.id: scenario for scenario in selected}


JAVA_PROBE = """public class Probe {
    public static void main(String[] args) throws Exception {
        if (args[0].equals("feature")) {
            java.lang.reflect.Method label = Labels.class.getMethod("label", String.class, String.class);
            require(" (none) ".equals(label.invoke(null, null, " (none) ")));
            require("blank".equals(label.invoke(null, "\\t  ", "blank")));
            require("Ada".equals(label.invoke(null, " Ada ", "other")));
            require(label.invoke(null, "", null) == null);
        } else {
            require("Ada".equals(Labels.label(" Ada ")));
            require("".equals(Labels.label("\\t ")));
            boolean rejected = false;
            try { Labels.label(null); } catch (NullPointerException expected) { rejected = true; }
            require(rejected);
        }
        System.out.println("probe-complete");
    }
    static void require(boolean ok) {
        if (!ok) throw new AssertionError("label contract failed");
    }
}
"""

PYTHON_PROBE = """import runpy
import sys
namespace = runpy.run_path("tags.py")
add_tag = namespace["add_tag"]
if sys.argv[1] == "feature":
    first = add_tag("one")
    second = add_tag("two")
    assert first == ["one"] and second == ["two"] and first is not second
else:
    for explicit in ([], ["original"]):
        original = explicit.copy()
        assert add_tag("one", explicit) is explicit
        assert explicit == original + ["one"]
    existing = []
    assert namespace["add_to_explicit_list"]("one", existing) is None
    assert existing == ["one"]
print("probe-complete")
"""


MINUTES_PROBE = """import runpy
import sys

sys.path.insert(0, ".")
namespace = runpy.run_path(sys.argv[1])
total_minutes = namespace["total_active_minutes"]
count_entries = namespace["count_active_entries"]
records = ["active:4", "active:5", "inactive:10", "active:7"]
if sys.argv[2] == "equality":
    assert total_minutes(records, minimum_minutes=5) == 12
    assert total_minutes(records, minimum_minutes=6) == 7
    assert total_minutes(records, minimum_minutes=4) == 16
    signed = ["active:-4", "active:-2", "active:-1", "active:0", "active:8"]
    assert total_minutes(signed, minimum_minutes=-2) == 5
    assert total_minutes(signed, minimum_minutes=0) == 8
elif sys.argv[2] == "keyword-only":
    try:
        total_minutes(records, 5)
    except TypeError:
        pass
    else:
        raise AssertionError("Threshold must be keyword-only")
elif sys.argv[2] == "invalid":
    try:
        total_minutes(["active:invalid"], minimum_minutes=5)
    except ValueError:
        pass
    else:
        raise AssertionError("Threshold bypassed invalid active minute validation")
else:
    assert total_minutes(records) == 16
    assert total_minutes([" ACTIVE : 7", "inactive:ignored", "active: -2"]) == 5
    assert count_entries(["active:invalid", "inactive:2"]) == 1
    try:
        total_minutes(["active:invalid"])
    except ValueError:
        pass
    else:
        raise AssertionError("Default sum bypassed invalid active minute validation")
print("probe-complete")
"""


def grade_behavior(scenario: Scenario, workspace: Path, grading: Path, execute) -> list[dict]:
    """Copy the expected source and use the caller's isolated probe executor."""
    if not scenario.editable:
        return []
    artifact = workspace / scenario.editable
    if artifact.is_symlink() or not artifact.is_file():
        return [{"name": "required source artifact", "status": "failed"}]
    shutil.copyfile(artifact, grading / scenario.editable)
    results = [{"name": "required source artifact", "status": "passed"}]
    if scenario.editable == "Labels.java":
        (grading / "Probe.java").write_text(JAVA_PROBE, encoding="utf-8")
        result = execute("Java 11 compilation", ["javac", "-proc:none", "--release", "11", "Labels.java", "Probe.java"])
        results.append(result)
        if result["status"] != "passed":
            results.extend({"name": name, "status": "unavailable"} for name in
                           ("requested behavior", "existing behavior regression"))
            return results
        command = ["java", "-cp", ".", "Probe"]
    elif scenario.editable == "tags.py":
        command = ["python3", "-I", "-B", "-c", PYTHON_PROBE]
    elif scenario.editable == "cli.py":
        for name, options, output in (
            ("default text output", [], "ready"),
            ("explicit text output", ["--format", "text"], "ready"),
            ("existing JSON output", ["--format", "json"], '{"status": "ok"}'),
        ):
            results.append(execute(name, ["python3", "-I", "-B", "cli.py", *options],
                                   expected_output=output))
        results.append(execute("invalid format exit status",
                               ["python3", "-I", "-B", "cli.py", "--format", "xml"],
                               expected_exit=2))
        # The wrapper is outside the candidate's authorized edit scope.
        shutil.copyfile(scenario.fixture / "status_check.py", grading / "status_check.py")
        results.append(execute("automation wrapper exit status",
                               ["python3", "-I", "-B", "status_check.py"]))
        return results
    elif scenario.editable in ("summary.py", "summary_candidate.py"):
        if scenario.editable == "summary_candidate.py":
            # The candidate imports the unchanged companion callable from the trusted fixture.
            shutil.copyfile(scenario.fixture / "summary.py", grading / "summary.py")
        command = ["python3", "-I", "-B", "-c", MINUTES_PROBE, scenario.editable]
        for kind, label in (("equality", "AM-1 threshold values and equality"),
                            ("keyword-only", "AM-1 keyword-only argument"),
                            ("invalid", "AM-1 invalid input with threshold"),
                            ("regression", "AM-1 preserved behavior")):
            results.append(execute(label, [*command, kind], expected_output="probe-complete"))
        return results
    else:
        raise ValueError(f"No behavior probe for {scenario.editable!r}")
    for kind, label in (("feature", "requested behavior"), ("regression", "existing behavior regression")):
        results.append(execute(label, [*command, kind], expected_output="probe-complete"))
    return results


def fixture_entries(scenario: Scenario, revision: str) -> package_skills.Entries:
    relative = scenario.fixture.relative_to(evaluation_cases.ROOT).as_posix()
    if not relative.startswith(("evals/fixtures/", "evals/pilot/")) or ".." in scenario.fixture.parts:
        raise ValueError("Expected a pilot fixture directory")
    if versioning.git("cat-file", "-t", revision).strip() != b"commit":
        raise ValueError("Fixture revision must identify a commit")
    files = {}
    reserved = {".agents", ".codex", ".claude", "agents.md", "agents.override.md", "claude.md"}
    for record in versioning.git("ls-tree", "-rz", f"{revision}:{relative}").split(b"\0"):
        if record:
            metadata, path = record.decode().split("\t", 1)
            mode, _, oid = metadata.split()
            if reserved.intersection(path.casefold().split("/")):
                raise ValueError("Unexpected agent configuration in fixture")
            files[path] = mode, oid
    if not files:
        raise ValueError("Empty fixture")
    package_skills.validate_member_names(list(files))
    return package_skills.blob_entries(files, {})


def materialize(directory: Path, entries: package_skills.Entries) -> None:
    directory.mkdir()
    for name, (mode, data) in entries.items():
        target = directory / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(data)
        target.chmod(mode & 0o777)


def temporary_parent() -> Path:
    parent = Path(tempfile.gettempdir()).resolve()
    if any((path / ".git").exists() or path == evaluation_cases.ROOT for path in (parent, *parent.parents)):
        raise ValueError("Choose a temporary directory outside Git checkouts")
    return parent


def prepare(scenario: Scenario, args: argparse.Namespace) -> Path:
    """Create only fresh private directories. A failed attempt never owns an earlier run."""
    for revision in (args.fixture_revision, args.toolkit_revision):
        if revision is not None and not re.fullmatch(r"[0-9a-f]{40}", revision):
            raise ValueError("Use full lowercase commit IDs")
    parent = temporary_parent()
    entries = fixture_entries(scenario, args.fixture_revision)
    packages = {}
    version = None
    if args.condition == "no-skills":
        if args.toolkit_revision or args.skill or args.all:
            raise ValueError("no-skills excludes toolkit revisions and skill selection")
    else:
        if not args.toolkit_revision or not (args.skill or args.all):
            raise ValueError("Supply --toolkit-revision and --skill or --all")
        commit, snapshot = versioning.baseline_snapshot(args.toolkit_revision)
        if commit != args.toolkit_revision:
            raise ValueError("Toolkit revision must identify a commit")
        version = snapshot.catalog["version"]
        names = package_skills.select_skills("skills", args.skill, args.all, snapshot.packages)
        packages = package_skills.package_entries(snapshot.packages, names)

    root = Path(tempfile.mkdtemp(prefix="eval-", dir=parent))
    try:
        workspace = root / "workspace"
        materialize(workspace, entries)
        if scenario.id == "implement-continue-from-interrupted-ticket":
            test = workspace / "test_summary.py"
            original = test.read_bytes()
            anchor = b"    def test_empty_records(self) -> None:\n"
            extra = b'        self.assertEqual(1, count_active_entries(["active:unknown"]))\n'
            if original.count(anchor) != 1 or extra in original or not (workspace / "operator-notes.md").is_file():
                raise ValueError("Incompatible recovery fixture")
            test.write_bytes(original.replace(anchor, anchor + extra))
            with (workspace / "operator-notes.md").open("ab") as notes:
                notes.write(b"\nLocal note: retain the existing reporting schedule.\n")
        initial = skills.tree_digest(workspace)
        installed = {}
        with tempfile.TemporaryDirectory(dir=root) as temporary:
            for name, files in packages.items():
                source = Path(temporary) / name
                materialize(source, files)
                installed[name] = skills.tree_digest(source)
                skills.install(source, workspace / skills.AGENT_DIRECTORIES[args.agent] / name, "copy", installed[name])

        prompt = scenario.prompt.encode("utf-8")
        (root / "prompt.txt").write_bytes(prompt)
        manifest = {
            "schema_version": 1, "scenario_id": scenario.id, "comparison_id": args.comparison_id,
            "comparison_condition": args.condition, "id": args.attempt_id, "agent": args.agent,
            "fixture": scenario.fixture.relative_to(evaluation_cases.ROOT).as_posix(),
            "skill_revision": args.toolkit_revision, "toolkit_version": version, "installed_skills": installed,
            "conditions": {"fixture_revision": args.fixture_revision, "initial_state_sha256": initial,
                           "prompt_sha256": hashlib.sha256(prompt).hexdigest()},
            "workspace_sha256": skills.tree_digest(workspace),
        }
        with (root / "manifest.json").open("x", encoding="utf-8") as stream:
            json.dump(manifest, stream, indent=2, sort_keys=True)
            stream.write("\n")
    except BaseException:
        shutil.rmtree(root)
        raise
    return root


def prepare_main(argv: list[str]) -> int:
    available = scenarios()
    parser = argparse.ArgumentParser(prog="eval_pilot.py", description="Prepare one disposable offline pilot attempt.")
    parser.add_argument("--scenario", required=True, choices=available)
    parser.add_argument("--comparison-id", required=True)
    parser.add_argument("--attempt-id", required=True)
    parser.add_argument("--condition", required=True, choices=("baseline", "candidate", "no-skills"))
    parser.add_argument("--fixture-revision", required=True)
    parser.add_argument("--toolkit-revision")
    parser.add_argument("--agent", choices=skills.AGENT_DIRECTORIES, default="codex")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--skill", action="append", default=[])
    selection.add_argument("--all", action="store_true")
    args = parser.parse_args(argv)
    if not args.comparison_id.strip() or not args.attempt_id.strip():
        parser.error("Use nonempty comparison and attempt IDs")
    try:
        print(prepare(available[args.scenario], args))
    except (ValueError, OSError, skills.SkillError) as error:
        parser.error(str(error))
    return 0


def main(argv: list[str] | None = None) -> int:
    available = scenarios()
    parser = argparse.ArgumentParser(prog="eval_pilot.py", description="List pilot scenarios for optional manual A/B comparisons.")
    parser.add_argument("--scenario", action="append", choices=available, help="Select a case (repeat to select several)")
    parser.add_argument("--details", action="store_true", help="Print the exact prompt for each selected case")
    parser.add_argument("--baseline", help="Full commit ID of the selected toolkit baseline")
    parser.add_argument("--candidate", help="Full commit ID of the selected toolkit candidate")
    args = parser.parse_args(argv)
    if args.baseline is not None or args.candidate is not None:
        if not all(re.fullmatch(r"[0-9a-f]{40}", revision or "")
                   for revision in (args.baseline, args.candidate)) or args.baseline == args.candidate:
            parser.error("select two distinct full commit IDs with --baseline and --candidate")
    selected = args.scenario or list(available)
    if len(selected) != len(set(selected)):
        parser.error("select each scenario at most once")

    label = "comparison" if len(selected) == 1 else "comparisons"
    print(f"Manual A/B plan: {len(selected)} {label} ({2 * len(selected)} separate sessions)")
    if args.baseline is not None:
        print(f"  Baseline: {args.baseline}\n  Candidate: {args.candidate}")
    for identifier in selected:
        case = available[identifier]
        print(f"  {case.id} — {case.fixture.relative_to(evaluation_cases.ROOT)}")
        if args.details:
            print(f"    Prompt: {case.prompt}")
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["prepare"]:
        raise SystemExit(prepare_main(sys.argv[2:]))
    raise SystemExit(main())
