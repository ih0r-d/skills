# Configuration and convergence

1. Resolve the selected hosts or resource instances, filters, exclusions and batches. Trace
   effective inputs from defaults through environment overlays and per-target overrides in the
   project's actual precedence order. Check units, null versus omitted values and inherited
   settings. Correct the authoritative source when editing is requested.
2. Compare expected IDs to successful, skipped, failed, unreachable and unexpected targets.
   Check whether a task actually supported the selected simulation mode. A successful subset
   or skipped handler cannot prove fleet coverage.
3. Inspect ordering, dependency readiness, pending restarts and versions on each batch. After
   partial execution, identify which changes already took effect and which actions are safe
   to repeat. Preserve successful work and flag non-repeatable steps for reconciliation.
4. Require matching revisions, effective inputs and target selection for a repeat-run
   comparison. Changed inputs start a new baseline. Even a complete, unchanged run on
   that baseline needs a comparable repeat before claiming convergence. Report partial
   coverage separately and check retirement prerequisites independently.
   Investigate repeated changes such as generated timestamps, unstable ordering, competing
   defaults or repeated restarts. Separate expected rotating values from persistent drift.
   Verify the service contract separately from the change count.
