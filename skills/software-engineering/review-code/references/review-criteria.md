# Code review criteria

Use these criteria for issues within the requested review scope. Start from the diff and inspect
enough surrounding code to establish impact.

| Concern                  | Evidence to check                                                                                                                                                                                                                                                                                        |
| ------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Specification compliance | Trace changed paths to the governing requirements and acceptance criteria. Compare intended and actual results at the normal entrypoints, including negative cases and compatibility commitments. If the contract is ambiguous or unavailable, identify the missing evidence and qualify the conclusion. |
| Coding standards         | Read the applicable repository instructions, style guides, and configured checks. Tie a standards finding to a rule that applies to the changed code. Consider analyzer scope and verify its signals before inferring a defect.                                                                          |
| Code smells              | Investigate duplicated policy, hidden side effects, unrelated responsibilities, excessive indirection, and control flow that makes invariants hard to follow. Identify a reachable error or concrete change cost before raising a finding.                                                               |
| Correctness              | Check representative and boundary inputs, error paths, lifecycle and state, and the behavior callers depend on. Check retries, concurrency, partial failure, or existing data when the change reaches those boundaries.                                                                                  |
| Maintainability          | Trace who will need to change the code and what they must keep synchronized. Assess interfaces, testability, cohesion, and compatibility. Prefer the smallest correction that addresses the demonstrated cost.                                                                                           |

Prioritize behavioral regressions and required project gates. Keep uncertain risks and preferences
distinct from supported findings. Report a triggering input or condition, the affected caller, the
consequence, and what evidence would confirm the proposed correction.

## Trace a boundary result

For the approved AM-1 minutes filter, link the criterion in `minutes-spec.md` to
`total_active_minutes(..., minimum_minutes=5)`. A candidate using strict greater-than returns
7 for active values 4, 5 and 7, while AM-1 requires 12. Cite the comparison in the candidate and
record the equality probe as failed if observed, or as a source finding pending that probe.
A green suite for the omitted-threshold behavior supports that compatibility case only. Record
any untested criterion or subcase as an evidence gap. Use one inline line for a simple criterion
or the project's existing record for multiple results.

When asked for independent acceptance, use the governing criteria and exact revision or diff.
Check the public boundary directly when an authorized probe is available. Otherwise distinguish
source findings from observed behavior and leave any criterion that still requires evidence open.

## Assess added structure

For a single consumer with an existing helper that already enforces the contract, reuse the helper.
A registry, dependency or configuration flag earns its upkeep through a current consumer need,
shared invariant, ownership boundary or measured constraint. Name concrete costs such as an extra
runtime state, another dependency to maintain, or an additional file every caller must coordinate.
A small shared selector can make two callers follow one invariant. A shorter path that drops
validation or weakens failure handling, compatibility, accessibility or security fails the same
acceptance checks.
