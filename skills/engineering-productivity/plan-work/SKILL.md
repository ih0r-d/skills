---
name: plan-work
description: Plan implementation or decompose an approved engineering objective into verifiable work items. Use for sequencing a scoped change, delivery slices, backlog dependencies, migration, and verification planning.
---

# Plan Work

## Workflow

1. Identify the approved outcome, scope, constraints, and acceptance criteria. Reuse existing
   requirements, design decisions and existing plans. Inspect relevant callers, contracts, tests,
   and configuration when available. Surface only consequential unknowns and conflicts.
2. For a scoped implementation plan, identify the smallest viable change, affected boundaries, and
   dependencies. Size slices by outcome and choose verification depth by uncertainty,
   reversibility, and affected callers or data. Revisit only the affected slice when new evidence
   changes those factors. Name files only where evidence supports them.
3. For work decomposition, split the objective into cohesive deliverables, each with scope,
   prerequisites, acceptance criteria, and its own verification. Reuse an existing foundation. When
   one is missing, plan a runnable foundation in the intended product location and build on it
   through usable increments. Add a feasibility gate only for an explicit material uncertainty and
   link it to the decision or increment it affects.
4. Order the work by dependency, compatibility, and rollout needs. Identify parallelizable work,
   integration checkpoints, baseline and incremental checks, and recovery steps where relevant.
5. Check that each prerequisite ID exists, precedes its dependent, and matches any ticket, prose,
   and graph representations. Check for cycles and verify that each criterion or gate belongs to the
   increment it governs. Review changed artifacts and links and identify blocked prerequisites.

Map each planned outcome and verification step to the governing criterion or contract. Reuse
existing identifiers. Treat unresolved decisions as prerequisites only for the outcomes they
block, and check shared contracts as well as files before proposing parallel work.

## Optional local tickets

When the user authorizes local ticket files from an approved specification or plan, use the
[decomposition checklist](references/decomposition-checklist.md) and
[ticket template](assets/ticket-template.md). Reuse the user-selected or existing project workspace.
If neither exists, use the optional default `.engineering/tasks/<task-id>/` in the consuming
repository. Use a stable task ID and preserve existing ticket IDs, scope, and decisions. If a
workspace is unnecessary, return the requested plan directly.

## Reference selection

- Use the [planning checklist](references/planning-checklist.md) for risky sequences, compatibility,
  migrations, or recovery decisions.
- Use the [decomposition checklist](references/decomposition-checklist.md) when slicing a backlog,
  allocating acceptance criteria, resolving dependency order, or weighing delegation.

## Boundaries and result

Planning by itself provides no authorization to edit source, stage, install, or create tickets.
Authorization to create local tickets does not authorize creating, closing, updating, or syncing
remote issues. Avoid speculative abstractions and unrelated cleanup. Return the requested sequence
or work items with outcomes, scope, dependencies, verification, and unresolved blockers.
