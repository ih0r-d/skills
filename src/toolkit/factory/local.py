"""One local assignment, one writer, independent checks and an optional reviewer."""

import fcntl
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from toolkit import installer
from toolkit.teams import coordinator, execution
from toolkit.teams.contracts import nonempty

from .configuration import load_factory
from .isolation import backend, environment_keys, preflight, probe, runtime, toolchain_paths
from .storage import check_state
from .workspace import commit, create, digest, git, manifest, revision, safe_path, tree_entries, validate_tree, verify

ERRORS = (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, installer.SkillError)


def select(factory, team, project):
    for group in factory.teams:
        if group.id == team:
            for target in group.projects:
                if target.id == project and target.checkout:
                    return group, target
    raise ValueError("unknown local Team/Project")


def read(path):
    return execution.decode(path.read_bytes())


def paths(root, identity):
    if not re.fullmatch("[0-9a-f]{64}", identity):
        raise ValueError("invalid assignment ID")
    run = root / identity
    check_state(run, root / "worktrees")
    return run


def recover_check(report):
    # Older failed runs recorded no next action.
    if (report["status"] == "failed" and report.get("implementation_status") == "completed"
            and report.get("verification") == "failed" and report.get("delivery") == "pending"
            and len(report["agents"]) == 1 and report["checks"]
            and report["checks"][-1]["exit_code"] != 0):
        report["next"] = "check"
    return report


def issues(root, team, project):
    for run in root.iterdir():
        if not re.fullmatch("[0-9a-f]{64}", run.name) or run.is_symlink() or not (run / "status.json").is_file():
            continue
        request = read(run / "request.json")
        if (request["team"], request["project"]) != (team, project):
            continue
        report = read(run / "status.json")
        if "issue" in report:
            if digest(request) != run.name or report["id"] != run.name or digest(report) != read(run / "status.digest"):
                raise ValueError("assignment changed")
            yield recover_check(report)


def resolve(root, team, project, issue):
    matches = [r["id"] for r in issues(root, team, project) if r["issue"] == issue]
    if len(matches) != 1:
        raise ValueError("unknown or ambiguous issue")
    return matches[0]


def status(root, identity):
    run = paths(root, identity)
    with (run / "request.json").open("rb") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return dict(read(run / "status.json"), status="running", next=None, logs=str(run / "evidence"))
        if (run / "pending").exists():
            return dict(id=identity, status="blocked", reason="unfinished operation", logs=str(run / "evidence"))
        report = load_run(root, identity)[-1]
        return report


def load_run(root, identity):
    run = paths(root, identity)
    request = read(run / "request.json")
    if digest(request) != identity or request["root"] != str(root):
        raise ValueError("assignment changed")
    report = read(run / "status.json")
    if report["id"] != identity or read(run / "status.digest") != digest(report):
        raise ValueError("mismatched run")
    if (run / "pending").exists():
        raise ValueError("unfinished operation, reconcile evidence before further work")
    if report["evidence"] != digest(manifest(run / "evidence")):
        raise ValueError("execution evidence changed")
    workspace = Path(report["worktree"])
    if workspace != root / "worktrees" / request["team"] / request["project"] / report["branch"].removeprefix("feature/"):
        raise ValueError("invalid worktree")
    if report["status"] not in ("failed", "interrupted") and digest(manifest(workspace, report.get("excluded_outputs", ()))) != report["candidate"]:
        raise ValueError("workspace changed")
    return run, workspace, request, recover_check(report)


def submit(root, factory, team, project, task, files):
    with (root / "factory.yaml").open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _submit(root, factory, team, project, task, files)


