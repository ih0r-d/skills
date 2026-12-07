# Handoff checks for incomplete work

- Compare the checked-out revision and tree state with the intended handoff source. Distinguish a
  local commit, a merged change, and a hosted check result using evidence for each.
- For interrupted operations, record which effects occurred and what is safe to resume. Preserve
  local changes and partial state while confirming the recovery path.
- Compare each reusable result with its relevant code, test, configuration and environment inputs.
  Keep historical results with their original scope and inputs.
- Treat offline fixture verification and observed agent behavior as separate evidence. Link relevant
  non-sensitive records and summarize the result.
