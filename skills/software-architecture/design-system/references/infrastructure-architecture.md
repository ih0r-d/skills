# Infrastructure architecture

Start with the workload and its required isolation. Use the target platform's terms only when
specified or supported by project evidence. Keep unresolved placement decisions explicit.

## Compare layouts

1. Identify tenants, environments, critical flows and data residency constraints. Establish which
   changes or failures each flow must tolerate and what degradation is acceptable.
2. Map each workload and stateful resource to its environment, administrative scope, network and
   physical failure domain. Record the owning team, who can approve changes, consumers and any
   shared service contract. Separate administrative grouping from traffic and outage boundaries.
3. Compare the simplest viable shared layout with dedicated placement where isolation matters. Check
   capacity and quota headroom under normal load and loss of a domain. Weigh duplicated operations
   and transfer costs against contention and the scope of a shared failure.
4. Trace critical ingress and egress from caller to destination through DNS, routes, gateways or
   peering, filtering points, TLS termination and the return path. Show required and prohibited
   environment crossings. Identify what would substantiate each path.
5. Follow dependencies beyond the first hop. Separate startup, deployment and steady-state
   dependencies. Remove one required zone, region or shared service from the model at a time. Record
   affected callers, remaining paths and whether their dependencies and capacity are independent.

## Choose placement and recovery boundaries

For a landing zone, compare account, subscription or project boundaries with the controls inherited
from their parents. Identify who owns shared routing, identity, keys and quotas. Check whether
residency permits replicas, backups and recovery processing in each candidate location.

For each required loss scenario, state the minimum service level, maximum interruption and
acceptable data loss. Compare surviving capacity with demand after applying quotas and subtracting
reserved load. Trace detection, switchover and data availability until consumers can resume.
Include dependencies needed only during recovery. Reject options that violate a hard constraint.
Where timings or replication lag are unknown, make the choice conditional on a measurable check.

## Azure example

Suppose production must keep accepting orders during staging maintenance. Compare a shared hub with
separate production and staging network services. Map the tenant, subscriptions, resource groups,
virtual networks and regional placement. Identify which resolver answers the production worker's
storage lookup. Trace the connection to the returned private endpoint address and the return route
separately. If staging can restart the only resolver, fresh production lookups can fail even across
separate subscriptions.

Consider a production resolver or a platform-owned resolver with a maintenance contract that meets
the requirement. The latter retains a shared failure domain. Check the proposed DNS configuration
and ownership before counting the path as independent.

Return the recommended layout, alternatives, assumptions and a check for each critical constraint.
For example, show how a fresh production lookup can complete with staging unavailable. Flag missing
service or region support for confirmation. Keep the proposal independent of provisioning commands
or state changes.
