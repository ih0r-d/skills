"""Prepare one portable Change Delivery delegation from supplied transition evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys

from toolkit import installer as skills
from .contracts import OUTCOMES, PLAN_FIELDS, ROOT, load_contract, nonempty, text_set, validate_trace

CONTRACT = ROOT / "workflows/change-delivery/contract.json"
REVIEW_CONTEXTS = ("fresh", "inherited", "unknown")


def schema(value, field=None):
    """Derive the output shape from the brief. Handoff ingestion checks semantics."""
    if isinstance(value, dict):
        return {"type": "object", "additionalProperties": False, "required": list(value),
                "properties": {key: schema(item, key) for key, item in value.items()}}
    if isinstance(value, list):
        return {"type": "array", "items": {"type": "string"}}
    if field in ("prior_verdict_visible", "read_only"):
        return {"type": "boolean"}
    if value is None and field in ("session", "candidate"):
        return {"type": ["string", "null"]}
    return {"type": "string"}


def response_schema(brief):
    """Use the same verifier constraints for inline and file-based client schemas."""
    result = schema(brief["response"])
    if brief["state"] == "execute":
        result["properties"]["execution_id"]["enum"] = [brief["response"]["execution_id"]]
    if brief["state"] == "verify":
        fields = result["properties"]
        fields["context"]["enum"] = list(REVIEW_CONTEXTS)
        for key in ("review_id", "task", "workspace", "slice", "candidate"):
            fields[key]["enum"] = [brief["response"][key]]
        # Keep probes as strings. Codex rejects quoted enum literals and ingestion checks exact membership.
        for observation in fields["observations"]["properties"].values():
            properties = observation["properties"]
            properties["candidate"]["enum"] = [brief["candidate"]]
            properties["outcome"]["enum"] = list(OUTCOMES)
    return result


def attempt_id(trace, brief):
    state = brief["state"]
    attempt = sum(row["slice"] == brief["slice"] and row["to"] == state for row in trace)
    identity = [attempt, brief]
    if state == "execute":
        identity.append(trace[-1]["gates"])
    return hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def prepare_brief(trace, *, skill, probes, task=None, workspace=None, base=None, model=None,
                  reasoning_effort=None, remaining_tokens=None):
    """Use the last transition's slice. Never forward the raw trace to the delegate."""
    contract = load_contract(CONTRACT)
    if not isinstance(trace, list) or not trace:
        raise ValueError("expected a nonempty transition array")
    validate_trace(contract, trace)
    current = trace[-1]
    state = current["to"]
    if state not in {"execute", "verify"}:
        raise ValueError(f"{state}: retain with lead")
    role = contract["states"][state]
    if skill not in contract["roles"][role]:
        raise ValueError(f"{role}: select one of {contract['roles'][role]}")
    if not text_set(probes, "probes"):
        raise ValueError("specify an authorized check or probe")
    if remaining_tokens is not None and (type(remaining_tokens) is not int or remaining_tokens <= 0):
        raise ValueError("remaining_tokens must be a positive integer")
    settings = {key: nonempty(value, key) for key, value in (
        ("model", model), ("reasoning_effort", reasoning_effort)
    ) if value is not None}

    # Plan fields may have been supplied earlier, including before a pause.
    name = current["slice"]
    plan = {}
    correction = None
    implementation = None
    for row in trace:
        if row["slice"] != name:
            continue
        if row["to"] == "plan" and row["from"] == "execute":
            plan.clear()
            implementation = None
            correction = None
        if row["from"] == "execute" and "implementation" in row:
            implementation = row["implementation"]
        for field in sorted(PLAN_FIELDS):
            if field in row:
                plan[field] = row[field]
        if row["to"] == "verify":
            correction = None
        if row["from"] == "verify" and row["to"] == "execute":
            fix = row["correction"]
            correction = {**fix, "failure": row["observations"][fix["criterion"]]}

    if isinstance(implementation, dict):
        if task is None:
            task = implementation.get("task")
        if workspace is None:
            workspace = implementation.get("workspace")
        if base is None:
            base = implementation.get("base")
    brief = {
        "workflow": contract["id"], "slice": name, "state": state, "role": role,
        "role_brief": f"agents/{role}/ROLE.md",
        "skill": skill, "skill_path": str(skills.skill_path(skill).relative_to(ROOT) / "SKILL.md"),
        "task": nonempty(task, "task"), "workspace": nonempty(workspace, "workspace"),
        "base": nonempty(base, "base"), "dependencies": current["dependencies"][name],
        **plan, "probes": probes, "settings": settings,
        "remaining_tokens": remaining_tokens,
        "corrections_left": contract["correction_limit"] - current["corrections_after"],
    }
    if implementation is not None:
        for field in ("task", "workspace", "base"):
            if not isinstance(implementation, dict) or implementation.get(field) != brief[field]:
                raise ValueError(f"{field} differs from the implementation handoff")
    if state == "verify":
        brief.pop("authority")  # Implementation grants do not transfer to the reviewer.
        brief.update(candidate=current["candidate"], changed_paths=current["changed_paths"],
                     boundary="Fresh read-only review. Report missing isolation. Do not delegate.",
                     handoff="Fill every response field, preserving assignment strings and candidate. "
                             "Use your actual nonempty session ID or null for the runner to supply it. "
                             f"Choose one context string: {', '.join(REVIEW_CONTEXTS)}. "
                             "Use JSON booleans for prior_verdict_visible and read_only. "
                             "For each criterion replace the outcome placeholder with exactly one "
                             f"string: {', '.join(OUTCOMES)}. Copy one exact listed probe and "
                             "give a nonempty observed result string.")
        brief["response"] = {
            "review_id": attempt_id(trace, brief),
            "task": task, "workspace": workspace, "slice": name, "candidate": current["candidate"],
            "session": None, "context": " | ".join(REVIEW_CONTEXTS),
            "prior_verdict_visible": None, "read_only": None,
            "observations": {
                key: {"candidate": current["candidate"], "outcome": " | ".join(OUTCOMES),
                      "probe": None, "result": None}
                for key in brief["criteria"]
            },
        }
    else:
        brief.update(boundary="Edit only within scope and authority. Do not delegate.",
                     handoff="Report candidate, changed paths and evidence. For each probe report passed, "
                             "failed or blocked and the observed result. In criterion_probes list the "
                             "exact probes supporting each criterion. Leave [] for missing evidence. "
                             "Put unresolved defects, ambiguity and missing required evidence in issues. "
                             "Use notes only for optional coverage limitations, lead duties (base, "
                             "candidate and isolation confirmation) or independent verifier duties. "
                             "Do not attest to external isolation or independence.")
        if correction:
            brief["correction"] = correction
        brief["response"] = {
            "execution_id": attempt_id(trace, brief), "task": task, "workspace": workspace,
            "slice": name, "base": base, "authority": plan["authority"], "candidate": None,
            "changed_paths": [], "evidence": None, "issues": [],
            "notes": {"limitations": [], "lead": [], "verifier": []},
            "criterion_probes": {key: [] for key in brief["criteria"]},
            "checks": {probe: {"candidate": None, "outcome": None, "result": None} for probe in probes},
        }
    return brief


def main():
    parser = argparse.ArgumentParser(description=__doc__ + " Read a JSON transition array from stdin.")
    parser.add_argument("--skill", required=True)
    for key in ("task", "workspace", "base"):
        parser.add_argument(f"--{key}", help="Required until recorded in the implementation handoff")
    parser.add_argument("--probe", dest="probes", action="append", required=True)
    parser.add_argument("--model")
    parser.add_argument("--reasoning-effort")
    parser.add_argument("--remaining-tokens", type=int)
    args = parser.parse_args()
    try:
        trace = json.load(sys.stdin, object_pairs_hook=skills.unique_catalog_keys)
        brief = prepare_brief(trace, **vars(args))
    except (ValueError, OSError, skills.SkillError) as error:
        parser.error(str(error))
    json.dump(brief, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
