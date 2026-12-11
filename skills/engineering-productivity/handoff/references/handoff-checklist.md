# Handoff checks for incomplete work

- Compare the checked-out revision and tree state with the intended handoff source. Distinguish a
  local commit, a merged change, and a hosted check result using evidence for each.
- For interrupted operations, record which effects occurred and what is safe to resume. Preserve
  local changes and partial state while confirming the recovery path.
- Compare each reusable result with its relevant code, test, configuration and environment inputs.
  Keep historical results with their original scope and inputs.
- Treat offline fixture verification and observed agent behavior as separate evidence. Link relevant
  non-sensitive records and summarize the result.

For a handoff across sessions, start from the same project entrypoint and task reference the
recipient receives. For example, follow the project guide to the active plan, then the ready ticket
to its approved scope, criterion and completion check. Check whether the recorded revision and
inputs still support the prerequisite evidence. If a ticket link is broken, look for the current
governing source linked from the plan. If authority is missing or conflicts, pause affected work and
name the decision needed. A self-contained task can provide the same information in its own record.
