# Engineering Agent Skills

[![CI](https://img.shields.io/github/actions/workflow/status/ih0r-d/skills/validate.yml?branch=main&label=CI)](https://github.com/ih0r-d/skills/actions/workflows/validate.yml)
[![Agent Skills](https://img.shields.io/badge/format-Agent%20Skills-57534e)](https://agentskills.io/specification)

Engineering workflows for specification-driven software delivery and evidence-based maintenance. Use
each skill independently for requirements, technical decisions, implementation, verification,
reliability, builds, releases, or deployment. Select technical references for the task and the
project's actual stack.

[Get started](#quick-start) · [Skill catalog](#skill-catalog) · [Contributing](CONTRIBUTING.md)

## Quick Start

Install skills for Codex or Claude Code with the bundled Python installer. It supports project and
user installs, copy and relative symlink modes, and offline use from a local checkout.
[Installation and client compatibility](docs/compatibility.md#python-installer)

After installing `review-code`, open your project in the client and ask it to review a change for
regressions and missing verification.

## Engineering workflow

Start with the skill that matches the outcome. Reuse approved requirements and decisions, and add
design, planning, or review when the change needs them. A small change can go straight to
implementation and verification.

For a new product, `bootstrap-project` establishes a runnable foundation in the intended product
location. `implement` extends that foundation in verifiable increments. Use `prototype` for a
bounded experiment when a material technical uncertainty requires evidence. Continue through the
approved scope and reuse applicable decisions and checks when resuming an interrupted task.
[Context selection and verification](docs/context-architecture.md#context-selection)

## Skill catalog

<!-- prettier-ignore-start -->

<!-- BEGIN GENERATED SKILL CATALOG -->

**Development version:** `0.1.0`

**Inventory:** 23 skills · 6 categories · 79 references · 8 assets · 1 script · 168 evaluation cases.

| Category | Skills |
| --- | --- |
| Software Engineering | [`implement`](skills/software-engineering/implement/SKILL.md) · [`prototype`](skills/software-engineering/prototype/SKILL.md) · [`review-code`](skills/software-engineering/review-code/SKILL.md) · [`refactor-code`](skills/software-engineering/refactor-code/SKILL.md) |
| Software Architecture | [`design-system`](skills/software-architecture/design-system/SKILL.md) · [`review-architecture`](skills/software-architecture/review-architecture/SKILL.md) |
| Bug Fixing and Reliability | [`debug`](skills/bug-fixing-and-reliability/debug/SKILL.md) · [`analyze-performance`](skills/bug-fixing-and-reliability/analyze-performance/SKILL.md) · [`analyze-incident`](skills/bug-fixing-and-reliability/analyze-incident/SKILL.md) |
| Testing and Quality Assurance | [`test-code`](skills/testing-and-quality-assurance/test-code/SKILL.md) · [`review-security`](skills/testing-and-quality-assurance/review-security/SKILL.md) |
| Software Delivery | [`maintain-build`](skills/software-delivery/maintain-build/SKILL.md) · [`maintain-containers`](skills/software-delivery/maintain-containers/SKILL.md) · [`manage-ci-cd`](skills/software-delivery/manage-ci-cd/SKILL.md) · [`manage-git`](skills/software-delivery/manage-git/SKILL.md) · [`release-software`](skills/software-delivery/release-software/SKILL.md) · [`deploy`](skills/software-delivery/deploy/SKILL.md) |
| Engineering Productivity | [`clarify-requirements`](skills/engineering-productivity/clarify-requirements/SKILL.md) · [`write-spec`](skills/engineering-productivity/write-spec/SKILL.md) · [`plan-work`](skills/engineering-productivity/plan-work/SKILL.md) · [`bootstrap-project`](skills/engineering-productivity/bootstrap-project/SKILL.md) · [`write-docs`](skills/engineering-productivity/write-docs/SKILL.md) · [`handoff`](skills/engineering-productivity/handoff/SKILL.md) |

<!-- END GENERATED SKILL CATALOG -->

<!-- prettier-ignore-end -->

## Development and distribution

This repository is the canonical source for skills, references, validation, versions, and portable
ZIP artifacts. Native installation and distribution are planned for
[ih0r-d/marketplace](https://github.com/ih0r-d/marketplace). [Versioning](docs/versioning.md) ·
[Packaging](docs/packaging.md) · [Releases](docs/releases.md)

With maintainer dependencies available, run `UV_OFFLINE=1 task ci` for offline validation and
`task eval:check` for deterministic evaluation checks. Verify actual agent behavior in ordinary
engineering work. [Contributing](CONTRIBUTING.md) · [Evaluation guide](evals/README.md)

## License

There is no `LICENSE` file and no license has been selected. Consult the maintainers before reusing
or redistributing the source.
