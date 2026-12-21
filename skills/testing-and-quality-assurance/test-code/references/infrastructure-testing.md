# Infrastructure testing

Start with the intended contract, target environment, revision and effective inputs. Identify the
renderer, module, policy engine and versions from the active configuration. An HCL file or cloud
name alone cannot establish the runner. Use the narrowest check that can distinguish compliance from
a regression.

## Choose the evidence

- **Configuration.** Check parsing, schema, required fields, dependency references and version
  constraints. Render the relevant defaults and environment overlays in precedence order. Assert the
  final values and target scope. Include an override that would defeat a safe default.
- **Module contract.** Pair minimal valid inputs and boundary values with omitted, invalid and
  conflicting inputs. Assert outputs consumers use, resource identities, counts, dependency wiring
  and required exclusions. Compare proposed actions by address against the expected changes,
  including unaffected resources. Leave unresolved values unverified.
- **Policy.** Evaluate the agreed rule against the same representation the gate consumes. Hold other
  fields constant and assert both a permitted case and a rejected case with the expected rule
  identifier and reason. Check missing or unknown fields against the specified policy. A malformed
  fixture, unrelated rejection or skipped rule cannot prove enforcement.

## Check policy coverage

Bind each assertion to the rule version, rendered input and evaluation time. Include the same
prohibited input inside an approved exception, outside its target and at expiry. Use the specified
time boundary. Verify the exception matched for the intended reason and that rejection resumes.
Check the baseline without any exception first.

Keep an unknown input distinct from a skipped check. For example, if an unresolved field must
produce a deferred decision, assert that result and leave the eventual value open. A runner that
silently drops the case fails coverage. Compare the assertion record with the suite status and
the reported gate outcome separately. For simulated runs, a recorded external attempt violates
local isolation even when no service replied.

For example, if an Azure storage module must reject public network access, assert that its private
configuration passes and an explicitly public override fails the named policy. Check the rendered
storage setting separately. Neither result establishes live endpoint reachability or effective
permissions.

## Bound execution and cleanup

1. Inspect wrappers, setup, hooks, credentials, provider calls, state access and teardown. For
   local-only work use synthetic inputs and audited offline dependencies. Block steps with
   unresolved effects. Record attempted external calls even if intercepted.
2. For separately authorized integration, verify a disposable account or project, identity, region
   and limits. On Azure confirm the test tenant, subscription and dedicated resource group. Isolate
   state, names and data per run. Record initial inventory, ownership and cleanup authority before
   creation.
3. Use bounded readiness checks and observe the actual consumer operation. Repeat with identical
   inputs against the same isolated target to check convergence, then with a fresh target to detect
   leaked dependencies. Explain expected differences such as generated IDs.
4. On interruption, compare the last completed step with remaining objects and pending operations.
   Block a retry while ownership or in-flight work is unresolved.
5. On success, failure or interruption, reconcile inventory and remove only
   confirmed run-owned resources within authorization in reverse dependency order. Verify absence
   independently, including resources outside the primary group. Report leftovers, uncertain
   ownership and the responsible follow-up owner. Never broaden deletion to recover a failed test.

Compare discovered, executed, skipped and asserted cases with the expected matrix. Report
configuration, simulated policy or plan results, observed service behavior and cleanup separately.
Record sanitized diagnostics and evidence gaps. Omit credentials, raw state and full plans.
