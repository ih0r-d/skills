# Phase A.5 migration specification

**Proposed execution plan** under [accepted ADR 001](adr/001-unified-toolkit.md). Paths below are
targets. [Current architecture](architecture.md) remains authoritative until each unit lands. No
Factory implementation belongs in this migration.

## Compact target

Selected paths only. Preserve all other root metadata, platform files, instructions and locks unless
explicitly mapped below.

```text
src/toolkit/
  __init__.py
  installer.py       token_usage.py    packaging.py     versioning.py
  validation.py      documentation.py
  teams/
  evaluation/
  release/
skills/              agents/           workflows/       templates/
tests/               evals/            docs/adr/
scripts/             .scripts/         tooling/         # legacy entry points only in tooling/
.github/             .codex-plugin/
pyproject.toml       Taskfile.yml      catalog.json     README.md
```

Use regular packages with inert `__init__.py` files only in the four Python package directories.
Keep evidence paths, attempt history, serialization and usage recording in Teams execution. Replay
consumes that API. Evaluation-specific rollout import stays in evaluation. No generic evidence layer
is needed. Future [Factory](adr/002-factory.md) must honor the proposed
[authority boundaries](adr/003-authority.md).

## Complete move ledger

Sources relative to `tooling/`, Python destinations relative to `src/toolkit/`. Other destinations
start at the repository root. Each row maps names in order. A retained CLI contains only dispatch.

| Source                                                                                    | Destination                                                                | Compatibility                        |
| ----------------------------------------------------------------------------------------- | -------------------------------------------------------------------------- | ------------------------------------ |
| `skills.py`                                                                               | `installer.py`                                                             | Keep old command and wrapper chain   |
| `versioning.py`, `package_skills.py`                                                      | `versioning.py`, `packaging.py`                                            | Keep documented packaging CLI        |
| `validate_yaml.py`, `generate_readme.py`                                                  | `validation.py`, `documentation.py`                                        | Update maintainer commands           |
| `workflow_contracts.py`                                                                   | `teams/contracts.py`                                                       | Internal                             |
| `team_brief.py`, `team_handoff.py`                                                        | `teams/brief.py`, `teams/handoff.py`                                       | Keep both CLIs                       |
| `team_execution.py`, `team_coordinator.py`                                                | `teams/execution.py`, `teams/coordinator.py`                               | Keep both CLIs                       |
| `team_codex.py`, `team_claude.py`                                                         | `teams/codex.py`, `teams/claude.py`                                        | Keep Codex CLI only                  |
| `eval_codex.py` fields and counter validator                                              | `token_usage.py`                                                           | Shared by Codex adapter and importer |
| `eval_codex.py` remainder, `eval_compare.py`                                              | `evaluation/codex.py`, `evaluation/compare.py`                             | Keep documented Codex import CLI     |
| `evaluation_cases.py`, `eval_pilot.py`, `eval_grade.py`                                   | `evaluation/cases.py`, `evaluation/pilot.py`, `evaluation/grade.py`        | Preserve Task interface              |
| `promptfoo/evaluate.py`, `promptfoo/fixtures.py`, `promptfoo/replay.py`                   | `evaluation/evaluate.py`, `evaluation/fixtures.py`, `evaluation/replay.py` | Task and file callbacks              |
| `release.py`, `release_prepare.py`                                                        | `release/publish.py`, `release/prepare.py`                                 | Update Actions                       |
| `release_candidate.py`, `release_plan.py`, `github_release.py`                            | `release/candidate.py`, `release/plan.py`, `release/github.py`             | Internal                             |
| `changelog.py`                                                                            | `release/changelog.py`                                                     | Keep documented check CLI            |
| `check.sh`, `install_git_cliff.sh`, `scan_secrets.sh`                                     | `scripts/` with unchanged names                                            | Update Task and Actions              |
| `spec/{pyproject.toml,uv.lock}`                                                           | `tests/specification/` with unchanged names                                | Keep locked validation project       |
| `promptfoo/{judge.mjs,package.json,package-lock.json,promptfooconfig.yaml,verifier.json}` | `evals/promptfoo/` with unchanged names                                    | Keep optional Node project together  |

Preserve the following paths in place.

- `scripts/{install,uninstall,validate}.sh`, `scripts/skills.py` and all four `.scripts/` symlinks.
  Preserve executable bits, argument forwarding and documented submodule entry points.
- `skills/**`, including `skills/software-delivery/manage-git/scripts/validate-commit.py`, and
  `catalog.json`. Keep `.codex-plugin/plugin.json` pointing at `./skills/`. There is no tracked
  Claude plugin manifest to migrate. Preserve both verifier adapters and role references.
