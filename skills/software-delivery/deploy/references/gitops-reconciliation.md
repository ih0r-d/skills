# GitOps reconciliation

Use the active controller configuration and supplied observations. A Git repository, Helm chart
or overlay alone does not establish a reconciliation workflow. Identify the controller, version,
parent configuration and target environment, including cluster and namespace where applicable.
Use the generic checks when the controller is unknown. Flag any conclusions that depend on its
specific behavior.

## Trace a promotion

1. Establish the authorized source and path for this environment. Resolve moving references to
   immutable revisions for every source. Record chart versions, values, overlays, substitutions
   and the rendered inventory. Match the approved artifact digest across environments and review
   target-specific differences. A source merge may start deployment automatically.
2. Trace the controller's fetched revision, attempted operation, last successful application and
   live workload digest separately. Correlate timestamps, observed generation, conditions and
   events with the candidate. An old successful run or a fresh comparison against a stale source
   cannot establish convergence. Report missing or contradictory evidence.
3. Check reconciliation settings, suspension, dependencies, ordering and hook results. Identify
   objects changed before failure. Inspect effective differences, including ignored fields. A
   synchronized comparison can omit drift and does not prove resource health.
4. Verify readiness and traffic reaching the intended digest. Compare errors and representative
   user outcomes with agreed thresholds over the observation window. Healthy old workloads cannot
   validate a new revision. Hold further promotion on failed or unknown gates. Report the last
   confirmed stage and evidence needed to proceed.

## Determine who owns drift and deletion

- Compare rendered intent, tracked inventory and observed objects by target, kind, namespace and
  name. Trace writes per field through ownership records and events. Distinguish delegated changes
  such as autoscaling from conflicting writes by another controller, infrastructure tool or
  operator. Identify the authoritative writer before proposing any correction or ignore rule.
- When infrastructure provisions the target, verify the controller consumes outputs from the
  approved environment. Separate ownership of the target, controller configuration and workload
  fields. If two writers claim a field, hold promotion until the owners agree on a handoff.
  Compare both pending changes before relinquishing control and verify the next reconciliation
  preserves the intended value without recreating or deleting the object.
- Review removed, renamed and moved objects against effective pruning and retention settings.
  Check shared consumers, cascading deletion, persistent data and ownership transfers. Treat an
  unexpectedly empty render as a stop condition. Report candidate deletions separately from
  observed deletions. Require explicit scope and recovery evidence before destructive actions.
- For emergency edits, record the incident owner, live delta, reason, scope and expiry. Identify
  which writers can revert the fix and whether any operation is in flight. Plan only an authorized,
  bounded pause. Reconcile the approved fix into the source or explicitly retire the exception.
  Review the full pending diff, including accumulated changes and pruning, before resumption.
  Verify convergence and removal of temporary overrides afterward.

## Choose recovery

Check committed migration effects, external writes and hook repeatability before retrying.
Compare the previous release's schema, configuration and dependency requirements with current
state. If compatible, propose restoring reviewed desired inputs and verify the resulting revision
and traffic through the same gates. A source revert cannot undo data changes. If incompatible,
hold promotion and prefer a tested forward correction compatible with current data. Escalate
unknown side effects before selecting a recovery action. A live-only rollback can be overwritten
by the next reconciliation.

## Controller-specific evidence

Use only the example matching the installed controller and version.

- **Argo CD.** Compare the Application's desired sources, sync comparison, operation result and
  history with resource health. Check [automatic sync](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/),
  `selfHeal` and `prune` separately. Self-healing can reverse live edits. Automated sync alone
  does not enable automatic pruning. For ApplicationSet-managed children, inspect the generating
  policy before relying on a child override. Argo CD's rollback operation is unavailable while
  automated sync is enabled. Evaluate a reviewed source correction instead.
- **Flux.** For a [Kustomization](https://fluxcd.io/flux/components/kustomize/kustomizations/),
  compare the referenced source artifact with `status.lastAttemptedRevision` and
  `status.lastAppliedRevision`. Inspect current Ready conditions, `dependsOn`, health checks and
  inventory. With `spec.suspend: true`, new revisions and drift correction pause for that
  Kustomization. Check `spec.prune` for removed objects and `spec.deletionPolicy` separately
  when assessing deletion of the Kustomization itself.
