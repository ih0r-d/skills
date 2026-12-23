"""Preview or approve one Change Delivery handoff or resumption."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

from toolkit import installer as skills
from .brief import CONTRACT, REVIEW_CONTEXTS, attempt_id, prepare_brief
from .contracts import (
    OUTCOMES, check_observation_records, load_contract, nonempty, record, text_set, validate_trace,
)


CANDIDATE_REQUIRED = "candidate confirmation required"


def check_brief(trace, brief, *, replay=False):
    record(brief, "brief")
    settings = record(brief.get("settings"), "settings")
    expected = prepare_brief(
        trace, skill=brief.get("skill"), task=brief.get("task"), workspace=brief.get("workspace"),
        base=brief.get("base"), probes=brief.get("probes"), model=settings.get("model"),
        reasoning_effort=settings.get("reasoning_effort"), remaining_tokens=brief.get("remaining_tokens"),
    )
    # Reconstruct the exact historical assignment for ingestion only. Never downgrade a new response.
    if replay and expected["state"] == "execute" and "notes" not in record(brief.get("response"), "response"):
        template = expected.pop("response")
        expected["handoff"] = ("Fill response with candidate, changed paths, evidence and issues. "
                               "For each probe report passed, failed or blocked and the observed result.")
        del template["notes"], template["criterion_probes"]
        template["execution_id"] = attempt_id(trace, expected)
        expected["response"] = template
    if replay and expected["state"] == "verify" and brief != expected:
        template = expected.pop("response")
        expected["handoff"] = ("Fill response with actual session, isolation, prior verdict visibility, "
                               "read-only status and observed results. Use only listed probes.")
        template["review_id"] = attempt_id(trace, expected)
        template["context"] = None
        for observation in template["observations"].values():
            observation["outcome"] = None
        expected["response"] = template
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
    if response["context"] not in REVIEW_CONTEXTS:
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
        if outcome not in OUTCOMES or (revision is None and outcome != "blocked"):
            raise ValueError(f"{probe}: invalid check outcome")
        if outcome != "passed":
            failed.append(probe)
        results.append(f"{probe} [{outcome}] {nonempty(item['result'], 'check result')}")
    row.update(candidate=revision, changed_paths=response["changed_paths"], checks=results,
               implementation={k: response[k] for k in ("execution_id", "task", "workspace", "base",
                                                        "evidence", "issues")})
    missing = []
    if "notes" in response:
        notes = record(response["notes"], "notes", {"limitations", "lead", "verifier"})
        for key, entries in notes.items():
            text_set(entries, key)
        coverage = record(response["criterion_probes"], "criterion_probes", set(brief["criteria"]))
        for criterion, probes in coverage.items():
            cited = text_set(probes, criterion)
            if not cited <= checks.keys():
                raise ValueError(f"{criterion}: unauthorized evidence probe")
            if not cited:
                missing.append(criterion)
        row["implementation"].update(notes=notes, criterion_probes=coverage)
    if issues:
        cause = "unresolved implementation issues"
    elif failed:
        cause = "checks did not pass: " + ", ".join(failed)
    elif missing:
        cause = "missing required evidence: " + ", ".join(missing)
    elif candidate is None:
        cause = CANDIDATE_REQUIRED
    else:
        row.update(to="verify")
        return
    row.update(to="blocked", blocker={"action": "execute", "cause": cause, "resume_state": "execute"})


def ingest(trace, brief, response, *, confirmation=None, correction=None, candidate=None):
    """Propose a single row for the lead to inspect and record."""
    template = check_brief(trace, brief, replay=True)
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


def resume(trace, resolution):
    """Resume only the recorded interruption, without importing a delegate verdict."""
    contract = load_contract(CONTRACT)
    validate_trace(contract, trace)
    blocked = trace[-1]
    if blocked["to"] != "blocked" or blocked["from"] not in ("execute", "verify"):
        raise ValueError("expected a blocked execution or review")
    row = {key: blocked[key] for key in ("slice", "dependencies", "completed", "gates",
                                         "blocker", "corrections_before", "corrections_after")}
    row.update({"from": "blocked", "to": blocked["from"], "resolution": nonempty(resolution, "resolution")})
    if row["to"] == "verify":
        review = next(item for item in reversed(trace)
                      if item["slice"] == row["slice"] and item["to"] == "verify")
        for key in ("candidate", "criteria", "changed_paths", "checks"):
            row[key] = review[key]
    validate_trace(contract, [*trace, row])
    return row


def replace_trace(path, original, updated):
    """Serialize cooperating writers on the original inode, then publish one complete array."""
    try:
        import fcntl
    except ImportError as error:
        raise ValueError("recording requires POSIX file locking") from error
    if path.is_symlink():
        raise ValueError("cannot replace a symlink trace")
    with path.open("r+b") as source:
        fcntl.flock(source, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if source.read() != original or not os.path.samestat(os.fstat(source.fileno()), path.stat()):
            raise ValueError("trace changed before approval")
        output = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
        temporary = Path(output.name)
        try:
            with output:
                output.write((json.dumps(updated, indent=2, allow_nan=False) + "\n").encode())
                output.flush()
                os.fsync(output.fileno())
            if path.is_symlink() or path.read_bytes() != original:
                raise ValueError("trace changed during approval")
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def proposal(trace, row):
    identity = json.dumps([trace, row], sort_keys=True, separators=(",", ":"), allow_nan=False)
    return dict(row, proposal_id=hashlib.sha256(identity.encode()).hexdigest())


def advance(path, *, approve=None, resolution=None, brief=None, response=None, **options):
    """Recompute from original evidence. Only the lead supplies the approved proposal ID."""
    original = path.read_bytes()
    trace = json.loads(original, object_pairs_hook=skills.unique_catalog_keys)
    if not isinstance(trace, list) or not trace:
        raise ValueError("expected a nonempty transition array")
    if resolution is None:
        row = ingest(trace, brief, response, **options)
    else:
        if brief is not None or response is not None or any(v is not None for v in options.values()):
            raise ValueError("resume cannot include a handoff")
        row = resume(trace, resolution)
    row = proposal(trace, row)
    if approve is not None:
        if approve != row["proposal_id"]:
            raise ValueError("stale or mismatched proposal approval")
        replace_trace(path, original, [*trace, row])
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--trace", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--brief", type=Path, help="Read the delegate response from stdin")
    mode.add_argument("--resume", metavar="RESOLUTION", help="Resolve the last execution or review blocker")
    parser.add_argument("--approve", metavar="PROPOSAL_ID", help="Record the exact proposal reviewed by the lead")
    parser.add_argument("--candidate", help="Lead-confirmed implementation revision including local edits")
    parser.add_argument("--confirm", nargs=4, metavar=("SESSION", "ISOLATION", "SOURCE", "READ_ONLY_SOURCE"))
    parser.add_argument("--correct", nargs=2, metavar=("CRITERION", "EDIT"))
    args = parser.parse_args()
    try:
        brief = response = None
        if args.brief is not None:
            brief = json.loads(args.brief.read_bytes(), object_pairs_hook=skills.unique_catalog_keys)
            response = json.load(sys.stdin, object_pairs_hook=skills.unique_catalog_keys)
        fix = dict(zip(("criterion", "edit"), args.correct)) if args.correct else None
        fields = ("session", "isolation", "source", "read_only_source")
        confirmation = dict(zip(fields, args.confirm)) if args.confirm else None
        row = advance(args.trace, approve=args.approve, resolution=args.resume, brief=brief,
                      response=response, confirmation=confirmation, correction=fix, candidate=args.candidate)
    except (ValueError, OSError, skills.SkillError) as error:
        parser.error(str(error))
    json.dump(row, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
