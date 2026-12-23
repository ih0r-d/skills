# ADR 002 — Configuration-driven maintenance

**Proposed** — Future design only. No Factory files, dependency changes or operational storage in
A.5.

## Ownership and configuration

Start under `src/toolkit/factory/` with a single bounded Maintenance Controller in `controller.py`.
Keep loading in `configuration.py`, policy decisions in `policy.py` and durable coordination in
`storage.py` when needed. Add a registry only for concrete lookup needs and group provider modules
only as they grow. Factory must operate independently of toolkit release scripts, evaluation and
repository maintenance commands.

| Trusted input  | Owner                         | Permitted decisions                                                      |
| -------------- | ----------------------------- | ------------------------------------------------------------------------ |
| `factory.yaml` | Operator                      | Trust roots, allowed providers, global limits and capabilities           |
| `team.yaml`    | Team administrator            | Select allowed projects and narrower capabilities, budgets and checks    |
| `project.yaml` | Authorized project maintainer | Bind repository identity and restrict eligible updates, paths and checks |

Require `schema_version: 1` in each. Resolve explicit, trusted references and reject cycles, unknown
owners, conflicting identities and unsupported versions. Intersect permissions, take the tightest
limits and accumulate required checks. Reject attempted widening. Missing permission grants nothing.
A worktree cannot authorize its own changes.

Use isolated YAML and jsonschema dependencies. Parse bounded, data-only YAML with duplicate keys
rejected. Validate structure against versioned JSON Schema Draft 2020-12 documents colocated in
`factory/schemas/`. Resolve schema IDs from a bundled allowlist offline and reject unresolved or
external fetches. Then validate cross-file references, policy narrowing, provider capabilities and
budget consistency before effects. Keep real configurations and credential references under operator
control outside tracked source. Use synthetic examples for tests.

## Execution and recovery

Define separate capability contracts for SCM (read immutable revisions and manage proposals), CI
(retrieve check identity, revision and result) and dependency providers (read candidate updates and
provenance). Reference integrations are GitHub, GitHub Actions and Renovate respectively. Normalize
provider identifiers, evidence and retry outcomes at each boundary. Reject missing capabilities
before dispatch. Do not grant providers merge authority.

One controller admits a candidate, reserves work, issues a bounded Change Delivery brief and
delegates through the existing Teams interface. Preserve explicit client selection, authorization,
trace, handoff, verifier and resume semantics. Teams must run without Factory. Stop on missing
authority, ambiguous effects, exhausted limits or failed verification. Return a reviewed proposal to
a human for merge.

Propose local SQLite for a single host. Persist operation identity, revision, phase, reservation,
attempt, external IDs and evidence digests. Keep existing filesystem evidence separately protected.
Commit intent before external calls. On restart reconcile pending intents against provider state and
verified evidence before advancing or releasing reservations. Block uncertain outcomes for review.
Database transactions cannot make remote operations atomic. Keep state, secrets and evidence outside
source, candidate workspaces and archives. Storage location, retention, recovery and access policy
need approval. See [authorization and evidence](003-authority.md).
