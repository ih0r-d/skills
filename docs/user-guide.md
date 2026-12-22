# User guide

[Documentation](README.md) · [Skill catalog](../README.md#skill-catalog) ·
[Choose a skill](#choose-a-skill) · [Troubleshooting](#troubleshooting)

A skill is a set of instructions your coding agent can read when it needs them. Each package
contains a `SKILL.md` file and may include references, templates or scripts. You choose which
packages to install. Your project still supplies the code, conventions and test commands.

## Install your first skill

Start with `review-code` in a project where you have a small diff to inspect. Use Codex or Claude
Code for the review. The installer requires Python 3.10 or later and uses only the standard library.

### From a source checkout

If you already have the toolkit source, open a terminal at its root. Otherwise, clone it alongside
your project.

```bash
git clone https://github.com/ih0r-d/skills.git
cd skills
```

The remaining installer commands run from the toolkit root and work offline. Replace
`/path/to/project` with the absolute path to your existing project. Preview the destination first.

```bash
python3 tooling/skills.py list
python3 tooling/skills.py install \
  --agent codex --target "/path/to/project" --skill review-code --mode copy --dry-run
```

Choose `--agent claude` for Claude Code or `--agent all` for both clients. Check the paths in the
preview, then repeat the install without `--dry-run`.

```bash
python3 tooling/skills.py install \
  --agent codex --target "/path/to/project" --skill review-code --mode copy
```

Keep the same `--agent` choice in both commands. The installer copies the complete package into your
project. It leaves your project instructions alone. Open a fresh agent session at the **project
root**.

### Install from a skill ZIP

A standalone skill ZIP contains a directory such as `review-code/`. The packaged toolkit ZIP stores
skills under `skills/<category>/<skill-id>/`. Neither package includes the Python installer. Extract
the archive and copy the whole skill directory into the appropriate location below. Keep its
references and assets together. Check for an existing installation before copying. You manage manual
copies yourself. Keep any accompanying `LICENSE` or `NOTICE` files with the package. The
standalone ZIP places them inside the skill folder. For a toolkit ZIP they are at the root.

### Choose a location and update strategy

| Client      | One project (default) | All projects for your user |
| ----------- | --------------------- | -------------------------- |
| Codex       | `.agents/skills/`     | `~/.agents/skills/`        |
| Claude Code | `.claude/skills/`     | `~/.claude/skills/`        |

For example, a project installation for Codex places the entrypoint at
`.agents/skills/review-code/SKILL.md`. For a user installation, use `--scope user` and omit
`--target`. Preview it before installing across projects.

```bash
python3 tooling/skills.py install \
  --agent claude --scope user --skill review-code,test-code --mode copy --dry-run
```

- **Copy** with `--mode copy` when you want a snapshot that works independently of the checkout.
- **Link** by omitting `--mode` when you want edits in the checkout to take effect immediately. The
  installer creates relative symlinks. Moving the checkout alone can break them.

Use `--skill` with one ID or a comma-separated list. The agent flag `--agent all` selects both
clients. The separate `--all` option selects every skill in the catalog.

## Ask for a review

Enter one of these prompts in your coding agent. The prefix selects an installed skill.

**Codex CLI or IDE extension**

> `$review-code` Review my working tree for changes that could break existing callers. Give me the
> file, line and a failing example for each finding. Leave files unchanged.

**Claude Code**

> `/review-code` Check whether my changes to the JSON response could break older clients. Show an
> example of any incompatible field. Review only.

A useful finding explains how a caller would notice the problem. For example, changing a JSON field
from a number to a string could break a client that adds two values. If the agent only inspected the
diff, treat its example as a prediction until someone runs the check.

### When will a skill load automatically?

You can also ask in plain English, such as “Could this patch break the CSV export?” The client can
discover installed skills and the agent may choose one that matches the request. Selection depends
on the client, its settings, the session and the wording of your request.

Seeing a skill in a menu tells you it is available. It does not tell you whether the agent used it
for a particular answer. When the choice matters, invoke it explicitly. In Codex, type `$` to look
for the skill. In Claude Code, type `/`. Check the
[Codex skills guide](https://developers.openai.com/codex/skills) or
[Claude Code skills guide](https://code.claude.com/docs/en/skills) for your client.

## Choose a skill

Install the skills you want to use from the [catalog](../README.md#skill-catalog). Start with the
result you need. For example, a Terraform plan can raise a question about the resources that will
change, the tests that protect them or the pipeline that applies the plan. Each question calls for a
different review.

| Skill                   | Example request                                                                                                               |
| ----------------------- | ----------------------------------------------------------------------------------------------------------------------------- |
| `debug`                 | “The CSV importer drops the last row when the file has no trailing newline. Reproduce it with a tiny file and explain why.”   |
| `implement`             | “Fix the importer and add a regression test. Keep the behavior for empty files unchanged.”                                    |
| `design-system`         | “Two services share a database. Compare ways to separate their writes without breaking existing readers.”                     |
| `review-architecture`   | “Check our current recovery sites against the ADR. Can each carry peak traffic after losing the primary site?”                |
| `review-security`       | “Using these sanitized routes and inherited grants, which containers can the export job read? Which reads exceed its needs?”  |
| `manage-infrastructure` | “Review this sanitized Terraform plan. Why would renaming a module replace the storage account? Use only the supplied files.” |
| `test-code`             | “Review the module tests. Do they prove that public access is rejected for the right reason? Skip cloud calls.”               |
| `manage-ci-cd`          | “Trace the saved plan from approval to apply. Could a retry pick up a different plan? Leave the pipeline unchanged.”          |
| `deploy`                | “The controller reports healthy, but the new revision failed to sync. Which version serves traffic? Review these logs only.”  |

For infrastructure work, the same evidence can answer different questions. Ask `design-system`
to choose a recovery layout and `review-architecture` to assess the existing one. Give both the
failure scenario, capacity limits, residency rules and recovery targets. A modeled result still
needs operational verification.

For policy checks, give `test-code` the allowed and rejected inputs, assertion results and any
exceptions. Ask `review-security` whether the control protects the intended resource. Include the
evaluation time, identity, inherited permissions and network path. Share sanitized evidence only.
Keep resource changes with `manage-infrastructure` and workload promotion with `deploy`.

For a delivery review, give `manage-ci-cd` the trigger, job dependencies, artifact digests and
protected decisions. Ask which jobs can run if a required report is missing. Use
`manage-infrastructure` to interpret resource effects and state ownership. For GitOps, give
`deploy` the desired and applied revisions, controller events and traffic by digest. A passing
pipeline alone cannot establish which version handled requests.

### Combine skills when the question changes

You can finish a task with one skill. If the review raises a separate question, keep the useful
evidence and ask for the next piece of work. For example, after the importer diagnosis, you could
ask Codex to make a focused change.

> `$implement` Use the failing CSV example above. Fix the final row and add a regression test. Run
> the importer tests. Leave unrelated changes alone.

If the team still needs to decide how to handle malformed rows, ask `test-code` to suggest cases for
each option before changing that behavior. There is no required order.

For work spanning several sessions, `handoff` can record decisions, pending checks and the next
approved step. The optional [Change Delivery workflow](../workflows/change-delivery/README.md) also
provides a shared checklist for implementation and verification. Give the agent the paths to the
workflow guide and [contract](../workflows/change-delivery/contract.json) in your checkout or
extracted toolkit ZIP. It works in one session by default. The
[native verifier](../workflows/change-delivery/native-verifier.md) is optional in Codex. The Claude
Code adapter is experimental. The automated Agent Teams runner and evaluation tools require a
source checkout. Marketplace distribution is deferred for both clients.

## Set limits and verify the result

Keep project rules in the files your client reads. The example
[AGENTS.md](../templates/instructions/AGENTS.md) for Codex and
[CLAUDE.md](../templates/instructions/CLAUDE.md) for Claude Code are optional starting points.
Include the test command, any generated files to leave alone and operations that need approval.
Installing a skill does not grant access to a service or change client permissions.

Say whether you want advice, local edits or execution against a specific target. For a pipeline
review, “Inspect the workflow and these redacted logs. Do not trigger a run or contact Azure” sets a
clear boundary. Use the client's permission settings to enforce access limits.

Before accepting a change, inspect the diff and ask which checks ran on that version. For the CSV
fix, look for the failing input, the expected output and a passing result after the fix. Ask the
agent to identify skipped checks and explain why. A local configuration check cannot tell you
whether a hosted job ran or a production deployment succeeded.

## Update or remove a skill

For an installer-managed copy, use the original agent, scope and target to preview removal.

```bash
python3 tooling/skills.py uninstall \
  --agent codex --target "/path/to/project" --skill review-code --dry-run
```

Check the paths and preserve local edits. Remove `--dry-run` to uninstall. To refresh a copy or
switch modes, install again from the desired checkout after removal. For a linked skill, check which
revision the source checkout contains.

## Troubleshooting

| Problem                                      | What to check                                                                                                                                                                 |
| -------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Python cannot find `tooling/skills.py`       | Run the command from the toolkit source root. For a packaged ZIP, use [manual installation](#install-from-a-skill-zip).                                                       |
| The skill is missing                         | Check the client, project root and scope. Look for `<skill-id>/SKILL.md` directly under the client's skills directory. Open a fresh session.                                  |
| The wrong skill runs                         | Try the explicit prefix. Check for duplicate names in the project, your user directory and the client's built-in commands.                                                    |
| A linked skill stopped working               | Check whether the relative link still reaches the source checkout. Restore the original layout before uninstalling.                                                           |
| The installer refuses to replace a directory | Inspect the files for local edits or a manual installation. Preserve changes before resolving the [ownership conflict](compatibility.md#recovering-from-a-partial-operation). |
| A check was skipped                          | Ask which input, tool or permission was missing and what remains unverified. Decide whether the missing check is needed before proceeding.                                    |

See [client compatibility](compatibility.md) for other clients, submodules and older skill names.
