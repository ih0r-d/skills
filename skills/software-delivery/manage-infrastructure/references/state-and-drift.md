# State and drift

- Match each supplied snapshot to the configuration root, backend, key, environment and
  workspace or stack. Compare lineage and sequence where available. A newer timestamp from
  another lineage cannot establish continuity. Identify the writer and any active lock.
- For a backend transfer, check the source snapshot identity, protected backup and restore
  evidence, writer exclusion, destination inventory and one-to-one bindings before and after.
  An empty destination is not proof that the resources need creation. Stop on duplicate
  bindings, unresolved locks or concurrent writes. Never recommend a blind force unlock.
- Compare like units and effective defaults at compatible times. A change in intent since the
  last record can explain a pending update. A live difference from that record may indicate
  external mutation, stale data or a delegated field. A plan without a current observation
  leaves drift unresolved.
- For example, a declared count of three and observed five may be valid under a current
  autoscaling policy of two through six. Confirm writer, field, target and validity period.
  Without that evidence, report the discrepancy and request ownership evidence before
  recommending a reset. Avoid suppressing unrelated differences.
- After interruption, reconcile operation receipts, resource IDs, completed and pending
  effects and lock ownership. Preserve evidence of partial success. Compare adopting the
  observed change in configuration with restoring approved intent or retaining a documented
  exception. Specify what a new target-matched observation must show to close each gap.
