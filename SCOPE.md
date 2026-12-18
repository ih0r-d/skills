# Engineering Agent Skills scope

A skill owns an engineering outcome that a user can request and verify independently. The
[catalog](catalog.json) groups skills by responsibility. A cloud provider, programming language or
tool can matter to several workflows. Keep its guidance with the decision it changes.

## Choosing a home for new guidance

- Extend an existing skill when the outcome stays the same. Add a focused reference when a project
  artifact or tool version changes what the agent should check.
- Add a skill only when recurring tasks need a distinct decision, authority or result. Compare it
  with a smaller extension on the same tasks, including cases that belong to adjacent skills.
- Keep each package usable on its own. A reusable deliverable can be an asset. A repeatable
  operation can justify a script. See the [authoring standard](docs/skill-authoring.md).

## Infrastructure and delivery

A single Terraform change can raise several questions. Choose the owner by the requested result.

| Question                                               | Primary skill           |
| ------------------------------------------------------ | ----------------------- |
| Which topology meets the requirements?                 | `design-system`         |
| Does the proposed design isolate failures?             | `review-architecture`   |
| Which resources would change, and who owns the drift?  | `manage-infrastructure` |
| Can this identity reach and read the data?             | `review-security`       |
| Do the tests catch a prohibited configuration?         | `test-code`             |
| Does CI enforce the check and apply the approved plan? | `manage-ci-cd`          |
| Is the intended revision serving traffic?              | `deploy`                |
| Which commit removed a manifest?                       | `manage-git`            |
| Do the runbook and diagram match the system?           | `write-docs`            |

Infrastructure review uses supplied evidence. The
[resource lifecycle skill](skills/software-delivery/manage-infrastructure/SKILL.md) also supports
requested local definition edits. Live queries, remote state changes and provisioning are outside
its scope. When several systems write the same field, establish who controls it and what already
changed before recommending a retry or correction.

The consuming project owns engineering policy and operational approvals. The client controls
discovery and permissions. Toolkit authoring and evaluation remain maintainer responsibilities.
[Context architecture](docs/context-architecture.md) · [Evaluation guide](evals/README.md)
