---
name: review-architecture
description: Audit existing software and infrastructure architecture for risks. Use to trace approved requirements, specifications, and ADRs to deployment topology, environment isolation, component boundaries, data ownership, coupling, scalability, reliability, and operational constraints.
---

# Review Architecture

## Scope

Assess existing architectural structures, decisions, dependencies, and system-wide risks.

| Responsibility                | Workflow            |
| ----------------------------- | ------------------- |
| Assess existing architecture  | Architecture review |
| Design a new system           | System design       |
| Review implementation changes | Code review         |
| Improve code structure        | Refactoring         |

## Workflow

1. Establish the review objective, system boundaries, requirements, and architectural constraints.
2. Use any existing index to locate evidence. Inspect architecture documentation, source,
   dependency graphs, deployment configuration, and integration contracts as the review scope
   requires. For a system-wide review, cover material boundaries and interactions even when
   the index omits them. Recheck stale claims against authoritative sources.
   Follow explicit technology requirements first, then establish platform and framework versions
   from evidence. Use the review checklist and project conventions where guidance is missing.
3. Trace each changed or disputed requirement through the normative specification and acceptance
   criteria, architecture, and active ADRs. Check exact clauses as well as summaries and linked
   decisions. Compare those claims with observable implementation and deployment behavior where
   available. Verify relevant filenames and anchors. Report conflicts without silently resolving
   them.
4. Identify component responsibilities, dependencies, data ownership, and trust boundaries.
5. Load relevant review guidance according to the affected quality attributes.
6. Evaluate relevant architectural risks and identify the minimum evidence needed for unresolved
   assumptions. Distinguish foundation blockers from risks that can be checked in an increment.
   Recommend a feasibility experiment when a material uncertainty cannot be resolved more cheaply.
7. Distinguish confirmed architectural defects from assumptions and improvement opportunities.
8. Prioritize findings by impact, likelihood, and evidence.
9. Recommend proportionate mitigations and practical verification steps.

## Reference Selection

| Reference                                                       | Load when                                                                                     |
| --------------------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| [Architecture review checklist](references/review-checklist.md) | Assessing architectural boundaries, quality attributes, failure scenarios, or technical debt. |

Use [infrastructure review](references/infrastructure-review.md) to assess deployed boundaries,
resource ownership, network paths or shared failure domains. Use sanitized snapshots and local
definitions as evidence. Skip live queries and probes. Leave change previews, state reconciliation
and resource lifecycle review to `manage-infrastructure`, rollout verification to `deploy` and
effective access verdicts to `review-security`.

## Constraints

- Keep architecture assessment read-only. Changes to design documents, code, or infrastructure
  require separate authorization.
- Evaluate architecture against actual requirements rather than architectural preferences.
- Do not treat architectural patterns as universally applicable.
- Do not recommend migrations, additional services, or infrastructure without demonstrated benefits.
- Distinguish documented behavior from verified implementation and runtime behavior.
- Do not invent performance measurements, dependencies, or production incidents.
- Keep implementation changes and architectural redesign outside the review unless explicitly
  authorized.

## Expected Output

Summarize the reviewed architecture, scope, and available evidence.

For each actionable finding, report:

- Severity and exact file and line, section, or requirement ID for each relevant source.
- Affected requirement or quality attribute and supporting evidence, including both sides of a
  conflict.
- Failure scenario or practical impact.
- Recommended mitigation and trade-offs.
- Verification criteria.

Separate confirmed findings, unverified risks, and improvement opportunities.

If no actionable findings are established, report the review limitations.
