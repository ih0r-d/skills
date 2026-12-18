# Runbook for <service and task>

- **Owner and intended operators** — <responsible team, audience and escalation route>
- **Applies to** — <release, revision and authoritative procedure>
- **Trigger and success criteria** — <observable starting condition, outcome and exclusions>

## Before starting

- **Target identity** — Confirm <environment, service, version, location and resource ID> against
  <independent record>. Include the applicable tenant, account, subscription or project ID.
- **Permitted operations** — <actions and scope on the confirmed target>
- **Prohibited actions** — <out-of-scope operations and targets>
- **Mutation authority** — <separate approver and approval evidence for each change, or none>
- Verify <tools, working directory, permissions, approvals and recovery prerequisites>.
- Stop if <ambiguous or mismatched target, missing authority or failed prerequisite>. Escalate to
  <responsible role>.

## Procedure

| Step and scope                          | Required access   | Expected evidence and time limit | Stop and escalate when         |
| --------------------------------------- | ----------------- | -------------------------------- | ------------------------------ |
| 1. Inspect <signal on confirmed target> | <read permission> | <value and deadline>             | <unexpected result or timeout> |

Keep any separately approved mutation distinct from inspection. Document retry limits and the last
reversible point before each change.

## Interruption and recovery

- Reconcile <completed effects and outstanding work> before retrying.
- Choose <reversal, forward recovery or escalation> based on <decision criteria and authority>.

## Verify and close

- Check <service behavior> and <data integrity or reconciliation evidence>.
- Confirm <cleanup, remaining risks, sanitized evidence and handoff owner>.
- **Last exercise** — <date, revision, scope, result, evidence and gaps, or unverified>
