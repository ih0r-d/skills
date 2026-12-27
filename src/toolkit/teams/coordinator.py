"""Preview or launch one Change Delivery delegation. The lead records transitions."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

from toolkit import installer as skills
from .brief import CONTRACT, prepare_brief
from .execution import CLIENTS, attempt_path, check_files, check_usage, decode, evidence_root, execute, history
from .handoff import CANDIDATE_REQUIRED, advance, ingest, proposal
from .contracts import load_contract, nonempty, record, validate_trace


def step(path, *, client, authorize=None, write=False, required=(), timeout=900,
         environment_keys=None, managed=False, launch=None, **options):
    """Rebuild the request on every call. Only an exact preview ID permits launch."""
    path = path.resolve(strict=True)
    trace = decode(path.read_bytes())
    if options.get("remaining_tokens") is None:
        options["remaining_tokens"], _ = history(path)
    brief = prepare_brief(trace, **options)
    needs_write = brief["role"] == "implementer"
    if write and not needs_write:
        raise ValueError("verifier cannot receive write authority")
    request = dict(client=client, timeout=timeout, required=sorted(set(required)), expected_trace=trace)
    if launch:
        request["launch"] = launch
    if managed:
        request["managed"] = True
    if environment_keys is not None:
        request["environment_keys"] = sorted(environment_keys)
    identity = json.dumps([str(path), str(Path(brief["workspace"]).resolve()), brief, request],
                          sort_keys=True, separators=(",", ":"), allow_nan=False)
    delegation_id = hashlib.sha256(identity.encode()).hexdigest()
    if authorize is None:
        controls = execute(path, brief, preview=True, authorize=None, write=needs_write, **request)
        return dict(status="preview", delegation_id=delegation_id, client=client, role=brief["role"],
                    skill=brief["skill"], remaining_tokens=brief["remaining_tokens"], timeout=timeout,
                    brief=brief, **controls)
    if authorize != delegation_id:
        raise ValueError("stale or mismatched delegation authorization")
    identifier = brief["response"]["execution_id" if needs_write else "review_id"]
    report = execute(path, brief, authorize=identifier, write=write, **request)
    return dict(delegation_id=delegation_id, brief=brief, **report)


def recover(path, trace, summary, managed=False):
    """Match reservations to state entries and replay recorded handoffs in trace order."""
    root = evidence_root(path)
    runs = set(root.iterdir()) if root.exists() else set()
    summary["delegations"] = len(runs)
    balance = None
    sessions = set()
    pending = None
    for index, row in enumerate(trace, 1):
        if row["to"] not in ("execute", "verify"):
            continue
        prefix = trace[:index]
        run = attempt_path(path, prefix)
        following = trace[index] if index < len(trace) else None
        if run not in runs:
            if following and following["to"] != "plan":
                summary.update(remaining_tokens=None, tokens_used=None)
                raise ValueError("missing delegation evidence")
            continue
        runs.remove(run)
        summary["evidence"] = str(run)
        if not (run / "result.json").is_file():
            summary.update(remaining_tokens=None, tokens_used=None)
            raise ValueError("unfinished attempt")
        result = record(decode((run / "result.json").read_bytes()), "execution")
        if result.get("remaining_after") is None:
            summary.update(remaining_tokens=None, tokens_used=None)
        else:
            spent = check_usage(result)
            if not managed and balance is not None and result["remaining_before"] > balance:
                raise ValueError("recorded allowance exceeds previous balance")
            balance = result["remaining_after"]
            summary["tokens_used"] += spent
            summary["remaining_tokens"] = min(balance,
                                              max(0, summary["remaining_tokens"] - spent))
        if result.get("status") == "failed":
            summary.update(status="failed")
            raise ValueError(result.get("error", "client failed"))
        if result.get("status") != "completed" or summary["remaining_tokens"] is None:
            raise ValueError("unresolved execution or unavailable usage")
        check_files(run)
        request = record(decode((run / "request.json").read_bytes()), "request")
        brief = record(request.get("brief"), "brief")
        response = record(decode((run / "response.json").read_bytes()), "response")
        session = nonempty(result.get("session"), "session")
        if (session in sessions or response.get("session", session) != session
                or request.get("client") != result.get("client") or request.get("client") not in CLIENTS
                or brief.get("remaining_tokens") != result["remaining_before"]):
            raise ValueError("inconsistent execution evidence")
        sessions.add(session)
        original = ingest(prefix, brief, response)
        if result.get("proposal") != proposal(prefix, original):
            raise ValueError("response differs from recorded proposal")
        if following is None:
            pending = dict(brief=brief, response=response)
            summary.update(client=request["client"], session=session)
        else:
            candidate = following.get("candidate") if following["to"] == "verify" else None
            approved = ingest(prefix, brief, response, candidate=candidate,
                              confirmation=following.get("confirmation"), correction=following.get("correction"))
            if following != proposal(prefix, approved):
                raise ValueError("handoff differs from recorded evidence")
    if runs:
        raise ValueError("unmatched delegation evidence")
    return pending


def run(path, *, max_delegations, token_allowance, delegation=None, authorize=None, write=False,
        candidate=None, confirmation=None, correction=None, approve=None, managed=False):
    """Consume one lead decision, then run to the next gate. Limits cover the entire trace."""
    summary = dict(status="blocked")
    try:
        if any(type(n) is not int or n < 0 for n in (max_delegations, token_allowance)):
            raise ValueError("expected nonnegative integer limits")
        path = path.resolve(strict=True)
        contract = load_contract(CONTRACT)
        while True:
            trace = decode(path.read_bytes())
            if not isinstance(trace, list) or not trace:
                raise ValueError("expected a nonempty transition array")
            validate_trace(contract, trace)
            if len({row["slice"] for row in trace}) != 1:
                raise ValueError("bounded execution requires one slice")
            state = trace[-1]["to"]
            summary = dict(status="blocked", state=state, remaining_tokens=token_allowance,
                           tokens_used=0, corrections=trace[-1]["corrections_after"])
            pending = recover(path, trace, summary, managed)
            if state == "complete":
                return dict(summary, status="completed")
            if state == "blocked":
                return dict(summary, reason=trace[-1]["blocker"]["cause"])
            if state not in ("execute", "verify"):
                return dict(summary, status="paused", reason="lead")
            if pending:
                if authorize is not None or write:
                    raise ValueError("delegation already reserved")
                row = advance(path, **pending, candidate=candidate, confirmation=confirmation,
                              correction=correction, approve=approve)
                if approve is None:
                    reason = "transition approval"
                    if state == "verify" and confirmation is None:
                        reason = "independence confirmation"
                    elif row.get("blocker", {}).get("cause") == CANDIDATE_REQUIRED:
                        reason = "candidate confirmation"
                    return dict(summary, status="paused", reason=reason, proposal=row)
                approve = candidate = confirmation = correction = None
                continue
            if any(value is not None for value in (approve, candidate, confirmation, correction)):
                raise ValueError("no pending handoff")
            if managed and delegation is None:
                return dict(summary, status="paused", reason="Factory budget decision")
            if not summary["remaining_tokens"]:
                return dict(summary, reason="token budget exhausted")
            if summary["delegations"] >= max_delegations:
                return dict(summary, reason="delegation limit")
            if delegation is None:
                return dict(summary, status="paused", reason="delegation configuration")
            options = record(delegation, "delegation")
            if not {"client", "skill", "probes"} <= options.keys():
                raise ValueError("expected client, skill and probes")
            result = step(path, **options, remaining_tokens=summary["remaining_tokens"],
                          authorize=authorize, write=write)
            if result["status"] == "preview":
                return dict(summary, status="paused", reason="authorization", preview=result)
            authorize = delegation = None
            write = False
    except (ValueError, OSError, skills.SkillError, TypeError, KeyError) as error:
        return dict(summary, reason=str(error))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--trace", dest="path", type=Path, required=True)
    parser.add_argument("--client", choices=CLIENTS, required=True)
    parser.add_argument("--skill", required=True)
    parser.add_argument("--probe", dest="probes", action="append", required=True)
    for key in ("task", "workspace", "base", "model", "reasoning-effort"):
        parser.add_argument("--" + key)
    parser.add_argument("--remaining-tokens", type=int, help="Defaults to the recorded balance")
    parser.add_argument("--require", dest="required", action="append", default=[])
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument("--authorize", help="Exact delegation_id from the reviewed preview")
    parser.add_argument("--allow-write", dest="write", action="store_true")
    args = parser.parse_args()
    try:
        result = step(**vars(args))
    except (ValueError, OSError, skills.SkillError) as error:
        parser.error(str(error))
    json.dump(result, sys.stdout, indent=2)
    print()
    return 0 if result["status"] in ("preview", "completed") else 1


if __name__ == "__main__":
    sys.exit(main())
