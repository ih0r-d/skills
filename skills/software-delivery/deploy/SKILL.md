---
name: deploy
description: Plan, review, or verify software deployment and rollout procedures. Use for promoting artifacts between environments, GitOps reconciliation, rollout strategies, runtime readiness, migrations, rollback, and deployment verification.
---

# Deploy

## Workflow

1. Identify the target environment, approved artifact identity, deployment mechanism, current
   version, dependencies, and operational constraints.
2. Follow the user's platform requirements first, then inspect deployment manifests, configuration,
   tool versions, and existing rollout evidence. Identify readiness checks, migration compatibility,
   state ownership, and failure signals.
3. Choose the least complex rollout strategy that meets availability and recovery requirements. Load
   the rollout checklist for migration and rollback decisions. Use platform references only when the
   platform and rollout behavior in scope are clear. Follow the generic workflow and project
   conventions for undetermined or unsupported platforms.
4. Define preflight checks, rollout checkpoints, stop conditions, recovery actions, and
   post-deployment verification.
5. Execute only specifically authorized actions against confirmed targets; otherwise return the
   plan. Stop when a gate fails or the environment differs from the approved plan.
6. Verify actual artifact identity, health, and representative behavior before reporting success.

## Reference Selection

| Reference                                                           | Load when                                                                                             |
| ------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| [Detailed guidance](references/rollout-checklist.md)                | Selecting promotion stages, traffic gates or migration recovery.                                      |
| [GitOps reconciliation](references/gitops-reconciliation.md)        | A controller reconciles desired state for promotion, drift or recovery.                               |
| [Kubernetes rollouts](references/kubernetes/kubernetes-rollouts.md) | Kubernetes manifests, Deployments, probe behavior, pod termination, or rollout recovery are in scope. |
| [Helm releases](references/helm/helm-releases.md)                   | A Helm chart, values file, or Helm-managed release is in scope.                                       |

## Constraints

- Default to planning or read-only review. Do not deploy, roll back, migrate data, or modify live
  infrastructure without explicit authorization.
- Treat source changes that trigger reconciliation, manual sync, suspension, resumption and
  pruning as deployment actions requiring explicit authorization for the target and effects.
- Never assume rollback is safe after irreversible schema or data changes.
- Do not expose credentials or use production data in test environments.
- Do not invent successful health checks or operational metrics.
- Keep controller convergence and runtime promotion here. Leave resource definitions and state
  repair to `manage-infrastructure`, pipeline gates to `manage-ci-cd`, repository operations to
  `manage-git` and artifact publication to release engineering.

## Expected Output

Report target, artifact, rollout steps, gates, failure thresholds, recovery plan, verification
evidence, and remaining risks.