def _submit(root, factory, team, project, task, files):
    group, target = select(factory, team, project)
    check_state(root, Path(target.checkout))
    inferred = not files
    if inferred:
        files = list(target.policy.scope)
    scope = sorted(set(map(safe_path, files)))
    if not scope or any(not target.policy.permits_path(name) for name in scope):
        raise ValueError("requested files outside policy")
    base = revision(target.checkout)
    request = dict(root=str(root), factory=factory.digest, team=team, project=project, base=base,
                   task=nonempty(task, "task"), files=scope, checkout=target.checkout,
                   client=group.client, verifier=group.verifier, mode=target.execution,
                   checks=target.checks, isolation=factory.isolation, model=group.model, effort=group.reasoning_effort,
                   accounting=target.accounting, delivery=target.delivery,
                   budget=target.policy.max_tokens, skills=["implement"] + (["review-code"] if group.verifier else []))
    if "codex" in (group.client, group.verifier) and (tools := toolchain_paths()):
        request["toolchain_read"] = tools
    identity = digest(request)
    run = root / identity
    if run.exists():
        return identity
    print("Preparing candidate", file=sys.stderr)
    entries = tree_entries(target.checkout, base)
    if inferred and not set(scope) <= {entry[0] for entry in entries}:
        raise ValueError("directory or new path scope requires explicit --file arguments")
    for name, _, _ in entries:
        if any(name.startswith(path + "/") or path.startswith(name + "/") for path in scope):
            raise ValueError(f"specify exact file paths without file/directory conflicts at {name!r}")
    run.mkdir(mode=0o700)
    execution.save(run / "request.json", request)
    evidence = run / "evidence"
    evidence.mkdir(mode=0o700)
    number = max((int(r["issue"][6:]) for r in issues(root, team, project)), default=0) + 1
    issue = f"LOCAL-{number:03}"
    slug = re.sub("[^a-z0-9]+", "-", task.lower())[:60].strip("-") or "task"
    name = issue + "-" + slug
    branch = "feature/" + name
    parent = root
    for part in ("worktrees", team, project):
        parent /= part
        if parent.is_symlink():
            raise ValueError("unsafe worktree parent")
        parent.mkdir(mode=0o700, exist_ok=True)
    workspace = parent / name
    files = create(target.checkout, base, workspace, branch, entries)
    execution.save(evidence / "base.json", files)
    report = dict(id=identity, issue=issue, branch=branch, worktree=str(workspace),
                  status="paused", next="implement", changes=[], checks=[], agents=[],
                  implementation_status="pending", verification="pending", delivery="pending",
                  accounting=target.accounting, allowance=request["budget"], tokens_used=0,
                  remaining=request["budget"], budget_status="available",
                  candidate=digest(files), evidence=digest(manifest(evidence)))
    execution.save(run / "status.json", report)
    execution.save(run / "status.digest", digest(report))
    return identity


def prerequisites(root, factory, group, target):
    checkouts = [p.checkout for team in factory.teams for p in team.projects if p.checkout]
    boundary = backend(factory.isolation), root, checkouts
    print(f"Validating client {group.client} and {boundary[0]} security policy", file=sys.stderr)
    clients = {group.client: preflight(group.client, boundary, "implement")}
    roles = ["check"] + (["implement"] if group.client == "claude" else [])
    if group.verifier:
        if group.verifier == "claude":
            roles.append("review")
        clients[group.verifier] = preflight(group.verifier, boundary, "review")
    for name, executable, *_ in target.checks:
        if not Path(executable).is_file() or not os.access(executable, os.X_OK):
            raise ValueError(f"check {name}: missing executable {executable}")
    probe(*boundary, roles)
    return boundary, clients


