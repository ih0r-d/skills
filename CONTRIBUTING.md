# Contributing

Read the repository instructions before editing. In the change description, state the problem,
explain the evidence behind the change, and report checks and limits. [AGENTS.md](AGENTS.md)

## Project Values

This project is proudly developed in Ukraine.

We stand for Ukrainian sovereignty, territorial integrity, freedom, and human rights.

**Stand with Ukraine. 🇺🇦**

## Change a skill

Follow the canonical authoring guidance for activation, portable resources, and verification.
Register skill IDs in the catalog and regenerate the README when catalog membership, inventory, or
the toolkit version changes. Match routing cases to the changed skill's actual responsibilities.
[Skill Authoring Standard](docs/skill-authoring.md) ·
[Repository architecture](docs/architecture.md)

Review package changes with `task version:diff -- --base REV`. Choose version increments explicitly.
When preparing a release, check the applicable toolkit and skill release baselines.
[Versioning policy and commands](docs/versioning.md)

## Verify changes

Use Task and uv from the checkout root. The development environment uses Python 3.14.
If a compatible interpreter is missing, run `uv python install` to install the version selected
by [`.python-version`](.python-version). Then synchronize the root environment and run the tests.

```sh
uv sync --locked
task test
```

uv creates `.venv/` using [pyproject.toml](pyproject.toml) and [uv.lock](uv.lock). No activation
or editable install is needed. Python tasks use locked resolution and disable interpreter downloads.
The standard-library toolkit and [standalone installer](docs/compatibility.md#python-installer)
retain Python 3.10+ support. Consumers can run `python3 -B tooling/skills.py validate` without uv.

Run `task ci` from the root with Bash, ShellCheck, actionlint, zizmor,
Lychee, and Gitleaks 8.30.0 available. Changelog generation and its integration tests use git-cliff
2.14.2. Add a focused regression test for changed behavior. For installer changes, exercise copy and
symlink installation and removal on disposable targets. Verify discovery and activation manually in
affected clients when those behaviors change.
[Manual skill verification](evals/README.md#manual-skill-verification) ·
[Release tooling](docs/releases.md)

Use the focused tasks during development.

```sh
task validate
task test
task eval:check
task version:check
task syntax:check
task quality
task security:secrets
task docs:generate
task docs:check
```

`task docs:generate` updates the marked README catalog and inventory. `task docs:check` verifies the
generated section and local Markdown links and anchors.

`task security:secrets` scans the complete Git history reachable from HEAD. Pass one revision after
`--` to scan its history instead. It uses the built-in rules, redacts findings, and fails if it
detects a secret. A detection needs maintainer review. Share only redacted details and rotate an
exposed credential through its owner. [Gitleaks documentation](https://github.com/gitleaks/gitleaks)

`task validate:spec` uses the official validator pinned to an upstream commit and the checked-in
dependency lock. Initial setup needs the interpreter and cached packages, including the validator
Git revision and build requirements, or access to their download sources. Task uses the same uv
cache as direct commands. Set `UV_CACHE_DIR` consistently to use a custom cache. With Python 3.14
and all tools available, run `uv sync --locked --offline` and `UV_OFFLINE=1 task ci` offline.
Hosted CI checks Python 3.10 and 3.14 on Ubuntu and verifies analyzer
downloads by checksum. To check macOS compatibility, run **Check macOS compatibility** from the
Actions tab once the workflow is available on the default branch. Its results are optional.
[Validator configuration](pyproject.toml) · [CI workflow](.github/workflows/validate.yml) ·
[macOS workflow](.github/workflows/macos-compatibility.yml)

The Taskfile is the local interface for checks and explicit packaging commands. GitHub Actions runs
the shared checks and offline tests directly, including the packaging regression suite. Use
`task package:*` to build or verify a particular committed revision locally.
[Packaging guide](docs/packaging.md)
