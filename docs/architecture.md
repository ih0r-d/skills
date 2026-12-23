# Repository architecture

`catalog.json` is the canonical source of the unified toolkit and skill release version, stable
skill IDs, and category assignments. Source packages live at `skills/<category-id>/<skill-id>/`. The
category organizes the source tree and the installer places each package flat under its stable skill
ID. Package boundaries are the owning skill directory, including its `SKILL.md` and any nested
references, scripts, and assets. [Toolkit scope](../SCOPE.md) ·
[Skill Authoring Standard](skill-authoring.md)

| Path                         | Responsibility                                                                   |
| ---------------------------- | -------------------------------------------------------------------------------- |
| `catalog.json` and `skills/` | Unified release version, category membership, and portable packages              |
| `agents/` and `workflows/`   | Portable role briefs and opt-in workflow contracts                                |
| `tooling/`                   | Repository installer and maintainer utilities                                    |
| `scripts/` and `.scripts/`   | Compatibility entrypoints for existing installer callers                         |
| `tests/`                     | Offline regression and specification tests                                       |
| `evals/`                     | Routing cases, fixtures, and manual behavior verification                        |
| `docs/` and `templates/`     | User and maintainer guides, plus opt-in authoring examples                        |
| `Taskfile.yml`               | Local commands for validation, versioning, and packaging                         |
| `.github/workflows/`         | Required Ubuntu CI, optional manual macOS checks, and release workflows |

## Approved direction

[ADR 001](adr/001-unified-toolkit.md) establishes one module-first Python source tree under
`src/toolkit/`. The tables describe the current checkout. The [Phase A.5 migration plan](migration.md)
maps each implementation and compatibility entry point. Proposed decisions cover
[Factory integration](adr/002-factory.md) and [authorization and evidence](adr/003-authority.md).

## Tooling ownership

| Tool                                                      | Responsibility                                                                                       |
| --------------------------------------------------------- | ---------------------------------------------------------------------------------------------------- |
| `tooling/skills.py`                                       | Standard-library installer and offline catalog, layout, and resource validation                      |
| `tooling/versioning.py`                                   | Unified version increments and offline Git comparisons against toolkit releases                      |
| `tooling/package_skills.py`                               | Deterministic ZIP batches and verification against committed Git content                             |
| `tooling/release.py` and `tooling/github_release.py`      | Release planning, verified artifact transfer, and gated GitHub publication                           |
| `tooling/validate_yaml.py` and `tooling/spec/`            | Repository YAML and skill frontmatter checks using the pinned upstream validator and dependency lock |
| `tooling/generate_readme.py`                              | Generate or check the README catalog and inventory from repository metadata                          |
| `tooling/evaluation_cases.py` and `tooling/eval_pilot.py` | Load and validate offline evaluation cases, plan manual comparisons, and grade pilot fixtures        |
| `tooling/check.sh`                                        | Shared specification, syntax, static analysis, and documentation commands for Task and CI            |

The installer reads packages from its own checkout and writes to the selected project or user
directory. It leaves project instructions and workflow adapters alone. See
[installer compatibility](compatibility.md), [context ownership](context-architecture.md) and
[optional Change Delivery](../workflows/change-delivery/README.md).

Task is the local developer interface. GitHub Actions provisions the pinned tools and calls the
shared scripts and offline tests directly. Release preparation reuses the validation workflow;
publication verifies artifacts built from the merged source revision.
[Contribution checks](../CONTRIBUTING.md#verify-changes) · [Release workflow](releases.md)

## Distribution boundaries

The source tree defines the packages. The [Codex plugin manifest](../.codex-plugin/plugin.json)
points to that tree. The external marketplace holds configuration and should pin an approved
source revision. Keep the category layout intact and verify discovery, nested resources and
updates in disposable client installations before cutover.

Before publication, exercise installation from the verified artifacts in disposable projects.
A release identifies one commit and one [catalog version](versioning.md). The
[packager](packaging.md) reads committed files and verifies archive contents against that commit.
[Publication](releases.md#distribution-approval) also requires approved distribution terms and
the protected environment gate. See the [current licensing status](../README.md#license).
