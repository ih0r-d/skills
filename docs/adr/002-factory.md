# ADR 002 — Configuration-driven maintenance

**Accepted** — Keep trusted [configuration and execution](../factory.md) separate from the
candidate. Teams owns coordination, attempt reservations, usage, recovery and independent review.
Factory binds the effective policy to one GitHub revision and checks actual workflow content and CI.
Reuse the existing GitHub REST transport for reads. Keep merge and publication outside Factory.

| Trusted input  | Owner                         | Permitted decisions                                                      |
| -------------- | ----------------------------- | ------------------------------------------------------------------------ |
| `factory.yaml` | Operator                      | Trust roots, allowed providers, global limits and capabilities           |
| `team.yaml`    | Team administrator            | Select allowed projects and narrower capabilities, budgets and checks    |
| `project.yaml` | Authorized project maintainer | Bind repository identity and restrict eligible updates, paths and checks |

Require `schema_version: 1` in each. Resolve explicit, trusted references and reject cycles, unknown
owners, conflicting identities and unsupported versions. Intersect permissions, take the tightest
limits and accumulate required checks. Reject attempted widening. Missing permission grants nothing.
A worktree cannot authorize its own changes.

For local engineering tasks the CLI binds each request to a Git worktree and uses Teams for
agent calls and handoff validation. A private assignment directory adds the request, decisions,
status, base manifest and independent check evidence. A single writer needs no reviewer call
when the operator supplies independent acceptance checks. An optional verifier adds a separate
session and confirmation gate. The controller owns both paths without an agent planner.

The operator supplies a stable private location and selects the isolation policy. Factory probes
the platform sandbox before execution. Automatic runs use this evidence and the session checks
to confirm a passing review. Manual runs require explicit lead decisions. See
[isolation and authority](003-authority.md).
Standalone Teams clients remain independent of Factory.
