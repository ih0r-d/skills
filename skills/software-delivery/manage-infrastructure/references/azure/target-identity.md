# Azure target identity

1. Establish the intended cloud, tenant, subscription ID, resource group, provider namespace,
   resource type and name from the authorized target record. Use the actual deployment scope
   for tenant, management group or subscription resources. Record location separately.
2. Compare the selected identity and scope in supplied deployment inputs, provider mappings
   and observations. For a resource group target, follow the full ID through
   `/subscriptions/{id}/resourceGroups/{group}/providers/{namespace}/{type}/{name}`.
   Preserve child segments and any extension resource scope. Verify tenant association
   independently because this path does not encode the tenant.
3. Matching display names or group names across subscriptions cannot establish identity.
   A different subscription in the resource ID overrides any inference from a friendly label.
   Block the affected recommendation until discrepancies are explained. For a requested
   local correction, verify the declared scope against an independent authorized record.
   Never choose between conflicting target records by editing the ID. For an intentional
   move require both source and destination mappings and evidence for affected dependencies.
4. Identify the deployment principal and distinguish it from the resource's managed identity.
   An inherited role may span more than the selected target. Scope evidence alone cannot
   establish effective access or permission to act. Use supplied records only.

Sources: [Resource Manager scopes](https://learn.microsoft.com/en-us/azure/azure-resource-manager/management/overview),
[Azure RBAC scope](https://learn.microsoft.com/en-us/azure/role-based-access-control/scope-overview)
