# Infrastructure pipeline review

Trace one revision from event to final status. Record each job's actual inputs, runner, identity,
target, dependencies, artifacts and failure path. Use sanitized configuration and existing run
evidence. Mark missing hosted checks as unverified. Select CI provider guidance from the active
workflow independently of the cloud target.

## Separate validation, planning and execution

- Keep untrusted changes on isolated workers without deployment credentials, token issuance,
  state access or writes to caches consumed by privileged jobs. Inspect wrappers, plugins,
  dependency sources and test setup for external effects. Require formatting, configuration
  validation and applicable tests. A skipped or failed prerequisite must block dependent work.
- For [Terraform validation](https://developer.hashicorp.com/terraform/cli/commands/validate),
  check the root module and pinned versions. Initialization with `-backend=false` skips backend
  initialization but can still fetch modules and providers. Validation cannot establish a
  target-specific plan. Require trusted inputs and narrowly scoped access for planning, which
  can read state and contact providers.
- Check how wrappers preserve [Terraform plan](https://developer.hashicorp.com/terraform/cli/commands/plan)
  status. With `-detailed-exitcode`, 0 means no diff, 1 means error and 2 means changes.
  Route changes through mandatory policy checks and approval. Reject errors, partial outputs
  and missing policy results. Keep a successful no-change path distinct from a skipped plan.

## Bind approval to the handoff

1. Verify the trusted producer and run attempt, source revision, root, tool and dependency
   versions, input fingerprints, environment, account, backend key, workspace and state baseline.
   Bind the reviewed summary and policy results to the exact saved plan digest in a protected
   record. Restrict artifact readers, retention and logs because plans can contain secrets.
2. Trace each consumer to that producer. Verify the downloaded bytes against the protected digest.
   Reject mutable latest artifacts, cache substitutes and checksums supplied solely by an
   untrusted producer. Require an authorized approver for the target and check separation of
   duties, expiry, bypass rights and the specific candidate covered by the decision.
3. After queueing, recheck identity, target, digest, plan freshness, state and approval before
   execution. Stop on missing evidence. Invalidate stale or changed candidates and require fresh
   review of replacement plans. With [Terraform apply](https://developer.hashicorp.com/terraform/cli/commands/apply),
   passing a saved plan counts as approval without prompting. Enforce the gate before that step.
   Applying without the saved file creates a new plan and breaks the reviewed handoff.

## Isolate environments and credentials

Separate state, artifact namespaces, runner access and identities by environment. Derive the
destination from protected configuration. Check that manual inputs, branch names and reruns
cannot redirect production authority. Limit OIDC token requests to trusted jobs that need them.
Trace issuer, audience, subject and permitted refs or environments through token exchange to
short-lived credentials. Separate planning permissions from write access on the gated apply job.

For Terraform, resolve the effective backend location and workspace for each root after
overrides. Compare the actual state objects and the read, write and lock permissions of each
job. Distinct workspace names alone cannot restrict a shared credential. Check that a lower
environment cannot read production snapshots, change locks or substitute a plan. Promote
reviewed configuration across environments and generate a separate plan against each target.
After apply, require evidence of the expected infrastructure outputs for that target before
releasing dependent jobs. Keep sensitive outputs out of general artifacts.

For Azure, match the tenant, subscription, resource scope and backend to the intended identity.
Check the subject-based [Entra federation](https://learn.microsoft.com/en-us/entra/workload-id/workload-identity-federation)
claims exactly, including case. Verify who can run code under that subject. In Azure Pipelines,
inspect service connection permissions and [resource checks](https://learn.microsoft.com/en-us/azure/devops/pipelines/process/approvals?view=azure-devops)
outside YAML. Confirm the changing stage actually consumes the protected resource. An environment
approval alone may leave the plan digest unverified.

## Serialize changes and handle interruptions

- Serialize writers across workflows sharing a target or state key. Branch-only queues can race.
  Retain backend locking where supported. Cancel superseded validation only when safe. Avoid
  interrupting active writes and check whether a queued candidate became stale.
- Bound retries to known transient, repeatable steps. After timeout, cancellation or partial
  execution, stop automatic replay and block competing writers. Preserve sanitized run, plan and
  lock identifiers. Establish whether execution is still active, which effects completed and
  whether state was recorded. Refer uncertain resource effects to infrastructure review before
  resuming. Never infer rollback, force unlock or reuse an approval for a replacement plan.
- Check success, failure and cancellation paths for credential expiry, temporary file cleanup
  and restricted evidence retention. Preserve the original failure through cleanup and final
  status reporting. Keep downstream delivery blocked when completion is uncertain.
