# Implementation Planning Checklist

| Stage        | Evidence                                                 |
| ------------ | -------------------------------------------------------- |
| Baseline     | Current behavior, relevant tests, supported environment. |
| Change       | Affected entrypoints, contracts, data, configuration.    |
| Sequence     | Dependencies, compatibility windows, reversible steps.   |
| Verification | Focused checks mapped to acceptance criteria.            |
| Recovery     | Stop conditions and safe recovery for risky changes.     |

## Gotchas

- A database migration and application rollback may have different recovery paths.
- A passing baseline does not prove coverage of the changed contract.
- Avoid planning new infrastructure when a localized change meets requirements.
- Separate unknown implementation details from confirmed repository evidence.

## Choosing depth

For an approved CLI text-label change with a known entrypoint and an easy rollback, state the
observable output and check the unchanged machine-readable output. Work from the request when
it is sufficient. A pending proposal about a future format does not block that change.

Changing the same command's default output format can break scripts even in a one-line patch.
Trace the command's default through the wrapper that parses text to the scheduled job that
reads the wrapper's exit status. In the plan, record the intended default change, preserved
explicit formats, and the wrapper's need to request text explicitly. Check both the new default
and the job-facing exit status. Follow relevant configuration, generated interfaces and automation
along the path, and name any material uncertainty about callers beyond the available evidence.

A new CLI capability can instead be split into a runnable help and command baseline, then the
first usable operation with its success and failure checks. If inputs turn out to exceed memory,
adjust the operation's design and workload check while retaining the approved command syntax
and runnable baseline.
