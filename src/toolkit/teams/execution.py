"""Run one explicitly authorized Change Delivery brief with a selected client."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from toolkit import installer as skills
from .handoff import advance, check_brief
from .contracts import nonempty, record


def decode(data):
    def invalid(value):
        raise ValueError(f"invalid JSON number: {value}")

    return json.loads(data, object_pairs_hook=skills.unique_catalog_keys, parse_constant=invalid)


def save(path, value):
    with path.open("x", encoding="utf-8") as output:
        json.dump(value, output, indent=2, allow_nan=False)
        output.flush()
        os.fsync(output.fileno())


CLIENTS = ("codex", "claude")


def adapter_for(client):
    if client == "codex":
        from . import codex as adapter
    elif client == "claude":
        from . import claude as adapter
    else:
        raise ValueError(f"unsupported client: {client}")
    return adapter


def account(report, raw, normalize):
    """Charge one aggregate only. Preserve vendor details even for estimates."""
    if raw is None:
        return
    report["native_usage"] = record(raw, "usage")
    if raw.get("estimated") or raw.get("status") == "estimated":
        report["usage"] = {"status": "estimated"}
        return
    if raw.get("status", "reported") != "reported":
        return
    usage = normalize(raw)
    if usage is None:
        return
    report["usage"] = {"status": "reported", **usage}
    balance = report["remaining_before"] - usage["total_tokens"]
    report.update(remaining_after=max(0, balance), overrun_tokens=max(0, -balance))


def evidence_root(path):
    # Both clients retain reservations from the original adapter.
    root = path.with_name(path.name + ".codex-runs")
    if root.is_symlink():
        raise ValueError("invalid evidence directory")
    return root


def check_usage(previous):
    usage = record(previous.get("usage"), "prior usage")
    before, spent = previous.get("remaining_before"), usage.get("total_tokens")
    remaining = previous.get("remaining_after")
    if (usage.get("status") != "reported" or type(before) is not int or type(spent) is not int
            or spent <= 0 or before <= 0 or type(remaining) is not int
            or max(0, before - spent) != remaining or previous.get("overrun_tokens") != max(0, spent - before)):
        raise ValueError("unavailable or inconsistent prior usage")
    return spent


def check_files(prior):
    for name in ("request.json", "response.json", "events.jsonl"):
        evidence = prior / name
        if not evidence.is_file() or not evidence.stat().st_size:
            raise ValueError(f"missing prior execution evidence: {name}")


def attempt_path(path, trace):
    state, name = trace[-1]["to"], trace[-1]["slice"]
    ordinal = sum(row["slice"] == name and row["to"] == state for row in trace)
    return evidence_root(path) / hashlib.sha256(json.dumps([name, state, ordinal]).encode()).hexdigest()


def history(path):
    """Read the tightest recorded balance without creating an attempt."""
    root = evidence_root(path)
    balance = None
    sessions = set()
    if not root.exists():
        return balance, sessions
    for prior in root.iterdir():
        result = prior / "result.json"
        if not result.is_file():
            raise ValueError("unfinished attempt; reconcile existing evidence")
        previous = record(decode(result.read_bytes()), "prior execution")
        remaining = previous.get("remaining_after")
        if previous.get("status") != "completed" or type(remaining) is not int:
            raise ValueError("unresolved execution or unavailable usage")
        if remaining <= 0:
            raise ValueError("token budget exhausted")
        check_usage(previous)
        check_files(prior)
        balance = remaining if balance is None else min(balance, remaining)
        sessions.add(nonempty(previous.get("session"), "previous session"))
    return balance, sessions


def admit(path, trace, brief):
    """One directory per state entry, independent of changes to settings or allowance."""
    balance = brief["remaining_tokens"]
    if balance is None:
        raise ValueError("a known positive token allowance is required")
    run = attempt_path(path, trace)
    if run.exists():
        raise ValueError("attempt already reserved; reconcile existing evidence")
    remaining, sessions = history(path)
    if remaining is not None and balance > remaining:
        raise ValueError("allowance exceeds remaining budget")
    return run, sessions


def execute(path, brief, *, client, authorize, write=False, timeout=900, required=(),
            preview=False, expected_trace=None, environment_keys=None):
    """Run one brief. Adapters supply capabilities, invocation and read_turn."""
    adapter = adapter_for(client)
    if timeout <= 0:
        raise ValueError("timeout must be positive")
    path = path.resolve(strict=True)
    with path.open("rb") as source:
        fcntl.flock(source, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not os.path.samestat(os.fstat(source.fileno()), path.stat()):
            raise ValueError("trace changed before launch")
        trace = decode(source.read())
        if expected_trace is not None and trace != expected_trace:
            raise ValueError("trace changed since preparation")
        template = check_brief(trace, brief)
        if not preview and authorize != (template.get("execution_id") or template.get("review_id")):
            raise ValueError("explicit authorization for this brief is required")
        workspace = Path(brief["workspace"])
        if not workspace.is_absolute() or not workspace.is_dir():
            raise ValueError("expected an absolute workspace directory")
        workspace = workspace.resolve()
        if workspace in path.parents:
            raise ValueError("keep the lead trace and evidence outside the delegated workspace")
        if (brief["role"] == "implementer") is not write:
            raise ValueError("only implementers require --allow-write")
        permission = "workspace-write" if write else "read-only"
        needed = {"fresh-session", "structured-response", permission, *brief["settings"], *required}
        attach_schema = None if write else getattr(adapter, "attach_review_schema", None)
        capabilities = adapter.CAPABILITIES | {"json-schema"} if attach_schema else adapter.CAPABILITIES
        missing = needed - capabilities
        if missing:
            raise ValueError(f"{client} unsupported capabilities: {sorted(missing)}")
        command, prompt, controls = adapter.invocation(brief, workspace, write)
        run, sessions = admit(path, trace, brief)
        if preview:
            return dict(permission=permission, required=sorted(needed))
        run.parent.mkdir(mode=0o700, exist_ok=True)
        run.mkdir(mode=0o700)
        if attach_schema:
            attach_schema(command, brief, run)
        save(run / "request.json", {"client": client, "command": command, "brief": brief,
                                    "timeout": timeout, "required": sorted(needed)})
        report = dict(client=client, permission=permission, controls=controls, fresh_requested=True,
                      prompt_bytes=len(prompt), overrun_tokens=None, status="failed",
                      session=None, exit_code=None, write=write,
                      remaining_before=brief["remaining_tokens"], remaining_after=None,
                      usage={"status": "unavailable"}, evidence=str(run))
        events = run / "events.jsonl"
        try:
            with events.open("xb") as stdout, (run / "stderr.log").open("xb") as stderr:
                try:
                    env = None if environment_keys is None else {
                        key: os.environ[key] for key in environment_keys if key in os.environ
                    }
                    process = subprocess.run(command, input=prompt, cwd=workspace, stdout=stdout, env=env,
                                             stderr=stderr, timeout=timeout, check=False)
                    report["exit_code"] = process.returncode
                    if process.returncode < 0:
                        report.update(status="interrupted", interruption=f"signal {-process.returncode}")
                except (subprocess.TimeoutExpired, KeyboardInterrupt) as error:
                    report.update(status="interrupted", interruption=type(error).__name__)
            response = adapter.read_turn(events, report)
            if report["exit_code"] != 0:
                raise ValueError(f"{client} did not exit successfully")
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


def main(client=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    if client is None:
        parser.add_argument("--client", choices=CLIENTS, required=True)
    parser.add_argument("--require", action="append", default=[], help="Required execution capability")
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--brief", type=Path, required=True)
    parser.add_argument("--authorize", required=True, help="Lead-approved execution_id or review_id")
    parser.add_argument("--allow-write", action="store_true", help="Authorize implementer workspace writes")
    parser.add_argument("--timeout", type=int, default=900, help="Seconds for one invocation")
    args = parser.parse_args()
    try:
        report = execute(args.trace, decode(args.brief.read_bytes()), client=client or args.client,
                         required=args.require, authorize=args.authorize,
                         write=args.allow_write, timeout=args.timeout)
    except (ValueError, OSError, skills.SkillError) as error:
        parser.error(str(error))
    json.dump(report, sys.stdout, indent=2)
    print()
    return 0 if report["status"] == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
