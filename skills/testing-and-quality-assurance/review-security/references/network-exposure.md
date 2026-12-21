# Network exposure

Define the source identity and network, destination service and interface, direction, protocol,
port and data crossing each trust boundary. Consider public, private and administrative paths
separately, including access from peers and outbound connections to external services.

1. Resolve the service name from the caller's network using supplied DNS evidence. Follow routes,
   peering, gateways, proxies, address translation and return traffic. Check the source and
   destination each control actually sees.
2. Evaluate egress, transit and ingress controls in effective order, including default rules,
   firewall exceptions and the destination listener. Locate TLS termination, certificate and
   hostname validation, and any plaintext segment after termination.
3. Correlate configuration with sanitized flow records and service decisions for the same source,
   destination, operation and time. A permissive rule alone leaves reachability unproven. A
   missing route blocks that path only when the route evidence is complete.
4. Combine path and authorization evidence per operation. An open path with an effective denial
   still denies the read. A grant with a blocked path cannot deliver it. Report access as unknown
   when missing inherited controls could change the decision. Label modeled success separately
   from an observed read. Check alternate paths before concluding isolation.

Record a separate verdict for each source and operation. Cite the path evidence and the effective
grant or denial independently. When one conclusively blocks the operation, preserve any unknown
on the other. A successful read with a different identity cannot fill the gap.

For Azure Storage, a Terraform `azurerm_private_endpoint` declaration alone establishes neither
private routing nor closure of the public endpoint. Check connection approval, target subresource
(such as blob), private DNS resolution from the workload, effective routes and applicable network
security groups. Review public network access and storage firewall exceptions independently.
Distinguish public network exposure from anonymous data access.

See [Azure private endpoints](https://learn.microsoft.com/en-us/azure/private-link/private-endpoint-overview).
