"""Validate portable workflow contracts and supplied transition evidence offline."""

from __future__ import annotations

import json
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

from toolkit import installer as skills

ROOT = skills.REPOSITORY
KINDS = {"advance", "replan", "correction", "block", "resume"}
OUTCOMES = ("passed", "failed", "blocked")
PLAN_FIELDS = {"scope", "authority", "criteria"}


def record(value, label, fields=None):
    if not isinstance(value, dict):
        raise ValueError(f"{label}: expected an object")
    if fields is not None and set(value) != fields:
        raise ValueError(f"{label}: expected fields {', '.join(sorted(fields))}")
    return value


def nonempty(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label}: expected nonempty text")
    return value


def text_set(value, label):
    if not isinstance(value, list):
        raise ValueError(f"{label}: expected an array")
    entries = {nonempty(item, label) for item in value}
    if len(entries) != len(value):
        raise ValueError(f"{label}: duplicate entries")
    return entries


def load_contract(path: Path) -> dict:
    try:
        contract = json.loads(path.read_text(encoding="utf-8"),
                              object_pairs_hook=skills.unique_catalog_keys)
        validate_contract(contract, path)
    except (OSError, ValueError) as error:
        raise ValueError(f"{path}: {error}") from error
    return contract


def validate_contract(contract: object, path: Path) -> None:
    contract = record(contract, "contract", {
        "id", "schema_version", "entry_state", "states", "roles", "gate_kinds",
        "correction_limit", "transitions",
    })
    identifier = nonempty(contract["id"], "id")
    if not skills.valid_name(identifier) or identifier != path.parent.name:
        raise ValueError("id must be a valid name matching the workflow directory")
    if type(contract["schema_version"]) is not int or contract["schema_version"] != 1:
        raise ValueError("schema_version: expected 1")
    entry = nonempty(contract["entry_state"], "entry_state")
    limit = contract["correction_limit"]
    if type(limit) is not int or limit < 1:
        raise ValueError("correction_limit: expected a positive integer")
    for gate in text_set(contract["gate_kinds"], "gate_kinds"):
        if not skills.valid_name(gate):
            raise ValueError(f"gate_kinds: invalid gate ID {gate!r}")

    roles = record(contract["roles"], "roles")
    known_skills = set(skills.catalog_skill_paths())
    for role, references in roles.items():
        if not skills.valid_name(role):
            raise ValueError(f"roles: invalid role ID {role!r}")
        if not (ROOT / "agents" / role / "ROLE.md").is_file():
            raise ValueError(f"roles: missing role brief for {role!r}")
        if unknown := text_set(references, f"role {role}") - known_skills:
            raise ValueError(f"role {role}: unknown skill {', '.join(sorted(unknown))}")
    states = record(contract["states"], "states")
    if (entry in {"execute", "verify", "blocked", "complete"}
            or not {entry, "execute", "verify", "complete"} <= states.keys()):
        raise ValueError("states: expected a planning or intake entry and execute, verify and complete states")
    for state, role in states.items():
        if nonempty(role, f"state {state}") not in roles:
            raise ValueError(f"state {state}: unknown role {role!r}")

    if not isinstance(contract["transitions"], list):
        raise ValueError("transitions: expected an array")
    pairs = {kind: set() for kind in KINDS}
    seen = set()
    for item in contract["transitions"]:
        edge = record(item, "transition", {"from", "to", "kind"})
        source = nonempty(edge["from"], "transition source")
        destination = nonempty(edge["to"], "transition destination")
        kind = nonempty(edge["kind"], "transition kind")
        pair = source, destination
        if source not in states or destination not in states:
            raise ValueError(f"transition {pair}: unknown state")
        if (kind not in KINDS or source == destination or source == "complete"
                or (kind == "block") != (destination == "blocked")
                or (kind == "resume") != (source == "blocked")
                or (destination == "complete" and (source != "verify" or kind != "advance"))
                or (destination == "verify" and kind != "resume" and (source != "execute" or kind != "advance"))
                or (source == "verify" and destination not in {"blocked", "complete"} and kind != "correction")
                or (kind == "correction" and source != "verify")
                or (kind == "replan" and destination != "plan")):
            raise ValueError(f"transition {pair}: invalid edge for {kind!r}")
        if pair in seen:
            raise ValueError(f"transition {pair}: duplicate edge")
        seen.add(pair)
        pairs[kind].add(pair)

    forward = TopologicalSorter()
    for source, target in pairs["advance"]:
        forward.add(target, source)
    try:
        order = list(forward.static_order())
    except CycleError as error:
        raise ValueError("advance transitions contain a cycle") from error
    reachable = {entry}
    for state in order:
        if state in reachable:
            reachable.update(target for source, target in pairs["advance"] if source == state)
    if any(source in reachable for source, _ in pairs["block"]):
        reachable.add("blocked")
    if missing := states.keys() - reachable:
        raise ValueError(f"unreachable states: {', '.join(sorted(missing))}")
    if pairs["block"] != {(target, source) for source, target in pairs["resume"]}:
        raise ValueError("block and resume edges must pair by active state")
    finishing = {"complete"}
    for state in reversed(order):
        if any(source == state and target in finishing for source, target in pairs["advance"]):
            finishing.add(state)
    if dead_ends := states.keys() - finishing - {"blocked"}:
        raise ValueError(f"states without an advance route to completion: {', '.join(sorted(dead_ends))}")


