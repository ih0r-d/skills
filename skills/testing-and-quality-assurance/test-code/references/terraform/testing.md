# Terraform validation and native tests

Confirm the Terraform CLI version, module source, provider constraints and lock selections. Inspect
the root module, test directory, wrappers and selected files. Use the project's supported runner.
Leave unsupported checks blocked and continue independent fixture checks.

## Validation and plan evidence

- [Terraform validate](https://developer.hashicorp.com/terraform/cli/commands/validate) checks
  configuration consistency in an initialized directory. It requires installed modules and
  providers. It cannot establish remote API behavior or validate a particular deployment.
  `terraform init -backend=false` skips backend initialization but can fetch modules and plugins.
  For offline work verify local dependencies and plugin execution first.
- For a supplied sanitized plan, match revision, workspace, variables and target. Check completeness
  and errors. Compare resource addresses, action lists, known planned attributes and outputs with
  the contract. For example, a create-only assertion must reject `["delete", "create"]` even
  though it includes a create. Inspect unknown markers before interpreting null or absent values.
  A proposed action supplies no execution evidence.
- A new plan may read state, refresh resources, execute data sources or contact providers. Disabling
  refresh alone cannot guarantee isolation.

## Native tests

[Terraform tests](https://developer.hashicorp.com/terraform/language/tests) require Terraform 1.6 or
later for the current framework. Review each `.tftest.hcl` or `.tftest.json` file, including setup
modules, provider aliases and dependencies between runs.

- Set `command = plan` explicitly on each plan-only `run`. Omission defaults to apply. Use `assert`
  with a focused condition and diagnostic for each plan-known invariant. Check changes to defaults
  and explicit overrides. Avoid comparing computed IDs that remain unknown until apply.
- For a negative custom validation, vary one input and target the checkable object, for example
  `expect_failures = [var.replica_count]` for a validation on that variable. Pair it with a valid
  boundary case. Match the intended condition and failure phase. Use plan for plan-time rejection.
  Provider errors and test assertion failures cannot substitute for that validation.
- [Mock providers](https://developer.hashicorp.com/terraform/language/tests/mocking) require
  Terraform 1.7 or later. Inspect mock mappings for each provider alias and child module. Supply
  deterministic values for computed fields when needed. A mocked Azure provider can check module
  wiring while leaving actual Azure defaults, authorization and connectivity unknown.
- Verify selected files, run names, assertion diagnostics, skips and teardown from the
  [test command](https://developer.hashicorp.com/terraform/cli/commands/test). Runs can share test
  state. Check order dependencies and isolate independent scenarios. For authorized real tests,
  verify remaining inventory even if Terraform attempted automatic cleanup.
