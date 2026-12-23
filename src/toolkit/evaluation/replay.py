"""Read a stopped single-slice native trace ending at a verifier or its decision."""

import hashlib
import json
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from toolkit import installer as skills
from toolkit.teams import coordinator as team_coordinator
from toolkit.teams import execution as native
from toolkit.teams import handoff as team_handoff
from toolkit.teams.brief import CONTRACT, response_schema
from toolkit.teams.contracts import load_contract, validate_trace


def digest(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular trace")
    tree = skills.tree_digest(native.evidence_root(path))
    return hashlib.sha256(tree.encode() + path.read_bytes()).hexdigest()


def historical_schema(brief):
    """Reconstruct the previous probe enums only for exact comparisons during replay."""
    schema = response_schema(brief)
    for item in schema["properties"]["observations"]["properties"].values():
        item["properties"]["probe"]["enum"] = brief["probes"]
    return schema


def check_controls(adapter, run, request, result):
    # Rebuild arguments only. Session IDs and schema paths belong to the original run.
    brief = request["brief"]
    command, _, controls = adapter.invocation(brief, Path(brief["workspace"]), False)
    if "requested_session" in controls:
        session = result["controls"]["requested_session"]
        command[command.index(controls["requested_session"])] = session
        controls["requested_session"] = session
        if command != request["command"]:
            command[command.index("--json-schema") + 1] = json.dumps(historical_schema(brief))
    if hasattr(adapter, "attach_review_schema"):
        schema = run / "response-schema.json"
        if native.decode(schema.read_bytes()) not in (response_schema(brief), historical_schema(brief)):
            raise ValueError("Verifier schema mismatch")
        command[-1:-1] = ["--output-schema", str(Path(result["evidence"]) / schema.name)]
    if command != request["command"] or controls != result["controls"]:
        raise ValueError("Verifier controls mismatch")


def replay(path, expected=None):
    fingerprint = digest(path)
    if expected is not None and expected != fingerprint:
        raise ValueError("Evidence digest mismatch")
    trace = native.decode(path.read_bytes())
    validate_trace(load_contract(CONTRACT), trace)
    if not trace or len({row["slice"] for row in trace}) != 1:
        raise ValueError("Expected one slice")
    prefix = trace if trace[-1]["to"] == "verify" else trace[:-1]
    if not prefix or prefix[-1]["to"] != "verify":
        raise ValueError("Expected a verifier attempt or its immediate decision")
    run = native.attempt_path(path, prefix)
    request = native.decode((run / "request.json").read_bytes())
    result = native.decode((run / "result.json").read_bytes())
    if result["status"] not in ("completed", "failed", "blocked", "interrupted"):
        raise ValueError("Unknown execution status")
    brief = request["brief"]
    team_handoff.check_brief(prefix, brief, replay=True)
    client = request["client"]
    adapter = native.adapter_for(client)
    if (result["client"] != client or result["write"] is not False or result["permission"] != "read-only"
            or result["fresh_requested"] is not True or result["remaining_before"] != brief["remaining_tokens"]
            or not {"fresh-session", "read-only", "structured-response"}.issubset(request["required"])):
        raise ValueError("Inconsistent verifier request")
    check_controls(adapter, run, request, result)
    decision = trace[-1] if prefix != trace else None
    metadata = dict(digest=fingerprint, client=client, candidate=brief["candidate"],
                    execution=result["status"], proposal=result.get("proposal"), decision=decision,
                    usage=result["usage"], native_usage=result.get("native_usage"))
    summary = dict(tokens_used=0, remaining_tokens=brief["remaining_tokens"])
    # recover checks reservations, cumulative spending, session reuse and both
    # the original unconfirmed proposal and any recorded lead decision.
    try:
        team_coordinator.recover(path, trace, summary)
    except ValueError as error:
        # Only a recorded stop on the selected attempt is an evaluation outcome.
        stop = (result.get("error", "client failed") if result["status"] == "failed"
                else "unresolved execution or unavailable usage")
        if summary.get("evidence") != str(run) or str(error) != stop:
            raise
        metadata["verdict"] = result["status"] if result["status"] != "completed" else "blocked"
        metadata["error"] = result.get("error", "Unresolved execution or unavailable usage")
    else:
        metadata["verdict"] = "blocked"
    metadata["trace_tokens"] = summary["tokens_used"]
    parsed = dict(write=False, controls=result["controls"], remaining_before=result["remaining_before"],
                  session=None, usage={"status": "unavailable"}, remaining_after=None, overrun_tokens=None)
    try:
        response = adapter.read_turn(run / "events.jsonl", parsed)
    except ValueError:
        if result["status"] == "completed":
            raise
        response = None
    for key in ("session", "usage", "native_usage", "native_details", "remaining_after", "overrun_tokens"):
        if parsed.get(key) != result.get(key):
            raise ValueError(f"Native event mismatch: {key}")
    if result["remaining_after"] is not None:
        native.check_usage(result)
    output = {key: brief[key] for key in ("candidate", "criteria", "probes", "boundary")}
    if result["status"] == "completed":
        native.check_files(run)
        if (result["exit_code"] != 0 or response["session"] not in (None, result["session"])
                or response["read_only"] is not True):
            raise ValueError("Invalid verifier turn")
        response["session"] = result["session"]
        if response != native.decode((run / "response.json").read_bytes()):
            raise ValueError("Response differs from native events")
        if result["remaining_after"] is None:
            # Recovery stops before ingesting a turn with missing usage.
            row = team_handoff.ingest(prefix, brief, response)
            if team_handoff.proposal(prefix, row) != result["proposal"]:
                raise ValueError("Recorded proposal mismatch")
            if decision:
                approved = team_handoff.ingest(prefix, brief, response, confirmation=decision.get("confirmation"),
                                               correction=decision.get("correction"))
                if team_handoff.proposal(prefix, approved) != decision:
                    raise ValueError("Recorded decision mismatch")
        output["observations"] = response["observations"]
        if decision and result["remaining_after"] is not None and not result["overrun_tokens"]:
            metadata["verdict"] = {"complete": "passed", "execute": "failed"}.get(decision["to"], "blocked")
    if digest(path) != fingerprint:
        raise ValueError("Evidence changed during replay")
    return {"output": json.dumps(output), "metadata": metadata}


def call_api(prompt, options, context):
    config = options["config"]
    result = replay(Path(config["trace"]), config.get("digest"))
    if config["mode"] == "model" and result["metadata"]["verdict"] != "passed":
        result["error"] = "Mandatory verifier checks did not pass"
    return result


def get_assert(output, context):
    verdict = context["providerResponse"]["metadata"]["verdict"]
    return {"pass": verdict == "passed", "score": int(verdict == "passed"), "reason": verdict}
