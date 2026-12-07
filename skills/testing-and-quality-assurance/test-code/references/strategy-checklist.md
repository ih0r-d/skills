# Test Strategy Checklist

## Risk-to-test mapping

| Risk                         | Candidate verification                                    |
| ---------------------------- | --------------------------------------------------------- |
| Pure business rule           | Unit tests for boundaries and invariants.                 |
| Serialization or persistence | Integration tests against representative implementations. |
| Consumer contract            | Contract tests and compatibility checks.                  |
| Critical user journey        | Targeted end-to-end verification.                         |
| Capacity or recovery         | Controlled workload or failure experiments.               |

## Coverage and gates

- Record the requirement, scenario, expected outcome, test level, and evidence needed.
- Include negative inputs, permissions, concurrency, and recovery when relevant.
- Treat line coverage as an indicator, not proof of correctness; examine branches and missing
  assertions.
- Separate fast deterministic checks from slower environment-dependent checks.
- Define pass criteria, ownership, prerequisites, and handling of flaky tests; do not silently waive
  failures.
- Identify residual risks and explicitly deferred scenarios.

## Test-first selection

- A boundary defect in a report consumed by other callers warrants a focused regression before
  correction when authorized. Run the existing compatibility baseline, demonstrate the wrong
  boundary result, then rerun the regression and a preserved caller behavior after the fix.
- A localized text change can reuse existing command smoke checks for the changed text and
  preserved machine output. Add coverage when the available checks leave a concrete risk.
- If the minimum useful check needs an unavailable runtime or device, record the prerequisite
  and mark the check blocked. A source inspection can support a separate claim.
