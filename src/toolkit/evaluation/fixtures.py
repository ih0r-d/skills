"""Promptfoo entry points for two trusted offline fixtures only."""

import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from toolkit.evaluation import grade as eval_grade
from toolkit.evaluation import pilot as eval_pilot
from toolkit.teams import brief as team_brief
from toolkit.teams import execution as team_execution
from toolkit.teams import handoff as team_handoff
from toolkit import versioning
from toolkit.installer import REPOSITORY

HERE = REPOSITORY / "evals/promptfoo"

SKILL = "implement-small-status-label"
VERIFIER = "verifier-confirmed"
# Only the known synthetic fix and unchanged automation wrapper may run locally.
SOURCES = {
    "cli.py": "e4c222e09c3c6fe0b5149f5e2b324b3cc6516d0f1e2ca361f39b607935344c62",
    "status_check.py": "f416b285107cd2dd7e50d8fcce880b8c06ea836d66732d650d9c7d36a8189bd4",
}


def fixture_probe(image, grading, command):
    if image or len(command) < 4 or command[:3] != ["python3", "-I", "-B"] or command[3] not in SOURCES:
        raise ValueError("Unexpected fixture command")
    for source in grading.iterdir():
        if source.is_symlink() or hashlib.sha256(source.read_bytes()).hexdigest() != SOURCES.get(source.name):
            raise ValueError("Unexpected fixture source")
    run = subprocess.run([sys.executable, *command[1:]], cwd=grading, env={"PATH": os.environ["PATH"]},
                         capture_output=True, text=True, timeout=30)
    return run.returncode, run.stdout


def skill_fixture():
    scenario = eval_pilot.scenarios()[SKILL]
    revision = versioning.git("rev-parse", "HEAD").decode().strip()
    args = argparse.Namespace(condition="no-skills", agent="fixture", comparison_id="promptfoo",
                              attempt_id="synthetic", fixture_revision=revision,
                              toolkit_revision=None, skill=[], all=False)
    root = eval_pilot.prepare(scenario, args)
    cli = root / "workspace/cli.py"
    cli.write_bytes(cli.read_bytes().replace(b'else "ok"', b'else "ready"'))
    # As in test_eval_grade, scope the synthetic executor to this fixed fixture.
    with patch.object(eval_grade, "isolated_run", fixture_probe):
        archive, report = eval_grade.grade(root)
    eval_grade.verify(archive)
    return {"output": report["status"], "metadata": {"archive": str(archive), "preparation": str(root)}}


def verifier_fixture():
    fixture = team_execution.decode((HERE / "verifier.json").read_bytes())
    trace = fixture["trace"]
    brief = team_brief.prepare_brief(trace, **fixture["assignment"])
    proposal = team_handoff.ingest(trace, brief, fixture["response"], confirmation=fixture["confirmation"])
    return {"output": proposal["to"], "metadata": {**fixture, "brief": brief, "proposal": proposal}}


def call_api(prompt, options, context):
    if prompt == SKILL:
        return skill_fixture()
    if prompt == VERIFIER:
        return verifier_fixture()
    raise ValueError("Unknown fixture")


def get_assert(output, context):
    case = context["vars"]["scenario"]
    expected = {SKILL: "passed", VERIFIER: "complete"}[case]
    passed = output == expected
    return {"pass": passed, "score": int(passed), "reason": f"{case} expected {expected}, received {output}"}
