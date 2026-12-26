# Repository architecture

`catalog.json` is the canonical source of the unified toolkit and skill release version, stable
skill IDs, and category assignments. Source packages live at `skills/<category-id>/<skill-id>/`. The
category organizes the source tree and the installer places each package flat under its stable skill
ID. Package boundaries are the owning skill directory, including its `SKILL.md` and any nested
references, scripts, and assets. [Toolkit scope](../SCOPE.md) ·
[Skill Authoring Standard](skill-authoring.md)

| Path                         | Responsibility                                                          |
| ---------------------------- | ----------------------------------------------------------------------- |
| `catalog.json` and `skills/` | Unified release version, category membership, and portable packages     |
| `agents/` and `workflows/`   | Portable role briefs and opt-in workflow contracts                      |
| `src/toolkit/`               | Python implementation and shared token accounting                       |
| `tooling/`                   | Public CLI launchers and installer symlink                              |
| `scripts/` and `.scripts/`   | Shell checks and installer compatibility entry points                   |
| `tests/`                     | Offline regression and specification tests                              |
| `evals/`                     | Routing cases, fixtures, and manual behavior verification               |
| `docs/` and `templates/`     | User and maintainer guides, plus opt-in authoring examples              |
| `Taskfile.yml`               | Local commands for validation, versioning, and packaging                |
| `.github/workflows/`         | Required Ubuntu CI, optional manual macOS checks, and release workflows |

## Approved direction

[ADR 001](adr/001-unified-toolkit.md) establishes one module-first Python source tree under
`src/toolkit/`. The tables describe the current checkout. The
[Phase A.5 migration plan](migration.md) maps each implementation and compatibility entry point.
[ADR 002](adr/002-factory.md) records the approved [Factory configuration](factory.md)
layer and [read-only provider ports](factory.md#provider-ports). Factory imports Teams for
[offline maintenance handoff](factory.md#maintenance-handoff). Teams remains independently usable.
Factory owns the [single-host SQLite ledger](factory.md#local-controller-storage) in
`storage.py`. Only the storage foundation exists. Controller admission and recovery remain future work.
[Authorization and evidence](adr/003-authority.md) remain future work.

## Tooling ownership

| Tool                                                   | Responsibility                                                                                       |
| ------------------------------------------------------ | ---------------------------------------------------------------------------------------------------- |
| `src/toolkit/installer.py`                             | Standard-library installer and offline catalog, layout, and resource validation                      |
| `src/toolkit/versioning.py`                            | Unified version increments and offline Git comparisons against toolkit releases                      |
| `src/toolkit/packaging.py`                             | Deterministic ZIP batches and verification against committed Git content                             |
| `src/toolkit/release/`                                 | Release planning, verified artifact transfer, and gated GitHub publication                           |
| `src/toolkit/validation.py` and `tests/specification/` | Repository YAML and skill frontmatter checks using the root uv environment                           |
| `src/toolkit/documentation.py`                         | Generate or check the README catalog and inventory from repository metadata                          |
| `src/toolkit/factory/`                                | Offline configuration, policy, digest, provider reads and Teams handoff                            |
| `src/toolkit/teams/`                                   | Change Delivery contracts, native adapters, coordination and evidence                                |
| `src/toolkit/evaluation/` and `evals/promptfoo/`       | Offline cases, pilot preparation, grading, comparison and optional Promptfoo replay                  |
| `scripts/check.sh`                                     | Shared specification, syntax, static analysis, and documentation commands for Task and CI            |

Use [Task and uv with Python 3.14](../CONTRIBUTING.md#verify-changes) for development.
Factory uses PyYAML and jsonschema in the root uv environment. Its
[offline validation pipeline](factory.md#validation-pipeline) owns the Draft 2020-12 resources
under `src/toolkit/factory/schemas/v1/`. Other entry points remain independent of jsonschema.
The toolkit remains checkout-first.
From the trusted checkout root, run standard-library modules with Python 3.10+, for example
`PYTHONPATH="$PWD/src" python3 -B -m toolkit.versioning show`. No editable installation is required.
Public launchers resolve their own checkout. Keep the installer self-contained so a dereferenced
copy at `tooling/skills.py` works alongside the catalog and skills without optional dependencies.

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
