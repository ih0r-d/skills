"""Offline translation of one trusted maintenance assignment into Change Delivery."""

from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path

from toolkit.teams import execution, handoff
from toolkit.teams.brief import CONTRACT, prepare_brief
from toolkit.teams.contracts import load_contract, nonempty, text_set, validate_trace

from .configuration import Factory, Project
from .policy import _require_tuple, _require_type
from .providers import Candidate, Lifecycle, Maintenance, Operation, Provenance, Revision, Snapshot


@dataclass(frozen=True, slots=True)
class Attempt:
    """Original protected request and outcome. A reservation alone has no response."""

    client: str
    required: tuple[str, ...]
    brief: dict
    authorize: str
    response: dict | None = None
    implementation: Revision | None = None
    interruption_id: str | None = None


@dataclass(frozen=True, slots=True)
class BeforeDispatch:
    """Lead evidence identifying a blocker before any reservation."""

    blocker_id: str


@dataclass(frozen=True, slots=True, kw_only=True)
class Delivery:
    """Caller supplies a loaded Factory, pinned snapshot and lead-approved assignment."""

    factory: Factory
    project: str
    snapshot: Snapshot
    operation: Operation
    paths: tuple[str, ...]
    task: str
    authority: str
    workspace: str
    client: str
    model: str
    probes: tuple[str, ...]
    required: tuple[str, ...] = ()
    _project: Project = field(init=False, repr=False)

    def __post_init__(self):
        _require_type(Factory, self.factory)
        _require_type(Snapshot, self.snapshot)
        _require_type(str, self.project, self.task, self.authority, self.workspace, self.client, self.model)
        (team, project), = [(t, p) for t in self.factory.teams for p in t.projects if p.id == self.project]
        object.__setattr__(self, "_project", project)
        policy = project.policy
        if not {"lead", "implementer", "verifier"} <= set(team.roles):
            raise ValueError("missing Change Delivery roles")
        if self.snapshot.candidate.repository.scm.name != project.scm:
            raise ValueError("unexpected SCM")
        if type(self.operation) is not Operation or self.operation.value not in policy.operations:
            raise ValueError("operation prohibited")
        _require_tuple(str, self.paths, self.probes, self.required)
        if not text_set(list(self.paths), "paths") or any(
                ".git" in path.lower().split("/") or not policy.permits_path(path) for path in self.paths):
            raise ValueError("outside permitted scope")
        roots = set(self.paths)
        for path in self.paths:
            parts = path.split("/")
            if any("/".join(parts[:i]) in roots for i in range(1, len(parts))):
                raise ValueError("ambiguous file scope")
        nonempty(self.task, "task")
        nonempty(self.authority, "authority")
        nonempty(self.workspace, "workspace")
        nonempty(self.model, "model")
        nonempty(self.client, "client")
        needed = {"workspace-write", "read-only", "fresh-session", "structured-response", "model",
                  *self.required}
        available = execution.adapter_for(self.client).CAPABILITIES
        if not needed <= set(policy.capabilities) or not needed <= available:
            raise ValueError("unavailable or prohibited capabilities")

    def start(self, gates):
        """Construct a single-slice Teams trace using the lead's existing gate records."""
        policy = self._project.policy
        candidate = self.snapshot.candidate
        binding = [self.factory.digest, self.project, candidate.repository.scm.name,
                   candidate.repository.uid, candidate.uid, self.snapshot.base.uid, self.snapshot.head.uid,
                   self.operation.value, self.task, self.paths, self.workspace, self.client, self.model,
                   self.probes, self.required, self.authority, gates]
        name = hashlib.sha256(json.dumps(binding, sort_keys=True).encode()).hexdigest()
        criteria = [f"{kind}: {item}" for kind in ("verification", "evidence", "ci_checks")
                    for item in getattr(policy, kind)]
        return [{"from": "intake", "to": "execute", "slice": name, "dependencies": {name: []},
                 "completed": [], "gates": gates, "authority": self.authority,
                 "scope": "\n".join(self.paths), "criteria": criteria,
                 "corrections_before": 0, "corrections_after": 0}]

    def _prepare(self, trace, tokens):
        if type(tokens) is not int or not 0 < tokens <= self._project.policy.max_tokens:
            raise ValueError("invalid token balance")
        return prepare_brief(
            trace, skill="review-code" if trace[-1]["to"] == "verify" else "implement",
            probes=list(self.probes), task=f"{self.project} {self.operation.value} {self.task}",
            workspace=self.workspace, base=self.snapshot.head.uid, model=self.model, remaining_tokens=tokens)

    def _check_request(self, prefix, attempt):
        brief = attempt.brief
        if (attempt.client != self.client or attempt.required != self.required
                or not isinstance(brief, dict) or brief != self._prepare(prefix, brief.get("remaining_tokens"))):
            raise ValueError("historical delegation differs from assignment")
        verify = brief["state"] == "verify"
        key = "review_id" if verify else "execution_id"
        if nonempty(attempt.authorize, "authorization") != brief["response"][key]:
            raise ValueError("explicit brief authorization required")

    def _handoff(self, prefix, attempt, confirmation, correction):
        self._check_request(prefix, attempt)
        brief = attempt.brief
        verify = brief["state"] == "verify"
        if attempt.interruption_id is not None:
            raise ValueError("interruption cannot also supply a handoff")
        if attempt.response is None:
            raise ValueError("unresolved reservation")
        revision = attempt.implementation
        if revision is not None and (type(revision) is not Revision or revision == self.snapshot.head):
            raise ValueError("implementation revision mismatch")
        if verify and (revision is None or revision.uid != brief["candidate"]):
            raise ValueError("missing or mismatched review revision")
        row = handoff.ingest(prefix, brief, attempt.response, confirmation=confirmation,
                             correction=correction, candidate=None if verify or revision is None else revision.uid)
        if revision is None and (row["to"] != "blocked" or row["candidate"] is not None):
            raise ValueError("implementation confirmation required")
        return handoff.proposal(prefix, row)

    @staticmethod
    def _block(prefix, row, blocker_id, attempt_id=None):
        previous = prefix[-1]
        block = {k: previous[k] for k in ("slice", "dependencies", "completed", "gates")}
        n = previous["corrections_after"]
        block.update({"from": previous["to"], "to": "blocked", "blocker": row.get("blocker"),
                      "corrections_before": n, "corrections_after": n})
        if attempt_id is not None:
            block["attempt_id"] = attempt_id
        expected = handoff.proposal(prefix, block)
        if blocker_id != expected["proposal_id"]:
            raise ValueError("mismatched blocker")
        return expected

    def _history(self, trace, history, *, current: Candidate, metadata: Maintenance):
        """Replay each recorded decision from its original prefix and supplied evidence."""
        _require_type(Candidate, current)
        _require_type(Maintenance, metadata)
        if (current != Candidate(self.snapshot, Lifecycle.OPEN) or metadata.snapshot != self.snapshot
                or metadata.provider.name != self._project.dependency or metadata.operation is not self.operation
                or metadata.provenance is not Provenance.VERIFIED_PROVIDER):
            raise ValueError("stale or mismatched maintenance context")
        if not trace or trace[:1] != self.start(trace[0]["gates"]):
            raise ValueError("assignment changed")
        validate_trace(load_contract(CONTRACT), trace)
        _require_type(tuple, history)
        entries = iter(history)
        count = 0
        for i, row in enumerate(trace[1:], 1):
            prefix = trace[:i]
            if row["from"] == "blocked":
                expected = handoff.proposal(prefix, handoff.resume(prefix, row.get("resolution")))
            else:
                item = next(entries, None)
                if type(item) is BeforeDispatch:
                    expected = self._block(prefix, row, item.blocker_id)
                elif type(item) is Attempt:
                    count += 1
                    if item.interruption_id is None:
                        expected = self._handoff(prefix, item, row.get("confirmation"), row.get("correction"))
                    else:
                        self._check_request(prefix, item)
                        if item.response is not None or item.implementation is not None:
                            raise ValueError("ambiguous interruption evidence")
                        expected = self._block(prefix, row, item.interruption_id, item.authorize)
                else:
                    raise ValueError("missing delegation evidence")
            # Python equality conflates JSON booleans and numbers. Recompute the Teams ID.
            recorded = row.copy()
            stored_id = recorded.pop("proposal_id", None)
            recorded_id = handoff.proposal(prefix, recorded)["proposal_id"]
            if stored_id != recorded_id or recorded_id != expected["proposal_id"]:
                raise ValueError("recorded transition differs from approved proposal")
        if list(entries):
            raise ValueError("unmatched attempt evidence")
        if count > self._project.policy.max_attempts:
            raise ValueError("attempt budget exceeded")
        return count

    def brief(self, trace, *, history, remaining_tokens: int, **context):
        """Prepare only a fresh delegation. Supply all prior decisions in trace order."""
        if self._history(trace, history, **context) >= self._project.policy.max_attempts:
            raise ValueError("delegation budget exhausted")
        return self._prepare(trace, remaining_tokens)

    def preview(self, path, trace, **context):
        """Use Teams preflight only. No execution or write authorization is issued."""
        brief = self.brief(trace, **context)
        return execution.execute(path, brief, client=self.client, authorize=None, preview=True,
                                 write=brief["state"] == "execute", required=self.required,
                                 expected_trace=trace)

    def propose(self, trace, attempt: Attempt, *, history, confirmation=None, correction=None, **context):
        """Inspect one already admitted handoff. Recording remains a separate lead action."""
        _require_type(Attempt, attempt)
        if self._history(trace, history, **context) + 1 > self._project.policy.max_attempts:
            raise ValueError("attempt budget exceeded")
        return self._handoff(trace, attempt, confirmation, correction)


@dataclass(frozen=True, slots=True, init=False)
class ReviewedProposal:
    """Read a lead-recorded completion for human disposition only."""

    snapshot: Snapshot
    implementation: Revision
    digest: str
    changed_paths: tuple[str, ...]
    review_id: str

    def __init__(self, delivery: Delivery, path: Path, *, approve, history, current, metadata):
        _require_type(Delivery, delivery)
        trace = execution.decode(path.read_bytes())
        delivery._history(trace, history, current=current, metadata=metadata)
        last = trace[-1]
        if last["to"] != "complete" or nonempty(approve, "lead approval") != last["proposal_id"]:
            raise ValueError("matching recorded completion and approval required")
        object.__setattr__(self, "snapshot", delivery.snapshot)
        object.__setattr__(self, "implementation", Revision(last["candidate"]))
        object.__setattr__(self, "digest", delivery.factory.digest)
        object.__setattr__(self, "changed_paths", tuple(trace[-2]["changed_paths"]))
        object.__setattr__(self, "review_id", last["review"]["review_id"])
