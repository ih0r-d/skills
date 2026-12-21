# Cloud access and policy findings

## Establish effective access

1. Record the environment, account, resource identifier, revision and observation time. Define the
   required operation, principal, resource scope and duration from the workload's actual duties.
2. Trace who can act as that principal. Include group membership, delegation, role assumption,
   identity attachment and who can modify the trusted job or its inputs. Check token issuer,
   audience, subject, validity and environment restrictions against the trust configuration.
   Separate eligibility to obtain credentials from permission to use them.
3. Resolve direct and inherited grants, conditions, exclusions, denies and resource policies under
   the provider's evaluation rules. Separate administrative operations from data access. Check
   indirect authority to issue credentials, assign roles or change protections.
4. Compare effective access with required duties. Identify excess actions, wildcard targets,
   cross-environment access and standing privileges. Recommend the narrowest sufficient scope,
   lifetime and trust conditions. Name any missing evidence that could change the verdict.

For a service account used by a privileged job, check both the intended caller and a caller
outside the trust boundary. Trace who can change the job definition, choose its revision or
supply executable inputs. A restricted token can still expose every operation it permits to an
untrusted job author. Identify which checks occur before credentials become available.

### Azure identity and scope

For Azure, map the workload to the managed identity or service principal object in the target
tenant. Follow [Azure RBAC](https://learn.microsoft.com/en-us/azure/role-based-access-control/overview)
from management group through subscription and resource group to the resource. Inspect role
definitions, conditions and deny assignments. A narrow Terraform `azurerm_role_assignment` cannot
cancel a broader inherited grant. Check blob reads against data permissions separately from
storage account management and access to account keys. Match the tenant, subscription, resource
group, account and container to the assignment path. A role on a similarly named sibling cannot
supply the missing permission.

For a subject-based [Microsoft Entra federated credential](https://learn.microsoft.com/en-us/entra/workload-id/workload-identity-federation),
compare issuer, subject and audience exactly, including case, using sanitized claims. If the subject
names a deployment environment, verify which repositories, branches and jobs can enter it. A
matching subject alone leaves the other trust checks unresolved.

## Evaluate control findings

- Tie the control to a project requirement. Check rule ID and version, evaluated input, target,
  assignment scope, exclusions and any exception's owner, approval and expiry at evaluation time.
  Compare a permitted and a prohibited example. Identify skipped evaluations and missing coverage.
- Distinguish reporting from enforcement. For example, Azure Policy
  [audit](https://learn.microsoft.com/en-us/azure/governance/policy/concepts/effect-audit)
  records noncompliance without blocking the change. Verify the effective policy and enforcement
  mode before crediting prevention. Compare the evaluation result with the final gate status.
  A skipped control leaves a coverage gap even when the gate passed. Report a bypass only when
  evidence shows the required gate allowed the prohibited change.
- Map scanner findings to the exact module instance, provider version and rendered configuration.
  Compare sanitized Terraform plan changes with the source revision and independent observations.
  Treat unknown planned fields as unresolved. A proposed violation can warrant correction even
  when deployment and current exposure remain unverified.
- Report the affected operation, evidence, prerequisites, impact and smallest mitigation. Explain
  false positives and residual uncertainty. Limit assurance to the controls actually evaluated.
