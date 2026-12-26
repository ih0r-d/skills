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

The protected Teams trace and its evidence directory are the only execution state. The operator
supplies a stable private location and enforces [isolation and authority](003-authority.md).
Standalone Teams clients remain independent of Factory.
