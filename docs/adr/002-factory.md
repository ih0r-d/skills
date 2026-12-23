# ADR 002 — Configuration-driven maintenance

**Accepted in part** — Phase B implements [configuration and policy](../factory.md).
Phase C adds structural schemas. Storage and execution remain future work.

## Ownership and configuration

Use `src/toolkit/factory/configuration.py` for the immutable hierarchy and trusted local loader,
and `policy.py` for field-specific restrictions. Keep Factory independent of release, evaluation
and maintenance commands. Reuse Change Delivery role IDs and native Teams capability names.

| Trusted input  | Owner                         | Permitted decisions                                                      |
| -------------- | ----------------------------- | ------------------------------------------------------------------------ |
| `factory.yaml` | Operator                      | Trust roots, allowed providers, global limits and capabilities           |
| `team.yaml`    | Team administrator            | Select allowed projects and narrower capabilities, budgets and checks    |
| `project.yaml` | Authorized project maintainer | Bind repository identity and restrict eligible updates, paths and checks |

Require `schema_version: 1` in each. Resolve explicit, trusted references and reject cycles, unknown
owners, conflicting identities and unsupported versions. Intersect permissions, take the tightest
limits and accumulate required checks. Reject attempted widening. Missing permission grants nothing.
A worktree cannot authorize its own changes.

Compose bounded YAML with PyYAML before applying Draft 2020-12 with `jsonschema`.
Keep hand-authored contracts in `src/toolkit/factory/schemas/v1/` beside `schema.py`.
Relative references into shared definitions support local editor use. Runtime accepts only
known resources and rewrites approved pointers to document fragments before validation.
File-local editor hints carry no authority. Keep filesystem trust, contract compatibility,
provider membership and inherited restrictions in Python. Test vocabulary and field agreement
against the immutable models and Teams constants. Keep real configurations and credential
references under operator control outside tracked source. Use synthetic examples for tests.

## Execution and recovery

The proposed Maintenance Controller belongs in `controller.py`, with durable coordination in
`storage.py`. Add a registry only for concrete lookup needs and group provider modules as they grow.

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

Phase F will use local SQLite through standard-library `sqlite3` without an ORM on a single host.
Persist operation identity, revision, phase, reservation,
attempt, external IDs and evidence digests. Keep existing filesystem evidence separately protected.
Commit intent before external calls. On restart reconcile pending intents against provider state and
verified evidence before advancing or releasing reservations. Block uncertain outcomes for review.
Database transactions cannot make remote operations atomic. Keep state, secrets and evidence outside
source, candidate workspaces and archives. Storage location, retention, recovery and access policy
need approval. See [authorization and evidence](003-authority.md).
