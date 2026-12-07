---
name: write-spec
description: Draft, review, or update a software specification. Use for durable requirements documents, observable acceptance criteria, traceability, and specification changes with recorded decision status.
---

# Write a Specification

## Workflow

1. Identify the requested document, its audience, and whether to draft, review, or update it.
   Inspect the project format, existing specification, authoritative requirements, interfaces, and
   relevant tests. Reuse confirmed product context and decision history. Ask only about gaps that
   materially affect normative behavior, scope, or acceptance. Scale detail to the affected
   contracts and the cost of an incorrect decision.
2. Define the scope, actors, normative requirements, dependencies, exclusions, and constraints. Use
   the project's requirement identifiers and conventions. Follow explicit technology requirements
   and distinguish them from possible implementations.
3. Tie each requirement to observable acceptance criteria. Cover relevant normal, boundary, failure,
   compatibility, and migration behavior. Specify workload and measurement conditions for quality
   targets. Keep unresolved decisions, proposed rules, and approved requirements distinct.
4. Trace each affected decision through normative prose, acceptance criteria, examples, and relevant
   contracts and ADRs. Search for obsolete wording as well as requirement IDs. Flag contradictions
   with their exact locations and approval status.
5. For authorized document updates, revise all affected normative clauses and criteria within scope.
   Preserve unrelated requirements, stable identifiers and decision history. Check the diff, changed
   links and anchors, and Markdown structure. Report any conflicting material outside scope and
   decisions that are still open.

Reuse the governing requirement identifiers and links when they exist. For each changed criterion,
describe the result someone can observe. Use project conventions for traceability and avoid adding a
separate formal artifact for a small change unless requested.

If the user authorizes a workspace specification, reuse its existing document and governing
requirement links or write spec.md in the chosen workspace. Record approval status and preserve
approved requirements.

## Boundaries

Return drafts and review findings in the response unless the user authorizes document edits.
Preserve related source, tests, and configuration. A specification does not authorize
implementation, architecture selection, or publication. Use requirements clarification when the
primary deliverable is resolving stakeholder uncertainty.

## Expected Output

Provide the requested specification, scoped update, or evidence-backed review. Include traceable
criteria, decision status, and remaining verification gaps.