def delegate(path, workspace, request, report, target, client, write, boundary, clients):
    policy = target.policy
    identity = report["id"]
    label = "candidate-" + identity
    keys = environment_keys(client)
    role = "implement" if write else "review"
    with runtime(boundary, workspace, role, client, clients[client], request["files"]) as launcher:
        options = dict(client=client, workspace=str(workspace), base=request["base"], managed=True,
                       launch=launcher,
                       environment_keys=keys, task=request["task"], skill="implement" if write else "review-code",
                       probes=["Inspect the scoped files against the task and report concrete observations"])
        if write:
            options.update(model=request["model"] or None, reasoning_effort=request["effort"] or None)
        print(f"Starting {client} {role} with {options['skill']}", file=sys.stderr, flush=True)
        preview = coordinator.step(path, **options, remaining_tokens=report.get("remaining", policy.max_tokens))
        result = coordinator.step(path, **options, remaining_tokens=preview["remaining_tokens"],
                                  authorize=preview["delegation_id"], write=write)
    report["agents"].append({k: result[k] for k in (
        "client", "session", "status", "exit_code", "overrun_tokens", "usage", "native_details", "native_usage", "error",
        "sandbox_denial", "evidence"
    ) if k in result})
    if result["usage"]["status"] == "reported":
        usage = result["usage"]
        spent = execution.check_usage(result)
        report["total_tokens"] = report.get("total_tokens", 0) + spent
        if request["accounting"] == "uncached":
            spent = usage.get("uncached_input_tokens", usage["input_tokens"]) + usage["output_tokens"]
        report["tokens_used"] += spent
        balance(report)
    else:
        report["budget_status"] = "unknown"
    if result["status"] != "completed":
        if result["status"] == "interrupted":
            report["status"] = "interrupted"
        reason = result.get("interruption") or result.get("error", "delegation failed")
        raise ValueError(f"{reason}. Evidence {result['evidence']}")
    if write:
        proposal = coordinate(path, policy, candidate=label)["proposal"]
        if proposal["to"] != "verify":
            raise ValueError(proposal["blocker"]["cause"])
        report["implementation_status"] = "completed"
        report["implementation"] = proposal["implementation"]
        report["probes"] = proposal["checks"]
    else:
        proposal = coordinate(path, policy)["proposal"]
        report["observations"] = proposal["observations"]
        if any(item["outcome"] != "passed" for item in proposal["observations"].values()):
            raise ValueError("independent review did not pass")


def coordinate(path, policy, **decision):
    result = coordinator.run(path, max_delegations=policy.max_attempts,
                             managed=True, token_allowance=policy.max_tokens, **decision)
    if result["status"] in ("blocked", "failed"):
        raise ValueError(result["reason"])
    return result


def balance(report):
    left = report["allowance"] - report["tokens_used"]
    report["remaining"] = max(0, left)
    report["budget_status"] = "available" if left > 0 else "exhausted" if not left else "exceeded"


def resume(root, factory, identity, action, extra=0):
    run = paths(root, identity)
    with (run / "request.json").open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return _advance(root, factory, identity, action, extra)


