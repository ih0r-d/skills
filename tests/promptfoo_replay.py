"""Optional integration test. Run directly after installing the pinned Promptfoo CLI."""

import json
import os
from pathlib import Path
import subprocess
import sys

SOURCE = str(Path(__file__).resolve().parents[1] / "src")
sys.path.insert(0, SOURCE)

from toolkit.evaluation import replay


def fixture(outcome):
    path = subprocess.check_output([sys.executable, "-B", "tests/test_eval_replay.py", outcome], text=True)
    return Path(path.strip())


def check(trace, mode, model, expected):
    digest = replay.digest(trace)
    run = subprocess.run([sys.executable, "-B", "-m", "toolkit.evaluation.evaluate", "--trace", trace,
                          "--mode", mode, "--model", model, "--digest", digest], text=True,
                         env={**os.environ, "PYTHONPATH": SOURCE},
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90)
    assert replay.digest(trace) == digest
    assert run.returncode == (0 if expected == "passed" else 100), run.stdout
    directory = Path(run.stdout.splitlines()[0].removeprefix("Private evaluation in "))
    report = json.loads((directory / "results.json").read_bytes())["results"]
    row, = report["results"]
    evidence = row["response"]["metadata"]
    assert evidence["usage"]["total_tokens"] == 40 and evidence["trace_tokens"] == 65
    assert row["success"] == (expected == "passed")
    grades = {item["assertion"]["metric"]: item for item in row["gradingResult"]["componentResults"]}
    if mode != "model":
        assert grades.pop("native")["pass"] == (expected not in ("failed", "blocked"))
    if mode != "deterministic":
        assert set(grades) == {"adherence", "quality", "completeness", "simplicity"}
        for name, grade in grades.items():
            assert grade["score"] == int(grade["pass"])
            assert grade["tokensUsed"]["total"] == 15 and grade["reason"]
            assert grade["assertion"]["provider"]["config"]["model"] == model
            assert bool(grade.get("metadata", {}).get("graderError")) == (expected == "unavailable")
            assert grade["pass"] == (expected != "unavailable" and not (name == "quality" and model == "failing"))
    assert evidence["verdict"] == (expected if expected in ("failed", "blocked") else "passed")
    print(mode, model, expected, run.returncode, directory, flush=True)


if __name__ == "__main__":
    trace = fixture("passed")
    for mode in ("deterministic", "model", "hybrid"):
        check(trace, mode, "valid", "passed")
    check(trace, "hybrid", "failing", "quality")
    for model in ("malformed", "missing"):
        check(trace, "hybrid", model, "unavailable")
    for outcome in ("failed", "blocked"):
        check(fixture(outcome), "hybrid", "valid", outcome)
