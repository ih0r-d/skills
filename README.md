# Engineering Agent Skills

[![CI](https://img.shields.io/github/actions/workflow/status/ih0r-d/skills/validate.yml?branch=main&label=CI)](https://github.com/ih0r-d/skills/actions/workflows/validate.yml)
[![Agent Skills](https://img.shields.io/badge/format-Agent%20Skills-57534e)](https://agentskills.io/specification)
![Made in Ukraine](https://img.shields.io/badge/Made%20in-Ukraine-FFD700?labelColor=0057B7)

**Adaptive engineering workflows for AI coding agents**

Engineering Agent Skills is a toolkit of standalone
[Agent Skills](https://agentskills.io/specification) for software work, from clarifying requirements
and reviewing a patch to debugging a regression or resuming an interrupted change. The skills help
agents turn approved requirements into observable results, check behavior that callers rely on, and
carry forward decisions and evidence.

[Quick Start](#quick-start) · [How it works](#how-it-works) · [Example prompts](#example-prompts) ·
[Skill catalog](#skill-catalog) · [Quality and distribution](#quality-and-distribution)

## Quick Start

From a local checkout of this repository, run the command below with Python 3.10+. Replace
`/path/to/project` with the existing project where you want to install `review-code`.

```bash
python3 tooling/skills.py install \
  --agent codex --scope project --target "/path/to/project" --skill review-code --mode copy
```

Open a fresh session at the project root and try the [review prompt](#example-prompts). Use
`--agent claude` for Claude Code or `--agent all` to install for both clients. Replace `review-code`
with the skill ID you want to install. The installer works offline from a local checkout and uses
only the Python standard library.

| Client      | Project install   | User install        |
| ----------- | ----------------- | ------------------- |
| Codex       | `.agents/skills/` | `~/.agents/skills/` |
| Claude Code | `.claude/skills/` | `~/.claude/skills/` |

Use `--mode copy` for an independent snapshot or the default relative symlink mode to track the
local checkout. Use `--scope user` without `--target` to install for your user account, and add
`--dry-run` to preview a selection. Other Agent Skills clients, including supported GitHub Copilot
surfaces, use their own manual installation instructions.
[Installation and client compatibility](docs/compatibility.md)

### Try Change Delivery

Open a session in your project. Use the path to a local toolkit checkout or an extracted toolkit ZIP
in this prompt.

> Use `/path/to/toolkit/workflows/change-delivery/contract.json` to change the CLI's text status
> from `ok` to `ready`. Keep JSON output unchanged and verify both formats.

The portable workflow runs in one session by default and uses the relevant roles and skills as
needed. In Codex, you can opt into a separate verifier when independent review warrants it. The
Claude Code adapter is experimental. Use the portable workflow in Claude Code.
[Workflow contract](workflows/change-delivery/contract.json) ·
[Native verifier setup](workflows/change-delivery/native-verifier.md)

## How it works

A read-only review, a small approved change, and a change to a public API call for different levels
of planning and evidence. Start with one skill for the request. Add another for a distinct need,
such as planning work with shared dependencies or designing a missing contract test. Load technical
references only when they match the project's stack and the decision at hand. Each skill works
independently, with no required sequence.

```mermaid
flowchart TD
    task["Requested outcome + project evidence"]
    task -->|"Review a change"| review["review-code"]
    task -->|"Deliver an approved change"| implement["implement"]
    task -->|"Resume interrupted work"| handoff["handoff"]
    implement -. Shared dependencies need planning .-> plan["plan-work"]
    implement -. Contract coverage needs design .-> tests["test-code"]
```

- **Keep delivery specification-driven.** Reuse approved requirements and decisions. Trace each
  acceptance criterion to behavior at a public entry point and the check that can demonstrate it.
- **Plan to the risk and deliver in runnable increments.** Work directly on well-understood,
  reversible changes. Plan more deeply when compatibility, uncertainty, or impact on callers
  warrants it. For new products, establish a runnable foundation and verify each usable increment.
- **Recover context and verify with current evidence.** Resume from existing plans, tickets, or
  handoffs. Compare recorded results with the current code, tests, and environment. Rerun affected
  checks when authorized and record observed outcomes and evidence gaps.

[Context selection and verification](docs/context-architecture.md)

## Example prompts

Use a request like one of these in your project. Name a skill when you want to select it explicitly.

| Task                          | Example prompt                                                                                                                                  | Skills that fit                                                            |
| ----------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------- |
| Review a patch                | “Review this diff for regressions and missing tests. Check the public behavior against the acceptance criteria and report findings only.”       | `review-code`                                                              |
| Make a small change           | “Change the CLI text status from `ok` to `ready`. Keep the JSON output the same and verify both formats.”                                       | `implement`                                                                |
| Plan a change to a public API | “Plan pagination for the existing list endpoint. Identify compatibility decisions and split the work into independently verifiable increments.” | `plan-work`, with `design-system` if the API contract needs design         |
| Resume interrupted work       | “Read the latest handoff and inspect the working tree. Continue the next approved ticket and rerun checks whose inputs changed.”                | `handoff`, with `implement` when the next approved action is a code change |

## Skill catalog

<!-- prettier-ignore-start -->

<!-- BEGIN GENERATED SKILL CATALOG -->

**Development version:** `0.4.0`

**Inventory:** 24 skills · 6 categories · 93 references · 9 assets · 1 script · 206 evaluation cases.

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

## Quality and distribution

- **Quality and evaluation.** CI validates the skill specification and runs offline regression and
  documentation checks. The evaluation suite includes routing cases and deterministic fixture
  probes. The guide also describes how to compare observed agent behavior in separate sessions using
  pinned toolkit revisions. [Evaluation guide](evals/README.md) · [Contributing](CONTRIBUTING.md)

- **Distribution.** This repository is the canonical source for skills and versioned toolkit and
  standalone ZIPs that can be verified against a Git revision. Native installation and distribution
  through [ih0r-d/marketplace](https://github.com/ih0r-d/marketplace) are planned.
  [Packaging](docs/packaging.md) · [Releases](docs/releases.md) · [Versioning](docs/versioning.md)

## License

There is no `LICENSE` file and no license has been selected. Consult the maintainers before reusing
or redistributing the source.

**🇺🇦 Proudly made in Ukraine. Glory to Ukraine!**
