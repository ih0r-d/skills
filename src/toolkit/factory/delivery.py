"""Reproduce one Dependabot change locally and return a reviewed PR to its human owner."""

import hashlib
import json
from pathlib import Path
import re

from toolkit.release.github import GitHub
from toolkit.teams import coordinator, execution
from toolkit.teams.brief import CONTRACT
from toolkit.teams.contracts import load_contract, nonempty, validate_trace

from .github import WORKFLOW, inspect
from .storage import check_state


def run(factory, *, team, project, repository, number, base, head, workspace: Path, state: Path,
        model, gates, token="", authorize=None, approve=None, confirmation=None):
    """Use one protected Teams trace per PR revision. The operator owns all gate inputs."""
    group, = [t for t in factory.teams if t.id == team]
    target, = [p for p in group.projects if p.id == project]
    policy = target.policy
    if (target.scm, target.ci, target.dependency) != ("github", "github-actions", "dependabot"):
        raise ValueError("unsupported provider binding")
    needed = {"model", "fresh-session", "structured-response", "workspace-write", "read-only", "sandbox"}
    if (not {"lead", "implementer", "verifier"} <= set(group.roles)
            or not needed <= set(policy.capabilities) or "dependency-update" not in policy.operations
            or not policy.permits_path(WORKFLOW)):
        raise ValueError("missing roles, capabilities or dependency-update permission")
    nonempty(model, "model")
    if not re.fullmatch("[1-9][0-9]*", target.repository):
        raise ValueError("expected a numeric GitHub repository ID")
    gate = gates.get("client-approval", {})
    if (gate.get("status") != "approved" or gate.get("action") != "dependency-update"
            or gate.get("scope") != WORKFLOW or gate.get("target") != f"{target.repository}/{number}/{base}/{head}"):
        raise ValueError("expected client approval for the pinned assignment")
    if workspace.is_symlink() or not workspace.is_absolute():
        raise ValueError("expected a dedicated absolute workspace")
    workspace = workspace.resolve(strict=True)
    check_state(state, workspace)
    get = GitHub(repository, token, public=True).request
    snapshot = inspect(get, target, number, base, head)
    before, after, change, runs = snapshot
    path = state / f"{target.repository}-{number}-{head}.json"
    binding = [factory.digest, team, project, repository, number, base, head, str(workspace),
               str(path), model, gates, runs]
    assignment = hashlib.sha256(json.dumps(binding, sort_keys=True).encode()).hexdigest()
    criteria = [f"{key}: {value}" for key in ("verification", "evidence") for value in getattr(policy, key)]
    first = {"from": "intake", "to": "execute", "slice": assignment, "dependencies": {assignment: []},
             "completed": [], "gates": gates, "authority": "Edit only the disposable workflow. No external actions.",
             "scope": WORKFLOW, "criteria": criteria, "corrections_before": 0, "corrections_after": 0}
    validate_trace(load_contract(CONTRACT), [first])
    evidence = execution.evidence_root(path)
    if path.is_symlink() or (path.exists() and (not path.is_file() or path.stat().st_nlink != 1)):
        raise ValueError("invalid trace path")
    if not path.exists():
        if authorize is not None or approve is not None or confirmation is not None:
            raise ValueError("preview required before execution")
        if evidence.exists():
            raise ValueError("missing trace for existing reservations")
        execution.save(path, [first])
    automatic = target.execution == "automatic" and authorize is not None
    if automatic and authorize != assignment:
        raise ValueError("stale automatic authorization")
    if authorize is not None and (approve is not None or confirmation is not None):
        raise ValueError("supply one lead decision at a time")
    limits = dict(max_delegations=policy.max_attempts, token_allowance=policy.max_tokens)
    workflow = workspace / WORKFLOW
    while True:
        trace = execution.decode(path.read_bytes())
        if trace[:1] != [first] or any(row.get("candidate") != head for row in trace[1:]):
            raise ValueError("assignment or candidate changed")
        implementing = trace[-1]["to"] == "execute"
        pending = execution.attempt_path(path, trace).exists()
        expected = before if implementing and not pending else after
        if (set(workspace.rglob("*")) != {workflow, workflow.parent, workflow.parent.parent}
                or workflow.resolve(strict=True) != workflow or not workflow.is_file()
                or workflow.stat().st_nlink != 1 or workflow.read_bytes() != expected):
            raise ValueError("workspace differs from pinned workflow")
        options = dict(client="codex", required=["sandbox"], model=model, workspace=str(workspace), base=base,
                       environment_keys=("PATH", "HOME", "CODEX_HOME", "LANG"),
                       task=f"Reproduce or review these action pins: {change}. Candidate SHA {head}.",
                       probes=["Inspect the workflow for the exact action pins"],
                       skill="implement" if implementing else "review-code")
        decision = {}
        if pending and implementing:
            decision["candidate"] = head
        if confirmation is not None:
            decision["confirmation"] = confirmation
        result = coordinator.run(path, **limits, delegation=None if approve else options,
                                 approve=approve, **decision)
        if result["status"] in ("blocked", "failed"):
            return result
        if result["status"] == "completed" and approve is None:
            return dict(result, repository=repository, number=number, base=base, head=head,
                        runs=runs, review=trace[-1]["review"]["review_id"], disposition="human review")
        preview = result.get("preview")
        if approve is not None:
            approve = confirmation = None
        elif preview and authorize is not None:
            grant = preview["delegation_id"] if automatic else authorize
            result = coordinator.run(path, **limits, delegation=options, authorize=grant, write=implementing)
            if result["status"] in ("blocked", "failed"):
                return result
            if not automatic:
                authorize = None
        elif automatic and implementing and result.get("proposal", {}).get("to") == "verify":
            approve = result["proposal"]["proposal_id"]
            continue
        else:
            return dict(result, assignment=assignment, runs=runs)
        if inspect(get, target, number, base, head) != snapshot:
            raise ValueError("GitHub evidence changed")