- `agents/**`, `workflows/change-delivery/**` and `templates/**`. The first two are revision and
  archive roots. Moving templates would break authoring links without a runtime consumer. No
  duplicate packaged copies.
- All existing `tests/**`, including `tests/promptfoo_replay.py` and specification tests, and all
  `evals/{cases,fixtures,pilot}/**`, result template and guide. Fixture programs stay test data.
  Update imports, patches, subprocess paths and expectations in place.
- Keep docs, CI definitions, repository instructions, Task configuration and root metadata in place.
  Update references with their owners. Exclude caches, installed dependencies, local environments,
  results and generated archives from moves.

## Execution and dependency contract

Proposed minimal root `pyproject.toml` for checkout use only. Existing uv users should not trigger
an implicit project build. The interpreter floor remains enforced by the supported CI matrix.

```toml
[tool.uv]
package = false
```

Do not declare a second product version, backend, dependency set or console script. Python discovers
the regular `toolkit` package by placing the absolute checkout `src` first on the import path. The
TOML alone does not configure Python imports. Defer installable project metadata and build-time
package discovery until a Python distribution is approved. Keep `catalog.json` authoritative.

- From the trusted checkout root, use command-scoped
  `PYTHONPATH="$PWD/src" python3 -B -m toolkit.versioning show` and the equivalent module names from
  the ledger. Keep Task names, working directories, argument forwarding and exit codes. Scope the
  path to the invoking process, never globally or in untrusted child environments. Preserve isolated
  fixture commands including `python3 -I -B`.
- For public scripts resolve the real launcher location, prepend its checkout's absolute `src`
  before toolkit imports and delegate to the canonical CLI with unchanged argv, streams, errors and
  exit status. Preserve caller-relative paths. No editable install or package-manager startup. Never
  execute internal package files by path except the self-contained installer and required Promptfoo
  callbacks.
- `toolkit` is generic. Test against a decoy installed package and a caller directory containing
  `toolkit.py`. Check the resolved module origin. Use module invocation only from a trusted root
  because the working directory can precede PYTHONPATH. Use anchored launchers elsewhere. Never add
  `src/toolkit` directly, which could shadow third-party `packaging`.
- Prefer a relative compatibility symlink from `tooling/skills.py` to `../src/toolkit/installer.py`
  if supported by checkout tests. Keep the installer self-contained. Resolve its source root from
  the exact `src/toolkit/installer.py` suffix, or the exact legacy `tooling/skills.py` suffix for a
  dereferenced standalone copy. Verify expected catalog and skill locations when needed. Never
  search the caller's ancestors. This preserves the single-file synthetic checkout in
  `tests/test_installer.py`. If checkout symlink support fails, stop for approval before replacing
  this with a launcher requiring additional files. Do not weaken that test.
- Reuse the installer’s standard-library repository anchor, catalog parsing, `SkillError`, version
  helpers, strict key handling and tree checks through explicit imports. Keep CLI execution guarded.
  A split would break single-file copying. Avoid generic helpers. Move only `FIELDS` and `counters`
  out of evaluation, retaining the importer’s use of both.
- Resolve workflows, agents, templates, eval data, README and `cliff.toml` from the shared checkout
  anchor. Remove old depth assumptions in contracts, cases, documentation and changelog. Preserve
  explicit Git revisions and working-tree selection. ZIPs are resource artifacts. Read their
  existing root-relative members without assuming Python code is present. Future bundled resources
  should use `importlib.resources` only once distribution is specified.
- Use qualified imports across components and relative imports inside packages, including lazy
  imports inside `adapter_for`. Update mock targets where names are looked up. Remove old bare
  module aliases and test path insertions. Preserve direct
  `python3 -B -m unittest discover -s tests` by adding checkout `src` in test setup before imports
  where needed, including isolated specification discovery. Keep test helper imports and discovery
  patterns working.
- Keep validation on the existing locked Python 3.11+ specification project, separate from Python
  3.10 runtime tests. Point uv explicitly at `tests/specification`. Retain optional Promptfoo
  dependencies in its own project. No optional imports in package initializers or installer. Factory
  dependencies require separate approval.

## Migration units and offline gates

Each unit includes its callers, tests, links and CI references. Use rename-preserving moves and
minimal import edits. Keep behavior changes and formatting out. Record the prior passing revision,
inspect the diff and run the listed focused checks before proceeding. Roll back a failed unit as a
whole, including callers. Undo dependent units newest first. Do not migrate consumer state.