def check_dependencies(evidence: dict, requires_ready: bool) -> None:
    active = nonempty(evidence.get("slice"), "slice")
    dependencies = record(evidence.get("dependencies"), "dependencies")
    graph = {nonempty(name, "slice ID"): text_set(items, f"dependencies for {name}")
             for name, items in dependencies.items()}
    completed = text_set(evidence.get("completed"), "completed")
    for name, prerequisites in graph.items():
        if unknown := prerequisites - graph.keys():
            raise ValueError(f"{name}: unknown dependency {', '.join(sorted(unknown))}")
    if active not in graph or completed - graph.keys():
        raise ValueError("unknown active or completed slice")
    try:
        TopologicalSorter(graph).prepare()
    except CycleError as error:
        raise ValueError("dependency cycle") from error
    if any(graph[name] - completed for name in completed):
        raise ValueError("completed slice has an incomplete prerequisite")
    if requires_ready and graph[active] - completed:
        raise ValueError(f"{active}: incomplete prerequisite")


def check_gates(contract: dict, evidence: dict, blocking: bool) -> None:
    for kind, gate in record(evidence.get("gates"), "gates").items():
        if kind not in contract["gate_kinds"]:
            raise ValueError(f"unknown gate kind {kind!r}")
        gate = record(gate, kind, {"status", "action", "scope", "target", "source"})
        status = nonempty(gate["status"], f"{kind} status")
        if status not in {"approved", "denied", "pending", "expired"}:
            raise ValueError(f"{kind}: invalid status {status!r}")
        for field in ("action", "scope", "target"):
            nonempty(gate[field], f"{kind} {field}")
        if status == "approved":
            nonempty(gate["source"], f"{kind} source")
        elif not blocking:
            raise ValueError(f"{kind}: {status}")


def required_criteria(evidence: dict) -> set[str]:
    criteria = text_set(evidence.get("criteria"), "criteria")
    if not criteria:
        raise ValueError("criteria: expected at least one required criterion")
    return criteria


def check_observation_records(evidence: dict) -> None:
    candidate = nonempty(evidence.get("candidate"), "candidate")
    criteria = required_criteria(evidence)
    observations = record(evidence.get("observations"), "observations")
    for criterion, item in observations.items():
        if criterion not in criteria:
            raise ValueError(f"unknown criterion {criterion!r}")
        item = record(item, f"observation {criterion}", {"candidate", "outcome", "probe"})
        if item["candidate"] != candidate:
            raise ValueError(f"{criterion}: stale evidence")
        if item["outcome"] not in OUTCOMES:
            raise ValueError(f"{criterion}: invalid outcome")
        nonempty(item["probe"], f"{criterion} probe")


def check_observations(evidence: dict, correction: bool) -> None:
    check_observation_records(evidence)
    observations = evidence["observations"]
    if correction:
        fix = record(evidence.get("correction"), "correction", {"criterion", "edit"})
        criterion = nonempty(fix["criterion"], "correction criterion")
        nonempty(fix["edit"], "correction edit")
        if observations.get(criterion, {}).get("outcome") != "failed":
            raise ValueError(f"{criterion}: missing failed evidence")
    else:
        for criterion in sorted(evidence["criteria"]):
            if observations.get(criterion, {}).get("outcome") != "passed":
                raise ValueError(f"{criterion}: missing passing evidence")


