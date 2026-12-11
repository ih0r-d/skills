---
name: handoff
description: Prepare or review engineering handoffs using verified repository state, completed work, decisions, checks, risks, and next actions. Use for transferring ownership or resuming interrupted technical work.
---

# Handoff

## Workflow

1. Identify the recipient and approved scope. For a fresh or interrupted session, read the latest
   relevant handoff, plan or ticket plus the changed artifacts. Compare recorded revisions and
   working-tree evidence with current state, including incomplete or unrelated changes.
2. Summarize completed work and decisions with evidence. Point to the current governing
   requirements, constraints and affected contracts.
3. Record the command, expected and actual exit or observable outcome, environment, and evidence
   location. Distinguish passed, failed, blocked and unexecuted checks. Reuse evidence when the
   relevant inputs still match. Rerun a stale check only when its execution and side effects are
   authorized. Otherwise record the evidence gap. In review-only work, use read-only checks.
   Load detailed guidance for incomplete or risky work.
4. Identify unfinished work, blockers, prerequisites, and a safe next action. Preserve unrelated
   changes and highlight partial operations.
5. Check that the recipient can locate governing inputs, scope and the completion check from the
   project entrypoint and ordinary task reference. When authorized to continue, start with the
   next eligible action and keep blocked work and unrelated files intact.

For work with local tickets, record completed and blocked ticket IDs, verification evidence and the
next actionable owner or step. Read an existing workspace first and update its handoff artifact only
when authorized.

## Reference Selection

| Reference                                            | Load when                                            |
| ---------------------------------------------------- | ---------------------------------------------------- |
| [Detailed guidance](references/handoff-checklist.md) | Recovery from incomplete work, stale results, or missing evidence needs a closer check. |

When a new handoff is useful, use [the compact handoff template](assets/handoff-template.md) and
include only relevant evidence. Reuse current artifacts when they already support resumption.

## Constraints

- Do not invent completion, test outcomes, approvals, or commit hashes.
- Do not disclose credentials, private logs, or sensitive data.
- Do not commit, push, deploy, or modify implementation merely to prepare a handoff.
- Avoid copying full logs or unrelated history; cite relevant evidence and summarize.

## Expected Output

Return current state, completed changes, decisions, verification, remaining risks, blockers, and
next actions.
