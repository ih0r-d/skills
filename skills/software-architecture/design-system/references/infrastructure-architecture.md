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