1. **Baseline and installer.** Before editing run `python3 -B tooling/skills.py validate` and
   `task test`. Record the 24 IDs, CLI samples and archive member lists from a fixed fixture.
   Introduce the root config, package and installer with its compatibility path. Update all
   installer imports and bootstrap remaining legacy scripts as needed. Repeat both checks. Exercise
   list, validation and installation with site packages disabled, foreign working directories,
   relocated and dangling links, legacy wrappers and synthetic user homes. Test both agents, both
   scopes, explicit selection, relative links, copy, dry runs, conflict refusal and uninstall.
2. **Accounting and Teams.** Extract token validation first with both consumers and unchanged error
   cases. Move the connected Teams modules together, including dynamic dispatch and imports from
   replay and tests. Preserve documented CLI paths in Change Delivery. Run `test_eval_codex.py`,
   `test_team_*.py` and `test_workflow_contracts.py` through unittest discovery. Compare valid and
   invalid usage, native fake-client commands, schemas, traces, handoffs, resume, authorization and
   evidence for both Codex and Claude Code.
3. **Revision and archives.** Move versioning and packaging together. Update evaluation, release,
   Task version and package commands and tests. Run `test_versioning.py`, `test_packaging.py` and
   release tests. Compare toolkit, selected skill and combined ZIP paths, modes, content, manifests
   and checksums using identical committed fixture inputs and explicit baselines. Preserve
   `WORKFLOW_ROOTS`, optional distribution files and per-skill layout. Exclude Python and dev
   assets.
4. **Evaluation and replay.** Move cases, pilot, grading, collection, comparison and Promptfoo
   files. Update evaluation Task commands, README generator import, `evals/README.md`, test helper
   and `.gitignore` Node path. Use `evals/promptfoo` for cwd, binary, judge and verifier data. Point
   YAML file references at the migrated fixtures callback relative to that config and generated
   provider URIs at the absolute replay file. Bootstrap both file-loaded callbacks from their
   resolved source location since replay restricts its environment. Run `task eval:check` and cached
   offline Promptfoo fixtures and replay with mock judges, including malformed responses. Require
   unchanged scores, routing and trace integrity. No live judges or package downloads.
5. **Validation and documentation.** Move validation, documentation, locked spec files and shell
   helpers. Update `Taskfile.yml`, `scripts/check.sh` root, syntax and ShellCheck globs, uv project
   paths, secret scanner tests and all four Actions workflows where affected. Check `validate.yml`
   and `macos-compatibility.yml` platform commands. Preserve both unittest discovery roots. Run
   locked offline spec checks, README check, shell syntax, secret scanner fixtures, actionlint and
   offline Markdown link checks. Verify existing lock resolution without regeneration.
6. **Release.** Move release modules together. Update `release-prepare.yml` apply and `release.yml`
   resolve, prepare and publish calls, preserving the selected checkout, revision, outputs and
   privilege boundaries. Update fake transports and subprocess expectations in
   `tests/test_release_preparation.py`. Run release and changelog tests against disposable Git
   repositories only. No publication, tag or version changes.
7. **Acceptance.** Audit tracked references including `AGENTS.md`, `CLAUDE.md`, templates,
   `CONTRIBUTING.md`, root README, docs, workflow guides, Task, Actions, shell and tests. Keep
   historical mappings and supported commands. Reject stale internal imports, duplicate source,
   empty scaffolding and unexplained output differences. Verify scripts from a clean checkout and
   confirm all earlier gates, including the optional replay gate. Run **one offline `task ci`** with
   pre-provisioned tools and caches, network disabled and uv offline. Missing prerequisites block
   acceptance. Record results and review status and final diff.

Preserve deferred imports inside documentation generation and changelog verification. Resolve
`validate_yaml` as `toolkit.validation` only on the existing validation path and
`release.released_history` from `toolkit.release.publish` inside the calling function to avoid
initialization cycles. Update the release candidate's README generator import in unit 5.

During transition, use one command-scoped source path for already moved modules and ordinary
script-local lookup for unmoved siblings. Remove transitional setup with the last caller. No private
import wrappers. Update `docs/architecture.md` ownership rows incrementally.

## Approval boundary

Ready for A.5 planning review. Obtain owner approval before file moves, root project configuration
or build changes. Confirm the installer symlink strategy on supported checkouts, retained public CLI
list and availability of offline validation prerequisites before the corresponding units. Future
Factory design, dependencies, enforcement, state and distribution remain separate decisions.
