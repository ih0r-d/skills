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

## Verify the execution path

1. Expand includes, conditions and matrix jobs for each relevant event. Draw separate edges for
   waiting on a result and downloading an output. Check every required shard reaches the final
   status. Parallelize independent work only after checking shared writes and runner capacity.
2. Trace a clean run and a denied input through the final gate. Require explicit success for
   applicable checks, including policy evaluation against the candidate and approved rule set.
   Exercise missing reports, tolerated failures, cancellation and skipped jobs. A successful
   collector cannot replace a missing decision. Verify any exception's owner, scope and expiry.
3. Treat caches as disposable. Check cold and warm paths produce equivalent verified outputs.
   Partition by trust, platform, toolchain and locked inputs. Inspect fallback keys and shared
   runner directories for untrusted writers. Exclude secrets, state and privileged job outputs.
4. Follow the immutable output from the trusted producer attempt through testing and approval
   to each target. Verify its digest against protected evidence before use. Rebuilding requires
   new evidence. Check who can change gate definitions, bypass protection or rerun with secrets.
   Limit each job's credentials to its task and lifetime, including nested jobs. Inspect logs,
   diagnostic uploads and cleanup for exposure without displaying secret values.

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
