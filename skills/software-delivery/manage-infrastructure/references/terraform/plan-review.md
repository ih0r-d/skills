# Terraform plan review

Use supplied sanitized plan excerpts and invocation metadata. Confirm the Terraform version,
plan format, root module, backend and key, workspace, provider aliases and versions, input
sources and selected target. Compare the saved plan's identity and generating revision with
the reviewed candidate. For an unsupported JSON format major version, stop interpreting
plan fields and request a supported export. Check whether refresh was disabled or targeting
limited the graph. A speculative preview cannot identify the final approved plan.

- Confirm normal, refresh-only or destroy mode from invocation evidence. A refresh-only
  preview proposes state updates and cannot verify a proposed configuration change.
- Check run status and, where supported, `errored`, `complete` and `applyable`. Failed plans
  may contain partial changes. Incomplete plans cannot establish full convergence. A plan
  marked non-applyable cannot proceed, even if that simply reflects no changes. Report absent
  evidence as unknown. Separate individual address evidence from overall readiness. No flag
  authorizes execution.
- Follow module paths and instance keys in `address` and, where present, `previous_address`.
  Compare the prior binding, intended move and physical ID. Check supported versions before
  relying on a `moved` block. Look for separate deletion and creation entries as well as a
  paired replacement at one address. A resource no-op can still accompany an applyable
  address move because the state binding changes.
- Read `change.actions` in order. Both delete then create and create then delete replace
  the object. Check availability, naming conflicts and overlap capacity. Inspect
  `replace_paths` and action reasons when present. Flag unexplained destructive changes.
- Compare `before`, `after` and `after_unknown`. Unknown IDs cannot confirm continuity.
  Respect sensitivity markers and suppress values. Saved plans and machine-readable output
  may contain sensitive material even when terminal output was masked.
- Keep reported external changes separate from proposed actions. A no-op in the wrong
  workspace or against stale inputs gives no assurance about the intended target.
  Do not initialize, refresh, import, manipulate state or generate a live plan for review.

Sources: [Plan](https://developer.hashicorp.com/terraform/cli/commands/plan),
[JSON format](https://developer.hashicorp.com/terraform/internals/json-format),
[Module refactoring](https://developer.hashicorp.com/terraform/language/modules/develop/refactoring)
