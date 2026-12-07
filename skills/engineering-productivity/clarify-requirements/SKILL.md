---
name: clarify-requirements
description: Clarify stakeholder needs, business rules, constraints, and acceptance criteria. Use for ambiguous scope, conflicting requirements, and decisions that block agreement on expected behavior.
---

# Clarify Requirements

## Workflow

1. Identify the intended outcome, affected stakeholders, authoritative sources, and decision owners.
   Start with confirmed decisions in the current brief, requirements, specifications, and ADRs.
   Inspect only affected contracts and workflows.
2. Describe actors, in-scope and excluded behavior, rules, dependencies, and quality attributes.
   Distinguish confirmed requirements, proposals, assumptions, and open decisions. Honor explicit
   technology constraints and distinguish them from candidate solutions. Capture product surfaces,
   target platforms, user groups, primary flows, interface and accessibility needs, and engineering
   constraints where they affect design or acceptance.
3. Look for contradictions, missing failure behavior, and disagreements about compatibility or
   priority. Ask focused questions where an answer materially changes the outcome. Reuse resolved
   answers unless new evidence changes their impact. Resolve only the affected decision when
   uncertainty, reversibility, or caller impact changes. Name its owner and what it blocks.
4. State observable acceptance criteria for agreed behavior, including relevant boundaries and
   negative cases. Record measurement conditions for quality targets and flag conditions that remain
   unknown.
5. Check that criteria trace to actual requirements and that proposed answers are clearly marked.
   Return confirmed scope, criteria, assumptions, exclusions, and blocking decisions.

Use the [requirements checklist](references/requirements-checklist.md) when requirements conflict,
failure behavior is unclear, or criteria need a traceability check.

For a small change, record agreed behavior in the requested result. Keep proposed answers separate
from approved criteria and preserve any existing requirement identifiers.

When authorized to record requirements, use the existing requirements or specification artifact.
Capture decisions, their owners, constraints, unresolved questions, and acceptance criteria there.
Link existing authoritative material and create a new artifact only when the work needs one.

## Boundaries

Keep elicitation and analysis read-only. Preserve uncertainty and approval status. A durable
specification, architecture decision, work plan, or implementation change has its own workflow and
authorization.
