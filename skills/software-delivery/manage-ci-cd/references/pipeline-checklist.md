# Pipeline Checklist

| Concern      | Check                                                                             |
| ------------ | --------------------------------------------------------------------------------- |
| Triggers     | Branch and path filters, fork trust, event payloads, required checks.             |
| Dependencies | Explicit job prerequisites, failure propagation, conditional execution.           |
| Permissions  | Least privilege, trusted inputs, secret availability, pinned third-party actions. |
| Cache        | Include tool and dependency identity; do not treat cache hits as verification.    |
| Artifacts    | Tie build outputs and checks to the same revision and artifact identity.          |
| Concurrency  | Cancel only superseded work when safe; protect release and deployment jobs.       |
| Performance  | Measure critical path and queue time before optimizing.                           |

## Gotchas

- A path filter can leave a required check pending; verify provider behavior before changing
  triggers.
- A passing local linter does not establish hosted execution success.
- Trace where untrusted code and data cross a privileged boundary. Verify provider-specific
  protections at the event, input, runner and artifact handoff.

## Documentation as Code gates

1. Map each required check to its inputs and triggering events. Include source schemas, examples,
   templates, generator configuration and shared build files outside the docs directory. Trace a
   docs-only change, an indirect input change and an unrelated change through the required status.
2. Use project-native checks with the pinned toolchain in a disposable checkout. Inspect plugins,
   includes, hooks and executable snippets before running anything. Keep untrusted builds isolated
   from credentials and publication. Separate offline links and fragments from external URL checks
   with distinct network authorization and failure handling.
3. Verify applicable formatting, diagrams, snippets and site build. Regenerate into clean output
   and compare the complete expected file set, including additions, deletions and changed content.
   Report drift against its source. Keep content fixes and generator repair outside gate review.
4. Confirm a clean build passes and a broken fragment or stale output fails the required job.
   Trace exit codes through wrappers and aggregation. Distinguish an intentional exclusion from a
   missing, skipped or tolerated required check. Keep publication separately authorized.
