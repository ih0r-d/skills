"""Run one explicitly authorized Change Delivery brief with local Codex exec."""

from __future__ import annotations

import json
import sys

from toolkit.token_usage import counters
from .brief import ROOT, response_schema
from .execution import account, decode, execute as run_delegation, main as run_cli, save
from .contracts import nonempty, record

CAPABILITIES = frozenset({"fresh-session", "structured-response", "read-only", "workspace-write",
                          "model", "reasoning_effort", "shell", "sandbox"})


def normalize(raw):
    usage = counters(raw)
    if "cached_input_tokens" in usage:
        usage["uncached_input_tokens"] = usage["input_tokens"] - usage["cached_input_tokens"]
    return usage


def invocation(brief, workspace, write, *, native=False):
    command = ["codex", "exec", "--json", "--ephemeral", "--cd", str(workspace)]
    if native:
        sandbox = "factory"
        command.insert(2, "--skip-git-repo-check")
    else:
        sandbox = "workspace-write" if write else "read-only"
        command.extend(["--sandbox", sandbox, "-c", 'approval_policy="never"',
                        "-c", "features.multi_agent=false", "-c", "features.memories=false",
                        "-c", "features.hooks=false"])
        if write:
            for setting in ("exclude_tmpdir_env_var=true", "exclude_slash_tmp=true",
                            "writable_roots=[]", "network_access=false"):
                command.extend(["-c", "sandbox_workspace_write." + setting])
    settings = brief["settings"]
    if "model" in settings:
        command.append("--model=" + settings["model"])
    if "reasoning_effort" in settings:
        if native:
            command.extend(["--effort", settings["reasoning_effort"]])
        else:
            command.extend(["-c", "model_reasoning_effort=" + json.dumps(settings["reasoning_effort"])])
    prompt = (
        f"Act as the {brief['role']}. Read {ROOT / brief['role_brief']}. "
        f"Invoke ${brief['skill']} using {ROOT / brief['skill_path']}. "
        "Follow the brief's boundary. Do not delegate or inspect lead files. "
        "Return ONLY the filled response object as JSON. Leave session null if present. "
        "Report missing evidence or authority honestly. Verifiers must report isolation gaps.\n" + json.dumps(brief)
    )
    if native:
        if write:
            prompt = ("With no edits return null for candidate and check candidates, "
                      "blocked outcomes and explicit issues. " + prompt)
        prompt = ("Minimize turns. Batch reads and use direct writes to authorized files only. "
                  "Temporary sibling files and renames are denied. Respect sandbox denials. "
                  "Skip optional failed tools and continue permitted work. Report required blockers. "
                  "Copy assignment identifiers exactly. " + prompt)
    return command + ["-"], prompt.encode(), {"sandbox": sandbox, "ephemeral": True}


def attach_review_schema(command, brief, run):
    """Codex exec reads its final response schema from a file outside the workspace."""
    path = run / "response-schema.json"
    save(path, response_schema(brief))
    command[-1:-1] = ["--output-schema", str(path)]


def read_turn(path, report):
    """Keep usage even when the final answer fails handoff validation."""
    state = "start"
    message = None
    unauthorized = False
    failure = None
    with path.open("rb") as events:
        for line in events:
            event = record(decode(line), "Codex event")
            kind = event.get("type")
            if state == "start" and kind == "thread.started":
                report["session"] = nonempty(event.get("thread_id"), "thread_id")
                state = "thread"
            elif (state == "thread" and kind == "item.completed"
                  and record(event.get("item"), "item").get("type") == "error"
                  and event["item"].get("severity") == "warning"):
                continue
            elif state == "thread" and kind == "turn.started":
                state = "turn"
            elif state == "turn" and kind in ("item.started", "item.updated", "item.completed"):
                item = record(event.get("item"), "item")
                item_type = nonempty(item.get("type"), "item type")
                if (item_type == "command_execution" and kind == "item.completed"
                        and item.get("aggregated_output") == "Command denied by sandbox"):
                    report["sandbox_denial"] = (f"Command denied by sandbox (exit {item.get('exit_code')}). "
                                                "Check toolchain read permissions and events.jsonl")
                if item_type == "command_execution" and item.get("exit_code") == 71:
                    failure = "native shell exited 71. Check for nested sandbox restrictions"
                if item_type == "mcp_tool_call" and report.get("controls", {}).get("sandbox") == "factory":
                    failure = failure or "unexpected MCP access. Check managed Codex settings"
                if item_type == "collab_tool_call" or (item_type == "file_change" and not report["write"]):
                    unauthorized = True
                if kind == "item.completed":
                    message = item.get("text") if item_type == "agent_message" else None
            elif kind in ("error", "turn.failed"):
                failure = failure or "Codex provider error. Check login, connectivity and quota"
            elif state == "turn" and kind == "turn.completed":
                account(report, event.get("usage"), normalize)
                state = "done"
            else:
                raise ValueError(f"unexpected Codex event: {kind}")
    if failure:
        suffix = " Token budget exceeded." if report.get("overrun_tokens") else ""
        raise ValueError(failure + suffix)
    if unauthorized:
        raise ValueError("unauthorized client action")
    if state != "done":
        raise ValueError("incomplete Codex turn")
    return record(decode(nonempty(message, "final message")), "response")


def execute(path, brief, *, authorize, write=False, timeout=900):
    return run_delegation(path, brief, client="codex", authorize=authorize, write=write, timeout=timeout)


def main():
    return run_cli("codex")


if __name__ == "__main__":
    sys.exit(main())
