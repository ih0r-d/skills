---
name: test-code
description: Plan risk-based verification or write, review, and run unit, integration, and contract tests. Use for infrastructure module and policy tests, Terraform test design, coverage decisions, test isolation, regression checks, and cross-component behavior.
---

# Test Code

## Workflow

1. Identify the requested scope, observable behavior, risks, and acceptance criteria. For test
   strategy, prioritize risks and assign test levels, prerequisites, quality gates, and exit
   criteria.
2. Identify the test framework, runtime, collaborator versions, and configured commands. Follow
   explicit user requirements first, then inspect the affected tests, manifests, dependencies, and
   CI. Load only references matching the evidenced stack and scenario. Use project conventions and
   the generic workflow if no specialized guidance applies.
3. Select success, boundary, error, and recovery cases based on the intended contract. For unit
   tests, use deterministic inputs and isolate external effects where necessary. For integration and
   contract tests, use representative collaborators where their behavior matters and record what
   simulations omit.
4. Inspect imports, setup hooks, credentials, network effects, readiness, data ownership and
   teardown before running tests. Use synthetic data and isolated, disposable environments. Make
   test setup, assertions and cleanup deterministic.
5. For authorized test changes, assert public behavior. Prefer a focused test before correction
   when an uncovered failure has material impact and is reproducible. Confirm the test fails for
   the intended reason, passes after correction, and preserves affected contracts. Reuse existing
   evidence when it covers the risk.
6. Run applicable targeted tests and relevant broader checks. Compare expected behavior with actual
   assertions, output and exit status. An expected nonzero exit can satisfy a negative test. A zero
   exit alone is insufficient when discovery, a pipeline, or cleanup may hide missing coverage or a
   failed step. Record individual results and investigate unexpected statuses before reporting.

Link each criterion or source anchor to the public behavior and observed result or evidence gap.
Use the repository's existing evidence record and capture the command, status, revision or
working-tree state, environment, and evidence location as needed to reproduce. Use Passed for
satisfied checks, Failed for mismatches, Blocked for missing
prerequisites, and Not run for other unexecuted checks. For partial evidence list the individual
outcomes and the remaining conditions. Identify automated, agent inspection, human, or hardware
evidence when it changes what the result establishes.

For a selected ticket, verify the applicable acceptance criteria and preserve the exact commands and
outcomes. With approval, record that evidence in the chosen workspace. Mark a ticket verified only
when its required observable checks pass.

## Reference selection

| Reference                                                     | Load when                                                                                                                                                      |
| ------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [Test strategy](references/strategy-checklist.md)             | Selecting risk-based test levels, gates, or acceptance criteria. Use the [test plan template](assets/test-plan-template.md) when a reusable plan is requested. |
| [Unit tests](references/unit-test-checklist.md)               | Choosing unit cases, doubles, assertions, or isolation.                                                                                                        |
| [Integration tests](references/integration-checklist.md)      | Choosing real collaborators, contract scenarios, readiness, or teardown.                                                                                       |
| [JUnit Jupiter](references/junit-jupiter/junit-jupiter.md)    | Jupiter discovery, extensions, or instance lifecycle is involved.                                                                                              |
| [Mockito](references/mockito/mockito.md)                      | Mockito stubs, spies, matchers, captors, or interaction assertions are involved.                                                                               |
| [pytest](references/pytest/pytest.md)                         | pytest fixture scopes, parametrization, plugins, or monkeypatching is involved.                                                                                |
| [Testcontainers](references/testcontainers/testcontainers.md) | The tests use Testcontainers and the container lifecycle or runtime prerequisites matter.                                                                      |
| [Shell verification](references/shell/verification.md)        | Verifying Bash or POSIX sh argument boundaries, exit status, or fixture side effects.                                                                          |

Use [infrastructure testing](references/infrastructure-testing.md) for provisioning modules,
rendered configuration, policy assertions or disposable infrastructure tests. Add
[Terraform validation and tests](references/terraform/testing.md) when Terraform configuration,
plans or native tests are confirmed. A Terraform test run defaults to apply. Inspect every run and
setup step before execution, including provider and backend effects. For offline review, treat
artifacts as data and skip initialization, credential lookup and external calls.

## Boundaries

Keep routine checks with the change owner and rollout verification with `deploy`. Use this workflow
for a separate test contract. Leave resource lifecycle decisions and provisioning edits to
`manage-infrastructure`, effective access and exposure assessment to `review-security`, and
pipeline enforcement changes to `manage-ci-cd`. Require explicit authorization for remote access,
provider installation, resource creation and cleanup. A test request alone grants none of these
permissions.

Planning, review, and verification-only requests leave repository files untouched. Edit tests only
when requested. Production code, configuration, or dependency changes require separate
authorization, as do starting external services and pulling images. Keep verification away from
production and real customer data. Use measured coverage and project constraints when setting
thresholds.