def _advance(root, factory, identity, action, extra):
    run, workspace, request, report = load_run(root, identity)
    action = action or report.get("next")
    if not action or report.get("next") != action:
        raise ValueError("stale decision")
    if extra < 0 or (extra and action not in ("review", "deliver")):
        raise ValueError("invalid budget extension")
    report["allowance"] += extra
    balance(report)
    if action == "review" and not report["remaining"] or action == "deliver" and report["budget_status"] == "exceeded":
        raise ValueError("authorize additional budget with --add-tokens")
    report.pop("reason", None)
    report["status"] = "paused"
    if factory.digest != request["factory"]:
        raise ValueError("configuration changed")
    group, target = select(factory, request["team"], request["project"])
    if "codex" in (group.client, group.verifier) and request.get("toolchain_read", []) != toolchain_paths():
        raise ValueError("toolchain permissions changed")
    check_state(root, Path(target.checkout))
    policy = target.policy
    path = run / "evidence" / "trace.json"

    ignored = report.get("excluded_outputs", ())
    if action == "check" and not group.verifier and target.delivery == "inspect":
        validate_tree(workspace, request, report)
        ignored = tuple(name for name in ("node_modules", "dist")
                        if (workspace / name).is_dir() and not (workspace / name).is_symlink()
                        and not git(workspace, "ls-files", "--", name)
                        and not any(f.split("/")[0] == name for f in request["files"]))

    def recheck():
        current = load_factory("factory.yaml", trusted_root=root)
        if current.digest != request["factory"] or revision(target.checkout) != request["base"]:
            raise ValueError("configuration or HEAD changed")
        validate_tree(workspace, request, report)
        if digest(manifest(workspace, ignored)) != report["candidate"]:
            raise ValueError("candidate changed")

    recheck()
    if action == "check":
        boundary = backend(factory.isolation), root, [
            p.checkout for team in factory.teams for p in team.projects if p.checkout]
        clients = {}
        probe(*boundary, ["check"])
    else:
        boundary, clients = prerequisites(root, factory, group, target)
    report["isolation"] = dict(engine=boundary[0], codex_profile="factory" if "codex" in clients else None,
                               checkout_hidden=True, state_hidden=True,
                               review_read_only=bool(group.verifier))
    source = f"{target.execution} {action} {identity} via {boundary[0]}"
    start = time.monotonic()
    print(f"Approved {action} ({target.execution})", file=sys.stderr)
    decision = dict(action=action, additional_tokens=extra, source=source, clients=clients, isolation=report["isolation"])
    execution.save(run / "pending", decision)
    try:
        if action == "implement":
            scope = "\n".join(request["files"])
            gate = dict(status="approved", action="engineering", scope=scope, target=identity, source=source)
            first = {"from": "intake", "to": "execute", "slice": identity, "dependencies": {identity: []},
                     "completed": [], "gates": {"client-approval": gate}, "scope": scope,
                     "authority": "Edit only scoped files. No external effects or delegation. "
                                  "Use candidate-" + identity + " as the candidate label for edits and checks. "
                                  "Factory runs separate project checks.",
                     "criteria": ["Satisfy the requested task within scope"],
                     "corrections_before": 0, "corrections_after": 0}
            execution.save(path, [first])
            delegate(path, workspace, request, report, target, group.client, True, boundary, clients)
        if action in ("implement", "check"):
            report["check_attempt"] = report.get("check_attempt", int(bool(report["checks"]))) + 1
            label = "candidate-" + identity
            proposal = coordinate(path, policy, candidate=label)["proposal"]
            if (proposal["to"] != "verify" or proposal["implementation"] != report["implementation"]
                    or proposal["checks"] != report["probes"]):
                raise ValueError("implementation handoff changed")
            report["verification"] = "checking"
            report["excluded_outputs"] = ignored
            verify(path.parent, workspace, target, proposal["changed_paths"],
                   request["files"], report, boundary, ignored)
            recheck()
            if group.verifier:
                coordinate(path, policy, candidate=label, approve=proposal["proposal_id"])
            report["verification"] = "review pending" if group.verifier else "passed"
            report["next"] = "review" if group.verifier else None
        if report["next"] == "review" and report["remaining"] and (
                action == "review" or (action == "implement" and target.execution == "automatic")):
            delegate(path, workspace, request, report, target, group.verifier, False, boundary, clients)
            report["next"] = "confirm"
        if action == "confirm" or (report["next"] == "confirm" and target.execution == "automatic"):
            recheck()
            confirmation = dict(session=report["agents"][-1]["session"], isolation="fresh-session",
                                source=source, read_only_source=source)
            proposal = coordinate(path, policy, confirmation=confirmation)["proposal"]
            if proposal["to"] != "complete":
                raise ValueError(proposal["blocker"]["cause"])
            result = coordinate(path, policy, confirmation=confirmation, approve=proposal["proposal_id"])
            if result["status"] != "completed":
                raise ValueError("incomplete review")
            report.update(next=None, verification="passed")
        if action == "deliver":
            report["next"] = None
        recheck()
        if report["budget_status"] == "exceeded" or (report["next"] == "review" and not report["remaining"]):
            report.update(status="paused", next=report["next"] or "deliver",
                          reason="token budget reached, authorize additional budget with --add-tokens")
        if not report["next"]:
            if report["verification"] != "passed":
                raise ValueError("verification incomplete")
            if target.delivery == "commit":
                commit(workspace, request, report)
            else:
                report["delivery"] = "inspect"
            report.update(status="completed")
    except ERRORS as error:
        if report["implementation_status"] == "pending":
            report["implementation_status"] = "failed"
        elif report["verification"] != "passed":
            report["verification"] = "failed"
        else:
            report["delivery"] = "failed"
        status = "interrupted" if report["status"] == "interrupted" else "failed"
        reason = str(error)
        if report["agents"]:
            denial = report["agents"][-1].get("sandbox_denial")
            if denial and denial not in reason:
                reason = f"{reason}. Earlier event: {denial}"
        report.update(status=status, next=None, reason=reason)
    recover_check(report)
    report["duration_seconds"] = round(report.get("duration_seconds", 0) + time.monotonic() - start, 3)
    report["evidence"] = digest(manifest(path.parent))
    execution.save(run / "updated.json", report)
    os.replace(run / "updated.json", run / "status.json")
    execution.save(run / "updated.digest", digest(report))
    os.replace(run / "updated.digest", run / "status.digest")
    record = f"check-{report['check_attempt']}" if action == "check" else action
    (run / "pending").rename(run / (record + ".json"))
    return report
