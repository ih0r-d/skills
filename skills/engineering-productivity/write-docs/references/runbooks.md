# Operational runbooks

Use the service owner's approved procedure, permission policy, and exercise records for the
supported release. Follow the project's format. Draft missing facts as explicit gaps and block the
affected step. Never invent commands, approvals, thresholds, or contact details.

- Define who uses the procedure, its owner, trigger, intended outcome, and exclusions. Identify the
  exact deployment target, environment, service, and version, including tenant, account,
  subscription, project, and location where applicable. Require independent target confirmation,
  appropriate access, and prerequisites before the first operational step.
- Separate observation from mutation. For each bounded step, give the working context, required
  authority, expected signal, time limit, stop condition, and escalation route. State what to
  capture safely. An inspection procedure containing a mutation step is unsafe even if it parses.
- Trace the failure path. Identify the last safe reversal point, partial effects, retry limits,
  forward recovery, and when to stop for an owner. A successful restart alone cannot establish data
  integrity. Specify service and data checks, cleanup, residual risks, and handoff.
- Walk through success, wrong target, missing access, and interrupted work against supplied
  evidence. Distinguish a desk review from an exercise. Record the date, revision, scope, outcome,
  and unresolved gaps of the last documented exercise. Mark absent evidence as unverified. Drafting
  a procedure never authorizes executing it or contacting responders.

## Further reading

For recovery planning and exercises, see
[NIST SP 800-34 Rev. 1](https://csrc.nist.gov/pubs/sp/800/34/r1/final).

Optionally consult provider guidance only for services running in the corresponding environment
([AWS](https://docs.aws.amazon.com/wellarchitected/latest/operational-excellence-pillar/ops_ready_to_support_use_runbooks.html),
[Azure](https://learn.microsoft.com/en-us/azure/well-architected/operational-excellence/formalize-operations-tasks)
or
[Google Cloud](https://docs.cloud.google.com/architecture/framework/operational-excellence/automate-and-manage-change)).