def validate_transition(contract: dict, evidence: object) -> str:
    """Check one evidence record against a validated contract."""
    evidence = record(evidence, "transition evidence")
    source = nonempty(evidence.get("from"), "source state")
    target = nonempty(evidence.get("to"), "target state")
    kind = next((edge["kind"] for edge in contract["transitions"]
                 if (edge["from"], edge["to"]) == (source, target)), None)
    if kind is None:
        raise ValueError(f"transition {source} → {target} is not allowed")

    before = evidence.get("corrections_before")
    after = evidence.get("corrections_after")
    limit = contract["correction_limit"]
    if type(before) is not int or type(after) is not int or not 0 <= before <= limit:
        raise ValueError("invalid correction count")
    if kind == "correction" and before == limit:
        raise ValueError("correction budget exhausted")
    if after != before + (kind == "correction"):
        raise ValueError("invalid correction count after transition")

    check_dependencies(evidence, target in {"execute", "verify", "complete"})
    check_gates(contract, evidence, blocking=kind == "block")
    if kind in {"block", "resume"}:
        blocker = record(evidence.get("blocker"), "blocker", {"action", "cause", "resume_state"})
        nonempty(blocker["action"], "blocked action")
        nonempty(blocker["cause"], "blocker cause")
        expected = source if kind == "block" else target
        if blocker["resume_state"] != expected:
            raise ValueError(f"resume state must be {expected!r}")
        if kind == "resume":
            nonempty(evidence.get("resolution"), "resolution")
    if target == "verify":
        nonempty(evidence.get("candidate"), "candidate")
        required_criteria(evidence)
        text_set(evidence.get("changed_paths"), "changed_paths")
        text_set(evidence.get("checks"), "checks")
    if target == "complete" or kind == "correction":
        check_observations(evidence, correction=kind == "correction")
    return kind


def check_resumption(blocked: dict, resumed: dict) -> None:
    if resumed["blocker"] != blocked["blocker"]:
        raise ValueError("resume must match the recorded blocker")
    for kind, gate in blocked["gates"].items():
        if gate["status"] == "approved":
            continue
        decision = resumed["gates"].get(kind, {})
        if any(decision.get(field) != gate[field] for field in ("action", "scope", "target")):
            raise ValueError(f"resume requires a matching decision for {kind}")


def validate_trace(contract: dict, transitions: list[dict]) -> None:
    """Check an offline trace from the contract entry, including interleaved slices and pauses."""
    kinds = [validate_transition(contract, row) for row in transitions]
    included = {row["slice"] for row in transitions}
    previous = {}
    prerequisites = {}
    plans = {}
    candidates = {}
    pending_corrections = set()
    for row, kind in zip(transitions, kinds):
        name, source, target = row["slice"], row["from"], row["to"]
        for completed in row["completed"]:
            if completed in included and previous.get(completed, {}).get("to") != "complete":
                raise ValueError(f"{completed}: reported complete before verification")
        last = previous.get(name)
        state = last["to"] if last else contract["entry_state"]
        count = last["corrections_after"] if last else 0
        if source != state:
            raise ValueError(f"{name}: expected previous state {state!r}")
        if row["corrections_before"] != count:
            raise ValueError(f"{name}: correction count changed between transitions")
        if kind == "resume":
            check_resumption(last, row)

        if kind == "replan":
            plans.pop(name, None)
            prerequisites.pop(name, None)
        for slice_id, dependencies in row["dependencies"].items():
            declared = set(dependencies)
            if prerequisites.setdefault(slice_id, declared) != declared:
                raise ValueError(f"{slice_id}: prerequisites changed without replanning")
        plan = plans.setdefault(name, {})
        for field in sorted(PLAN_FIELDS & row.keys()):
            value = required_criteria(row) if field == "criteria" else nonempty(row[field], field)
            if plan.setdefault(field, value) != value:
                raise ValueError(f"{name}: {field} changed without replanning")
        if target == "execute" and (missing := PLAN_FIELDS - plan.keys()):
            raise ValueError(f"{name}: approved plan is missing {', '.join(sorted(missing))}")

        if target == "verify":
            if name in pending_corrections and row["candidate"] == candidates[name]:
                raise ValueError(f"{name}: correction requires a new candidate")
            candidates[name] = row["candidate"]
            pending_corrections.discard(name)
        if target == "complete" or kind == "correction":
            if row["candidate"] != candidates.get(name):
                raise ValueError(f"{name}: candidate changed without entering verification again")
        if kind == "correction":
            pending_corrections.add(name)
        previous[name] = row
