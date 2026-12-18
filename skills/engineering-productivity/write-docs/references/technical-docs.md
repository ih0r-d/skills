# Architecture and contributor documentation

- Map the system at meaningful boundaries. Identify components and dependencies, data and control
  flow, ownership, lifecycle and failure behavior. Explain when a boundary matters to an operator or
  maintainer. Verify diagrams against actual paths and include a legend only where symbols need one.
- Record decisions with their context, rejected options and consequences where relevant. Verify
  invariants through implementation and architecture tests. Date or scope plans and proposed
  behavior so readers can distinguish them from the current design.
- Spell out how maintainers build, test and debug changes from a clean environment. Check wrapper
  versions, command working directories, module selection, required credentials or test services and
  what CI actually runs. Keep development setup separate from a user's installed-package journey.
- For drift review, map changed inputs, dependency edges and initialization or failure behavior to
  affected docs. If a worker now acknowledges messages after persisting instead of before, update
  the architecture guarantee and any recovery guidance. A class moving between files need not change
  a high-level diagram if the ownership boundary remains intact.
- Link to stable contracts and useful source locations. Prefer a focused ownership, lifecycle or
  data-flow diagram to diagrams that mirror each class. Use existing docs infrastructure and update
  the canonical source of a contract first.

## Validate architecture diagrams and decision links

1. Choose the view for the question. Use context for external actors, deployment for runtime
   placement, components for responsibilities, data flow for trust crossings and sequence for
   ordering or failure paths. Follow the project's notation.
2. Trace each material edge from caller to receiver against routes, configuration, code and
   applicable decisions. Check direction, payload or protocol labels, ownership, trust boundaries,
   retries and failure behavior. A diagram can render while reversing who initiates a request.
3. Inspect diagram source, includes and renderer settings before using an approved local renderer.
   Match the project's version and compare the result with the embedded artifact. Check clipped
   labels, arrowheads, contrast and a readable text equivalent. If unavailable, report which
   relationships were inspected and leave rendering unverified.
4. Follow relative ADR links through supersession to the actual heading or explicit anchor for that
   release. Check rendered IDs when possible. Preserve historical links, status and decision dates.
   A newer proposal cannot replace an accepted decision without approval evidence. Escalate an
   unresolved design conflict instead of choosing a winner in documentation.
