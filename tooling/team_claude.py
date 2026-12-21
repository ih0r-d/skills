"""Claude Code print-mode transport for a single Change Delivery delegation."""

from __future__ import annotations

import json
import re
import uuid

from team_brief import ROOT
from team_execution import account, decode
from workflow_contracts import nonempty, record

CAPABILITIES = frozenset({"fresh-session", "structured-response", "read-only", "workspace-write",
                          "model", "reasoning_effort", "json-schema"})
EFFORT_MODELS = {"claude-sonnet-4-6", "claude-opus-4-6"}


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


def invocation(brief, workspace, write):
    settings = brief["settings"]
    model, effort = settings.get("model"), settings.get("reasoning_effort")
    if model and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", model):
        raise ValueError("unsupported Claude model identifier")
    if effort and (model not in EFFORT_MODELS or effort not in ("low", "medium", "high")):
        raise ValueError("unsupported Claude effort or model for explicit effort")
    tools = ["Read", "Grep", "Glob"]
    allowed = tools.copy()
    if write:
        tools.extend(["Edit", "Write"])
        for path in brief["scope"].splitlines():
            target = workspace / path
            if (not re.fullmatch(r"[A-Za-z0-9._/-]+", path)
                    or any(part in ("", ".", "..", ".git") for part in path.split("/"))
                    or target.resolve() != target or target.is_dir()):
                raise ValueError(f"unsupported Claude edit scope: {path!r}")
            allowed.append(f"Edit(./{path})")
    session = str(uuid.uuid4())
    command = ["claude", "-p", "--bare", "--restricted", "--no-session-persistence",
               "--session-id", session, "--permission-mode", "dontAsk",
               "--strict-mcp-config", "--disallowedTools", "mcp__*",
               "--tools", ",".join(tools), "--allowedTools", ",".join(allowed),
               "--output-format", "json", "--json-schema", json.dumps(schema(brief["response"]))]
    if model:
        command.extend(["--model", model])
    if effort:
        command.extend(["--effort", effort])
    # Avoid granting edit access to the toolkit via --add-dir.
    role = (ROOT / brief["role_brief"]).read_text(encoding="utf-8")
    skill = (ROOT / brief["skill_path"]).read_text(encoding="utf-8")
    prompt = (
        f"Act as the {brief['role']}. Follow this role:\n{role}\n"
        f"Explicitly apply the /{brief['skill']} skill supplied here:\n{skill}\n"
        "Follow the brief's boundary. Do not delegate or inspect lead files. "
        "Report unavailable probes or references as gaps. Return only the filled response "
        "object. Leave session null if present.\n" + json.dumps(brief)
    )
    return command, prompt.encode(), {"mode": "dontAsk", "tools": tools, "allowed": allowed,
                                     "restricted": True, "requested_session": session}


def normalize(raw):
    keys = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens")
    for key in keys:
        if raw.get(key) is not None and (type(raw[key]) is not int or raw[key] < 0):
            raise ValueError(f"invalid Claude {key}")
    if any(raw.get(key) is None for key in keys):
        return None
    uncached, cached, created, output = (raw[key] for key in keys)
    inputs = uncached + cached + created
    total = inputs + output
    if not total or raw.get("total_tokens", total) != total:
        raise ValueError("empty or inconsistent Claude usage")
    return dict(input_tokens=inputs, cached_input_tokens=cached, uncached_input_tokens=uncached,
                cache_creation_input_tokens=created, output_tokens=output, total_tokens=total)


def read_turn(path, report):
    result = record(decode(path.read_bytes()), "Claude result")
    report["native_details"] = {key: result[key] for key in (
        "modelUsage", "total_cost_usd", "num_turns", "duration_ms", "permission_denials"
    ) if key in result}
    report["session"] = result.get("session_id")
    account(report, result.get("usage"), normalize)
    if nonempty(report["session"], "session_id") != report["controls"]["requested_session"]:
        raise ValueError("unexpected Claude session")
    if (result.get("type") != "result" or result.get("subtype") != "success"
            or result.get("is_error") is not False or result.get("permission_denials", []) != []):
        raise ValueError("unsuccessful Claude result or permission denial")
    return record(result.get("structured_output"), "structured_output")
