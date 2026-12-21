"""Run one explicitly authorized Change Delivery brief with local Codex exec."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import skills
from eval_codex import counters
from team_brief import ROOT
from team_handoff import advance, check_brief
from workflow_contracts import nonempty, record


def decode(data):
    return json.loads(data, object_pairs_hook=skills.unique_catalog_keys)


def save(path, value):
    with path.open("x", encoding="utf-8") as output:
        json.dump(value, output, indent=2, allow_nan=False)
        output.flush()
        os.fsync(output.fileno())


def invocation(brief, workspace, write):
    if (brief["role"] == "implementer") is not write:
        raise ValueError("only implementers require --allow-write")
    sandbox = "workspace-write" if write else "read-only"
    command = ["codex", "exec", "--json", "--ephemeral", "--cd", str(workspace), "--sandbox", sandbox,
               "-c", 'approval_policy="never"', "-c", "features.multi_agent=false",
               "-c", "features.memories=false", "-c", "features.hooks=false"]
    if write:
        for setting in ("exclude_tmpdir_env_var=true", "exclude_slash_tmp=true",
                        "writable_roots=[]", "network_access=false"):
            command.extend(["-c", "sandbox_workspace_write." + setting])
    settings = brief["settings"]
    if "model" in settings:
        command.append("--model=" + settings["model"])
    if "reasoning_effort" in settings:
        command.extend(["-c", "model_reasoning_effort=" + json.dumps(settings["reasoning_effort"])])
    prompt = (
        f"Act as the {brief['role']}. Read {ROOT / brief['role_brief']}. "
        f"Invoke ${brief['skill']} using {ROOT / brief['skill_path']}. "
        "Follow the brief's boundary. Do not delegate or inspect lead files. "
        "Return ONLY the filled response object as JSON. Leave session null if present. "
        "Report any missing isolation, evidence or authority honestly.\n" + json.dumps(brief)
    )
    return command + ["-"], prompt.encode()


def read_turn(path, report):
    """Keep usage even when the final answer fails handoff validation."""
    state = "start"
    message = None
    unauthorized = False
    with path.open("rb") as events:
        for line in events:
            event = record(decode(line), "Codex event")
            kind = event.get("type")
            if state == "start" and kind == "thread.started":
                report["session"] = nonempty(event.get("thread_id"), "thread_id")
                state = "thread"
            elif state == "thread" and kind == "turn.started":
                state = "turn"
            elif state == "turn" and kind in ("item.started", "item.updated", "item.completed"):
                item = record(event.get("item"), "item")
                item_type = nonempty(item.get("type"), "item type")
                if item_type == "collab_tool_call" or (item_type == "file_change" and not report["write"]):
                    unauthorized = True
                if kind == "item.completed":
                    message = item.get("text") if item_type == "agent_message" else None
            elif state == "turn" and kind == "turn.completed":
                raw = event.get("usage")
                if raw is not None:
                    record(raw, "usage")
                    if raw.get("estimated") or raw.get("status") == "estimated":
                        report["usage"] = {"status": "estimated"}
                    else:
                        usage = counters(raw)
                        report["usage"] = {"status": "reported", **usage}
                        report["remaining_after"] = max(0, report["remaining_before"] - usage["total_tokens"])
                state = "done"
            else:
                raise ValueError(f"unexpected Codex event: {kind}")
    if unauthorized:
        raise ValueError("unauthorized client action")
    if state != "done":
        raise ValueError("incomplete Codex turn")
    return record(decode(nonempty(message, "final message")), "response")


def reserve(root, trace, brief):
    """One directory per state entry, independent of changes to settings or allowance."""
    balance = brief["remaining_tokens"]
    if balance is None:
        raise ValueError("a known positive token allowance is required")
    if root.is_symlink():
        raise ValueError("invalid evidence directory")
    root.mkdir(mode=0o700, exist_ok=True)
    state, name = brief["state"], brief["slice"]
    ordinal = sum(row["slice"] == name and row["to"] == state for row in trace)
    run = root / hashlib.sha256(json.dumps([name, state, ordinal]).encode()).hexdigest()
    if run.exists():
        raise ValueError("attempt already reserved; reconcile existing evidence")
    sessions = set()
    for prior in root.iterdir():
        result = prior / "result.json"
        if not result.is_file():
            raise ValueError("unfinished attempt; reconcile existing evidence")
        previous = record(decode(result.read_bytes()), "prior execution")
        remaining = previous.get("remaining_after")
        if previous.get("status") != "completed" or type(remaining) is not int:
            raise ValueError("unresolved execution or unavailable usage")
        if remaining <= 0 or balance > remaining:
            raise ValueError("token budget exhausted or allowance exceeds remaining budget")
        sessions.add(nonempty(previous.get("session"), "previous session"))
    run.mkdir(mode=0o700)
    return run, sessions


def execute(path, brief, *, authorize, write=False, timeout=900):
    if timeout <= 0:
        raise ValueError("timeout must be positive")
    path = path.resolve(strict=True)
    with path.open("rb") as source:
        fcntl.flock(source, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not os.path.samestat(os.fstat(source.fileno()), path.stat()):
            raise ValueError("trace changed before launch")
        trace = decode(source.read())
        template = check_brief(trace, brief)
        if authorize != (template.get("execution_id") or template.get("review_id")):
            raise ValueError("explicit authorization for this brief is required")
        workspace = Path(brief["workspace"])
        if not workspace.is_absolute() or not workspace.is_dir():
            raise ValueError("expected an absolute workspace directory")
        workspace = workspace.resolve()
        if workspace in path.parents:
            raise ValueError("keep the lead trace and evidence outside the delegated workspace")
        command, prompt = invocation(brief, workspace, write)
        run, sessions = reserve(path.with_name(path.name + ".codex-runs"), trace, brief)
        save(run / "request.json", {"command": command, "brief": brief, "timeout": timeout})
        report = dict(status="failed", session=None, exit_code=None, write=write,
                      remaining_before=brief["remaining_tokens"], remaining_after=None,
                      usage={"status": "unavailable"}, evidence=str(run))
        events = run / "events.jsonl"
        try:
            with events.open("xb") as stdout, (run / "stderr.log").open("xb") as stderr:
                try:
                    process = subprocess.run(command, input=prompt, cwd=workspace, stdout=stdout,
                                             stderr=stderr, timeout=timeout, check=False)
                    report["exit_code"] = process.returncode
                    if process.returncode < 0:
                        report.update(status="interrupted", interruption=f"signal {-process.returncode}")
                except (subprocess.TimeoutExpired, KeyboardInterrupt) as error:
                    report.update(status="interrupted", interruption=type(error).__name__)
            response = read_turn(events, report)
            if report["exit_code"] != 0:
                raise ValueError("Codex did not exit successfully")
            if report["session"] in sessions:
                raise ValueError("reused session")
            if not write:
                if "session" not in response or response["session"] not in (None, report["session"]):
                    raise ValueError("invalid verifier session")
                if response.get("read_only") is not True:
                    raise ValueError("verifier did not retain read-only authority")
                response["session"] = report["session"]
            if decode(path.read_bytes()) != trace:
                raise ValueError("trace changed during execution")
            proposal = advance(path, brief=brief, response=response)
            save(run / "response.json", response)
            report.update(status="completed", proposal=proposal)
        except (ValueError, OSError, skills.SkillError) as error:
            report["error"] = str(error)
        finally:
            save(run / "result.json", report)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--brief", type=Path, required=True)
    parser.add_argument("--authorize", required=True, help="Lead-approved execution_id or review_id")
    parser.add_argument("--allow-write", action="store_true", help="Authorize implementer workspace writes")
    parser.add_argument("--timeout", type=int, default=900, help="Seconds for one invocation")
    args = parser.parse_args()
    try:
        report = execute(args.trace, decode(args.brief.read_bytes()), authorize=args.authorize,
                         write=args.allow_write, timeout=args.timeout)
    except (ValueError, OSError, skills.SkillError) as error:
        parser.error(str(error))
    json.dump(report, sys.stdout, indent=2)
    print()
    return 0 if report["status"] == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
