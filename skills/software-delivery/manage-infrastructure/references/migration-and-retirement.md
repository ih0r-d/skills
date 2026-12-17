# Migration and retirement

Map old address, physical ID, new address and writer for every affected instance. Include
downstream references, stored data and the rollback boundary.

| Transition | Evidence needed before recommending it |
| --- | --- |
| Rename or move | Same underlying identity, complete address mapping and a current preview with no unexplained creation or destruction. |
| Adopt an existing resource | Unambiguous external ID, no competing binding, agreed ownership transfer and configuration matching effective settings. Separate adoption from subsequent changes. |
| Replace or migrate | Coexistence capacity, dependency order, protected recovery point, tested restore, synchronization and consistency checks, cutover criteria and old-resource retention window. |
| Retire | Consumer inventory, detached dependencies, data holds and retention decisions, final backup obligations, residual credentials, storage and billing ownership. |

Plan checkpoints before redirecting consumers and before irreversible cleanup. State when the
old resource can safely resume service and when new writes require forward reconciliation.
After an interrupted cutover, identify the active writer and latest consistent data before
proposing recovery. Reversing a configuration diff cannot recover deleted data.

Treat removal from management and destruction as different outcomes. Require evidence of
continued ownership for retained objects. Verify service health and residual inventory against
the intended outcome. A cleared checklist never grants permission to delete.
