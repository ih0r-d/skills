# Engineering Agent Skills

[![CI](https://img.shields.io/github/actions/workflow/status/ih0r-d/skills/validate.yml?branch=main&label=CI)](https://github.com/ih0r-d/skills/actions/workflows/validate.yml)
[![Agent Skills](https://img.shields.io/badge/format-Agent%20Skills-57534e)](https://agentskills.io/specification)
![Made in Ukraine](https://img.shields.io/badge/Made%20in-Ukraine-FFD700?labelColor=0057B7)

Engineering Agent Skills gives **Codex and Claude Code** reusable instructions for everyday software
engineering work. Pick a skill to review a patch, diagnose a failure, change an API or check whether
a deployment is safe to promote.

Each skill tells the agent what to inspect and how to check the result. For example, a deployment
review asks which revision is serving traffic. A green health check could still belong to the old
version.

[Quick start](#quick-start) · [Skill catalog](#skill-catalog) · [User guide](docs/user-guide.md) ·
[All documentation](docs/README.md)

## Quick start

Start with a read-only code review. Use Python 3.10 or later from the root of a
[local checkout](docs/user-guide.md#from-a-source-checkout). Replace `/path/to/project` with the
root of the project you want to review.

```bash
python3 tooling/skills.py install \
  --agent codex --target "/path/to/project" --skill review-code --mode copy
```

For Claude Code, replace `codex` with `claude`. The installer runs offline and copies the skill into
the project. Add `--dry-run` to preview the destination.

Open a fresh session in the project you want to review. In Codex CLI, try this prompt.

> `$review-code` Review my diff for regressions. Show the input that would trigger each bug. Leave
> files unchanged.

In Claude Code, start the same prompt with `/review-code`.

## Which skill should I use?

| If you want to…       | Start with              | Ask the agent to…                                                      |
| --------------------- | ----------------------- | ---------------------------------------------------------------------- |
| Diagnose a crash      | `debug`                 | Reproduce the failure and isolate its cause before editing.            |
| Change a CLI          | `implement`             | Update the text output and verify that JSON stays unchanged.           |
| Review infrastructure | `manage-infrastructure` | Explain an unexpected replacement in a saved Terraform plan.           |
| Check a pipeline      | `manage-ci-cd`          | Trace the approved plan to the job that applies it.                    |
| Resume work           | `handoff`               | Compare the last handoff with the working tree and flag stale results. |

Each skill works on its own. The [user guide](docs/user-guide.md) shows how to combine skills,
control what the agent can change and check its work.

## Skill catalog

<!-- prettier-ignore-start -->

<!-- BEGIN GENERATED SKILL CATALOG -->

**Development version:** `0.7.0`

**Inventory:** 24 skills · 6 categories · 95 references · 9 assets · 1 script · 223 evaluation cases.

| Category | Skills |
| --- | --- |
| Software Engineering | [`implement`](skills/software-engineering/implement/SKILL.md) · [`prototype`](skills/software-engineering/prototype/SKILL.md) · [`review-code`](skills/software-engineering/review-code/SKILL.md) · [`refactor-code`](skills/software-engineering/refactor-code/SKILL.md) |
| Software Architecture | [`design-system`](skills/software-architecture/design-system/SKILL.md) · [`review-architecture`](skills/software-architecture/review-architecture/SKILL.md) |
| Bug Fixing and Reliability | [`debug`](skills/bug-fixing-and-reliability/debug/SKILL.md) · [`analyze-performance`](skills/bug-fixing-and-reliability/analyze-performance/SKILL.md) · [`analyze-incident`](skills/bug-fixing-and-reliability/analyze-incident/SKILL.md) |
| Testing and Quality Assurance | [`test-code`](skills/testing-and-quality-assurance/test-code/SKILL.md) · [`review-security`](skills/testing-and-quality-assurance/review-security/SKILL.md) |
| Software Delivery | [`maintain-build`](skills/software-delivery/maintain-build/SKILL.md) · [`maintain-containers`](skills/software-delivery/maintain-containers/SKILL.md) · [`manage-ci-cd`](skills/software-delivery/manage-ci-cd/SKILL.md) · [`manage-git`](skills/software-delivery/manage-git/SKILL.md) · [`release-software`](skills/software-delivery/release-software/SKILL.md) · [`deploy`](skills/software-delivery/deploy/SKILL.md) · [`manage-infrastructure`](skills/software-delivery/manage-infrastructure/SKILL.md) |
| Engineering Productivity | [`clarify-requirements`](skills/engineering-productivity/clarify-requirements/SKILL.md) · [`write-spec`](skills/engineering-productivity/write-spec/SKILL.md) · [`plan-work`](skills/engineering-productivity/plan-work/SKILL.md) · [`bootstrap-project`](skills/engineering-productivity/bootstrap-project/SKILL.md) · [`write-docs`](skills/engineering-productivity/write-docs/SKILL.md) · [`handoff`](skills/engineering-productivity/handoff/SKILL.md) |

<!-- END GENERATED SKILL CATALOG -->

<!-- prettier-ignore-end -->

## Documentation

The toolkit ZIP contains portable skills, role briefs, workflow contracts and optional verifier
configuration. Use a source checkout for the installer, Agent Teams execution and Promptfoo
evaluation. Claude Code native execution is experimental. Marketplace distribution is deferred.

- [User guide](docs/user-guide.md) for installation, examples and troubleshooting.
- [Factory](docs/factory.md) for local engineering tasks, checks and review with named Teams.
- [Client compatibility](docs/compatibility.md) for install locations, upgrades and migration.
- [Change Delivery](workflows/change-delivery/README.md) for an optional workflow that tracks a
  change from request through verification.
- [Contributor documentation](docs/README.md#for-maintainers) for architecture, authoring, tests and
  releases.

## License

There is no `LICENSE` file and no license has been selected. Consult the maintainers before reusing
or redistributing the source.

**🇺🇦 Proudly made in Ukraine. Glory to Ukraine!**
