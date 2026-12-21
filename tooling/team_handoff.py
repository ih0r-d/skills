"""Propose one Change Delivery transition from a delegate response on stdin."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import skills
from team_brief import CONTRACT, prepare_brief
from workflow_contracts import (
    check_observation_records, load_contract, nonempty, record, text_set, validate_trace,
)


def check_brief(trace, brief):
    record(brief, "brief")
    settings = record(brief.get("settings"), "settings")
    expected = prepare_brief(
        trace, skill=brief.get("skill"), task=brief.get("task"), workspace=brief.get("workspace"),
        base=brief.get("base"), probes=brief.get("probes"), model=settings.get("model"),
        reasoning_effort=settings.get("reasoning_effort"), remaining_tokens=brief.get("remaining_tokens"),
    )
    if brief != expected:
        raise ValueError("expected the current delegation brief")
    return expected["response"]


def read_observations(brief, response):
    observations = record(response["observations"], "observations", set(brief["criteria"]))
    records = {}
    for key, item in observations.items():
        record(item, key, {"candidate", "outcome", "probe", "result"})
        if item["probe"] not in brief["probes"]:
            raise ValueError(f"{key}: unauthorized probe")
        result = nonempty(item["result"], f"{key} result")
        records[key] = {"candidate": item["candidate"], "outcome": item["outcome"],
                        "probe": f"{item['probe']} → {result}"}
    check_observation_records({"candidate": brief["candidate"], "criteria": brief["criteria"],
                               "observations": records})
    return records


def independence_gap(response, confirmation):
    session = nonempty(response["session"], "session")
    if response["context"] not in ("fresh", "inherited", "unknown"):
        raise ValueError("unsupported context")
    for field in ("prior_verdict_visible", "read_only"):
        if type(response[field]) is not bool:
            raise ValueError(f"{field}: expected a boolean")
    if confirmation is None:
        return "missing lead confirmation of isolation and read-only access"
    record(confirmation, "confirmation", {"session", "isolation", "source", "read_only_source"})
    for key, value in confirmation.items():
        nonempty(value, key)
    if session != confirmation["session"]:
        return "verifier session differs from confirmed session"
    if confirmation["isolation"] not in ("fresh-session", "isolated-history"):
        return "unsupported isolation evidence"
    if response["context"] != "fresh" or response["prior_verdict_visible"] or not response["read_only"]:
        return "verifier did not confirm fresh, verdict-free, read-only review"
    return None


def implementation_row(row, brief, response, candidate):
    paths = text_set(response["changed_paths"], "changed_paths")
    allowed = set(brief["scope"].splitlines())
    for path in paths:
        if (path not in allowed or "\\" in path or ":" in path or "\0" in path
                or any(part in ("", ".", "..", ".git") for part in path.split("/"))):
            raise ValueError(f"outside approved scope: {path!r}")
    issues = text_set(response["issues"], "issues")
    nonempty(response["evidence"], "implementation evidence")
    revision = response["candidate"]
    if revision is None:
        if paths or not issues:
            raise ValueError("missing candidate requires an interruption without edits")
    elif nonempty(revision, "candidate") == brief["base"]:
        raise ValueError("candidate matches base")
    elif not paths:
        raise ValueError("expected changed paths for candidate")
    if candidate is not None and nonempty(candidate, "confirmed candidate") != revision:
        raise ValueError("candidate differs from lead confirmation")
    checks = record(response["checks"], "checks", set(brief["probes"]))
    results = []
    failed = []
    for probe, item in checks.items():
        record(item, probe, {"candidate", "outcome", "result"})
        if item["candidate"] != revision:
            raise ValueError(f"{probe}: stale check")
        outcome = item["outcome"]
        if outcome not in ("passed", "failed", "blocked") or (revision is None and outcome != "blocked"):
            raise ValueError(f"{probe}: invalid check outcome")
        if outcome != "passed":
            failed.append(probe)
        results.append(f"{probe} [{outcome}] {nonempty(item['result'], 'check result')}")
    row.update(candidate=revision, changed_paths=response["changed_paths"], checks=results,
               implementation={k: response[k] for k in ("execution_id", "task", "workspace", "base",
                                                        "evidence", "issues")})
    if issues:
        cause = "unresolved implementation issues"
    elif failed:
        cause = "checks did not pass: " + ", ".join(failed)
    elif candidate is None:
        cause = "candidate confirmation required"
    else:
        row.update(to="verify")
        return
    row.update(to="blocked", blocker={"action": "execute", "cause": cause, "resume_state": "execute"})


def ingest(trace, brief, response, *, confirmation=None, correction=None, candidate=None):
    """Propose a single row for the lead to inspect and record."""
    template = check_brief(trace, brief)
    record(response, "response", set(template))
    state = brief["state"]
    fields = ("execution_id", "base", "authority") if state == "execute" else ("review_id", "candidate")
    for field in ("task", "workspace", "slice", *fields):
        if response[field] != template[field]:
            raise ValueError(f"stale or mismatched {field}")
    current = trace[-1]
    count = current["corrections_after"]
    row = {key: current[key] for key in ("slice", "dependencies", "completed", "gates")}
    row.update({"from": state, "corrections_before": count, "corrections_after": count,
                "criteria": brief["criteria"]})
    if state == "execute":
        if confirmation is not None or correction is not None:
            raise ValueError("review options require a verifier brief")
        implementation_row(row, brief, response, candidate)
    else:
        if candidate is not None:
            raise ValueError("candidate confirmation requires an implementer brief")
        review_row(row, brief, response, confirmation, correction)
    validate_trace(load_contract(CONTRACT), [*trace, row])
    return row


def review_row(row, brief, response, confirmation, correction):
    observations = read_observations(brief, response)
    row.update(candidate=brief["candidate"], observations=observations,
               review={k: v for k, v in response.items() if k != "observations"},
               confirmation=confirmation)
    outcomes = {item["outcome"] for item in observations.values()}
    cause = independence_gap(response, confirmation)
    if cause is None and "blocked" in outcomes:
        cause = "required observation blocked"
    if cause is None and "failed" in outcomes:
        if not brief["corrections_left"]:
            cause = "correction budget exhausted"
        elif correction is None:
            cause = "failed criterion needs a targeted edit from the lead"
        else:
            row.update(to="execute", correction=correction, corrections_after=row["corrections_before"] + 1)
    elif cause is None:
        if correction is not None:
            raise ValueError("no failed criterion for correction")
        row.update(to="complete")
    if cause:
        row.update(to="blocked", blocker={"action": "verify", "cause": cause, "resume_state": "verify"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--brief", type=Path, required=True)
    parser.add_argument("--candidate", help="Lead-confirmed implementation revision including local edits")
    parser.add_argument("--confirm", nargs=4, metavar=("SESSION", "ISOLATION", "SOURCE", "READ_ONLY_SOURCE"))
    parser.add_argument("--correct", nargs=2, metavar=("CRITERION", "EDIT"))
    args = parser.parse_args()
    try:
        trace, brief = (json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=skills.unique_catalog_keys)
                        for path in (args.trace, args.brief))
        response = json.load(sys.stdin, object_pairs_hook=skills.unique_catalog_keys)
        fix = dict(zip(("criterion", "edit"), args.correct)) if args.correct else None
        fields = ("session", "isolation", "source", "read_only_source")
        confirmation = dict(zip(fields, args.confirm)) if args.confirm else None
        row = ingest(trace, brief, response, confirmation=confirmation, correction=fix, candidate=args.candidate)
    except (ValueError, OSError, skills.SkillError) as error:
        parser.error(str(error))
    json.dump(row, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
