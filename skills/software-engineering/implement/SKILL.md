---
name: implement
description: Implement an approved feature or intentional change to software behavior. Use for scoped source changes against requirements, acceptance criteria, and existing caller contracts.
---

# Implement

## Workflow

1. Confirm edit authorization, the requested behavior, and the affected public entrypoints. Trace
   acceptance criteria to the authoritative specification or user requirements and identify existing
   contracts that must remain compatible.
2. Inspect the relevant source, manifests, dependencies, and configuration to identify the language,
   framework, and supported versions. Follow explicit user technology requirements first. If
   evidence is insufficient or no matching reference exists, follow the generic steps and project
   conventions.
3. Load only references whose technology and stated concern match the change. Inspect relevant
   callers, tests, generated inputs, and runtime constraints before choosing an approach.
   For consequential changes, trace direct and indirect consumers through affected components,
   dependencies, configuration and automation to a consumer-level check.
4. Resolve material gaps or conflicts before dependent edits. Establish or reuse the relevant
   baseline and choose the smallest change that meets the acceptance criteria. If a new product
   lacks a runnable foundation, use `bootstrap-project` when available and in scope. Consider
   `prototype` only for a material unknown that existing evidence or ordinary checks cannot resolve.
5. Implement through the normal entrypoints in small, verifiable steps. Reuse existing contracts,
   idioms and platform capabilities before adding abstraction, dependencies, or configuration.
   Account for applicable failure paths, existing data, and compatibility.
   When test edits are authorized and a consequential failure can be reproduced cheaply, capture
   an intended failing check before correction. Keep dependency, build, and unrelated changes
   outside the edit scope unless authorized.
6. Inspect the diff and verify each increment against its criteria and preserved contracts. Run
   existing targeted checks on supported versions and expand coverage as required by project policy
   and risk. For changed text, check structure, line breaks, and links where applicable. Interpret
   exit codes against the expected behavior and distinguish regressions, baseline failures, and
   missing evidence.

For consequential acceptance, use a focused behavioral probe independent of the completion claim,
or an authorized fresh read-only reviewer, including a human reviewer. Supply the governing
criteria, exact revision or diff, and observable evidence. Keep acceptance open if required
evidence is missing. On failure, give the authorized owner the criterion, evidence and correction
scope, then recheck it and affected preserved behavior. Set a stop condition before retrying,
proportionate to risk and available evidence. Escalate a repeated failure without new evidence,
unresolved requirements, scope expansion, or a blocked required check with the open criterion,
attempts, and decision needed.

Work directly from approved criteria and relevant architecture decisions when they exist. For small
changes, verify the agreed behavior directly without creating a separate specification, design, or
plan.

On resumption, check the current revision and working tree against the relevant plan, ticket, or
handoff. Reuse completed work and evidence that still applies. For each selected ticket, confirm its
parent, authorized scope, criteria, prerequisites and affected boundaries. Resolve missing or cyclic
prerequisites before affected edits. Continue eligible independent work within scope and sequence
shared writes or contract changes. Recheck invalidated evidence and update existing records only
when authorized.

Use an available complementary skill only for a distinct unresolved need. For example, use
`test-code` for a test-design gap or `review-security` for an authorized security assessment. Apply
the useful guidance within the increment and reuse checks whose inputs remain valid. Continue
through approved increments without separate prompts for routine steps. Honor stop requests and
scope, tool, or approval boundaries. Reopen completed work when new evidence changes its result.

## Reference selection

| Reference                                                            | Load when                                                                                |
| -------------------------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| [Java type contracts](references/java/type-contracts.md)             | Changing equality, hashing, ordering, records, sealed types, or generics.                |
| [Java concurrency](references/java/concurrency.md)                   | Changing shared-state invariants, synchronization, executors, or cancellation.           |
| [Spring transactions](references/spring-boot/spring-transactions.md) | Changing an advised Spring transaction boundary or rollback behavior.                    |
| [Quarkus](references/quarkus/quarkus.md)                             | Changing evidenced Quarkus configuration, CDI wiring, REST dispatch, or native behavior. |
| [Python typing](references/python/typing.md)                         | Changing generic APIs, protocols, narrowing, or overloaded signatures.                   |
| [Asyncio](references/python/asyncio.md)                              | Changing asyncio task ownership, cancellation, timeouts, or event-loop execution.        |
| [FastAPI](references/fastapi/fastapi.md)                             | Changing FastAPI routes, dependencies, validation, or ASGI lifecycle.                    |
| [Pydantic](references/pydantic/pydantic.md)                          | Changing Pydantic validation, settings, or serialization.                                |
| [Shell scripting](references/shell/arguments-and-status.md)          | Changing Bash or POSIX sh argument handling, command status, or cleanup.                 |

## Boundaries and result

Keep proposal, review-only, and diagnosis-only requests read-only. Preserve source, binary, and
behavioral compatibility within the authorized scope, including generated and reflective consumers
where applicable. Inspect command effects before execution. Keep staging, commits, deployment, and
other external effects outside implementation authorization.

Use the defect workflow for restoring expected behavior and the refactoring workflow for structural
changes that preserve behavior.

If the client supports subagents and the task permits delegation, delegate only bounded, independent
work whose benefit justifies coordination. Give each delegate the relevant revision or evidence,
allowed paths and actions, criteria, and expected hand-back. Use separate workspaces for concurrent
writers. Coordinate overlapping edits and keep shared contracts and integration with the primary
agent. When using Change Delivery, consult its optional Git-native team guidance for delegation.
Review contributions against the specification and run integrated checks. Work sequentially if
delegation is unauthorized or safe isolation is unavailable.

Report each affected criterion with its public entrypoint and observed check or evidence gap.
Include preserved contracts, material uncertainty about downstream callers, and unresolved risks.
For consequential deferred debt, record the limitation, reason, impact and revisit trigger in an
authorized existing record or the result.
