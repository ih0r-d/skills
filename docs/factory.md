# Factory configuration and execution

## Install and register a project

Factory runs scoped engineering changes in a persistent Git worktree. Each issue has a branch
for human review. The source checkout, its index and uncommitted files stay out of the
agent workspace. The separate [Dependabot API](#dependabot-workflow) retains its GitHub-specific
authorization and CI checks.

Install from a trusted checkout using uv. The package selects Python 3.14, declares PyYAML
and jsonschema, and bundles its catalog, Skills, role briefs, workflow contract and schemas.
Git and the selected native clients must be available on a trusted absolute PATH.

```sh
uv tool install /absolute/path/to/engineering-agent-skills
factory --help
```

If uv's tool directory is missing from PATH, run `uv tool update-shell` and restart the shell.
For a one-off invocation use `uvx --from /absolute/path/to/engineering-agent-skills factory --help`.
For an offline machine, provision the Python interpreter and uv cache first or supply the wheel
and all its dependencies locally. From the checkout, `uv build` produces the distribution.
The package version comes from `catalog.json`. Reinstall a changed checkout with
`uv tool install --reinstall /absolute/path/to/engineering-agent-skills`.

### Shell completion

Add the appropriate line to the indicated startup file. For Zsh, initialize completion with
`autoload -Uz compinit && compinit` first if your shell setup hasn't done so.

| Shell | File | Setup |
| --- | --- | --- |
| Zsh | `~/.zshrc` | `eval "$(factory completion zsh)"` |
| Bash | `~/.bashrc` | `eval "$(factory completion bash)"` |
| Fish | `~/.config/fish/config.fish` | `factory completion fish \| source` |

Press Tab after `factory run ` to select a Team, then a Project. For `status` and `results`
completion lists Teams, Projects and local issues. For `resume` it suggests resumable issues and their recorded
next action. It reads local configuration and status without calling Git, clients, checks
or models. Suggestions are advisory. Execution revalidates the assignment and prerequisites.

### Register a project

```sh
factory register platform api "$HOME/projects/api" \
  --client codex --mode manual --scope src --scope tests --tokens 50000 \
  --check '/opt/checks/api-acceptance'
factory validate
factory run platform api 'Reject empty usernames and add a regression test' \
  --file src/users.py --file tests/test_users.py
```

Substitute your Git root, allowed paths and trusted acceptance executable. Supply a check that
can evaluate this task independently. Factory splits the command into arguments once at
registration. Each check runs without a shell in its own fresh copy of the candidate, with
only PATH inherited, a 900-second timeout and success defined by exit code zero. A command
that runs candidate code can execute arbitrary instructions. Use a trusted check and a
dedicated environment. Review [isolation](#isolation-and-prerequisites) before running tasks.

Registration creates a new private `~/.factory` directory. Use `factory --root /absolute/path`
before any subcommand to choose another. Preserve this directory across restarts. The three
generated YAML files are the editable configuration. To add another Project, copy
`project.yaml` under a new name, change its globally unique ID, repository ID, canonical
checkout and checks, and append its filename to `team.yaml` under `projects`. Add Teams
similarly through `factory.yaml` under `teams`. Keep the configuration and all check
executables outside registered repositories. Revalidate after edits.

- A Team selects `client: codex` or `client: claude`. A single writer is the default.
  Add `--verifier claude` or `--verifier codex` during registration to request a second,
  fresh read-only session. When editing YAML also include the verifier role, the necessary
  capabilities and at least two attempts. The operator acts as lead.
- Local Projects use `git`, `local` and `none` as SCM, CI and dependency provider IDs.
  Set `checks` to a mapping of every effective CI check name to a literal array of strings
  beginning with an absolute executable. Local checks provide independent verification
  according to their actual coverage. The local workflow supports the
  `independent-verification` and `revision-report` requirements. It makes no remote CI claim.
- Grant the `engineering` operation explicitly. Each repeated `--file` selects an exact file
  within policy, including new files. Choose project paths using the literal syntax below.
  Register a main checkout with trusted local Git configuration and no custom filters.
  Factory creates a branch at HEAD, including for previews. It refuses existing branches and
  worktree paths. Symlinks and submodules in the working set are unsupported.

## Isolation and prerequisites

Factory configuration controls the boundary. Registration defaults to `isolation: system` in
`factory.yaml`. Pin the mechanism with `register --isolation sandbox-exec` on macOS or
`--isolation bubblewrap` on Linux. System selection requires the corresponding platform
mechanism. Linux needs `bwrap` and working namespaces. Unsupported systems, mismatches and
failed probes block execution. No unsandboxed fallback is available.

`factory validate` checks registered local Git revisions, configured client executables and
help flags, check executables and sandbox behavior. A manual preview needs only the checkout,
configuration and Git. Approval checks prerequisites again. Fix a missing prerequisite and
resume the same paused assignment. Claude Code is experimental and its bare mode needs
`ANTHROPIC_API_KEY`. Clients receive PATH, HOME and LANG, plus CODEX_HOME for Codex or
ANTHROPIC_API_KEY for Claude. Preflight cannot guarantee a valid provider session or quota.
Factory never substitutes another client.

Factory launches Codex directly with a private CODEX_HOME and a native named permission
profile. It links existing auth.json for login, disables apps, plugins, hooks, web search
and delegation, and requires an empty MCP server list. Before dispatch, codex sandbox runs
a real shell probe with the profile. The agent can read the worktree and bundled instructions.
Writer access covers only approved files. Review has no file writes. Direct writes may be
necessary because temporary sibling files are forbidden. The trusted client itself needs
provider access. Never run inside a second Seatbelt sandbox. Claude and acceptance checks
use the OS wrapper. Checks run on their own copies with network restrictions.
Factory omits repository-provided `.agents`, `.codex`, `.claude`, `.mcp.json`,
`.claude-plugin` and `.codex-plugin` entries using Git skip-worktree entries.
These paths stay in the index and outside edit scope. Factory selects Skills from its installed package.

For native Codex tools outside the minimal profile, set `FACTORY_TOOLCHAIN_READ` to a
colon-separated list of trusted absolute paths for binaries, libraries and required public
runtime configuration. Include symlink directories and resolved dependencies as needed.
Keep the same setting through approval and review. Factory records resolved paths in the
assignment and grants read access only. Never include secrets or writable project directories.
The home directory, registered checkouts and Factory state cannot be granted this way.

This is a targeted filesystem boundary. Other readable host files and services may remain
accessible. Use a dedicated account or VM without unrelated secrets. Protect the executable
search path, binaries, configuration, state, client credentials and repository externally.
Independent session checks depend on trustworthy clients and protected evidence. Token accounting
detects overspend after execution. A hard cap requires external enforcement.
See [authority](adr/003-authority.md).

### Retry failed acceptance

If the implementation completed and acceptance failed, use the same issue, including for
older failed assignments. For an offline npm check with a trusted local cache, run

```sh
factory status platform api LOCAL-001
FACTORY_NPM_CACHE="$HOME/.npm" factory resume platform api LOCAL-001 check
```

Each check gets a private home, temporary directory and offline npm cache. Setting
`FACTORY_NPM_CACHE` authorizes copying only its `_cacache` directory into each disposable
runtime. Use a dedicated cache if it contains private packages. The original cache and home
stay hidden except for the registered executable. Install runtime tools outside the home.

Factory verifies the original base, handoff, evidence, scope and candidate before retrying.
For inspection without a reviewer, untracked top-level `node_modules` and `dist` directories
outside the assigned files can stay in place if the remaining tree matches the saved digest.
Each attempt writes new numbered logs. A retry never launches a model, even in automatic mode.
It pauses before configured review. An overrun can still return exit 1 with verification
passed and a pending delivery or review gate. Use the reported next action and authorize
any needed budget separately.

## Authorization, results and logs

Manual mode prompts for approval in a terminal. Use --preview to pause explicitly.
The global --json option or redirected stdout returns the assignment without approval.
Progress uses stderr. A Team can set model and reasoning_effort for its writer through
register --model and --reasoning-effort. Omit --file only for a scope consisting entirely
of existing exact files. Directory scopes and new files require explicit paths. Review the task,
revision, scope, clients, checks and policy. Use the issue printed by Factory.

```sh
factory status platform api LOCAL-001
factory results platform api LOCAL-001
factory resume platform api LOCAL-001
```

Resume approves the next action. Append `implement`, `check`, `review`, `confirm` or `deliver` to
require that specific step. Manual mode pauses before optional review and confirmation.
Automatic mode continues through authorized steps. Both preserve the worktree on failure.
Use `git -C "$worktree" status`, `git -C "$worktree" diff` and `git -C "$worktree" log -1`
with the reported path. Worktrees live under `$root/worktrees/<team>/<project>/<issue>-<slug>`.
The default `delivery: inspect` leaves changes unstaged. Register with `--delivery commit`
to authorize a local commit after checks and optional review. Configure repository-local Git
identity first. Factory never merges, pushes, resets or removes the worktree.

The default `accounting: total` counts input and output. Register with `--accounting uncached`
to count uncached input plus output. Without a cache breakdown all input counts.
This is a scheduling measure, unrelated to price or subscription quota. Provider usage stays
in evidence. Accounting after a turn cannot enforce a preemptive hard limit. A valid handoff
still receives deterministic checks. Exhaustion stops further model calls. To cover an overrun
and continue the pending step, run e.g. `factory resume platform api LOCAL-001 --add-tokens 30000`.
The extension increases the original allowance. It does not repeat implementation.

- JSON goes to stdout. Launches announce log locations on stderr.
  Execution failures exit 1, blocked requests exit 2. Successful queries exit 0.
  During execution, `status` reports the run directory. Inspect
  `$root/$id/evidence/trace.json.codex-runs/*/{events.jsonl,stderr.log,result.json}`
  for either client and `$root/$id/evidence/check-*.log` for check output.
  Protect all records as sensitive data.
- Repeat an identical request to retrieve its state. Resume only the returned `next` action.
  Assignment IDs bind the root, configuration, task, paths and HEAD. Changed configuration
  or HEAD blocks an old launch. Each task has its own budget. An altered request is a new
  authorization decision. Missing usage, client failures, rejected reviews and
  failed checks stop execution. A pending operation without a live lock requires manual
  reconciliation. Preserve evidence and investigate possible effects before authorizing
  new work. There is no blind retry or automatic repair.
- A run lock serializes approvals. Factory checks state ownership and permissions, digests
  and the recorded decision before resuming. A failed preflight leaves the task paused.

## Configuration example

Use the trusted toolkit checkout and its Python 3.14 uv environment with `src` on
`PYTHONPATH`. The [fictional Factory](examples/factory/factory.yaml) delegates to a
[maintenance Team](examples/factory/maintenance/team.yaml). It restricts updates to dependency
changes under `packages`. [Alpha](examples/factory/maintenance/alpha.yaml) requires build and
unit checks with 12,000 tokens. [Beta](examples/factory/maintenance/beta.yaml) requires build and
integration checks with 24,000 tokens. Both inherit two attempts and independent verification.

```python
from pathlib import Path
from toolkit.factory import load_factory

# Example only, from a trusted checkout.
root = Path("docs/examples/factory").resolve()
factory = load_factory("factory.yaml", trusted_root=root)
alpha = factory.teams[0].projects[0]
assert alpha.policy.permits_path("packages/alpha/manifest")
print(factory.digest)
```

Run this example from the checkout root with the root Python 3.14 environment and
both PyYAML and jsonschema available. The expected digest is
`e3eafeaf43ae12cd1bab7500a1322dc98ebeeaaff3efd36fa0d11c11ea0a5d1d`.

## Validation pipeline

The loader applies the first three stages to each referenced file before using its fields.
It resolves parent policy before descending into children and returns only a complete tree.

| Stage | Responsibility |
| --- | --- |
| Trusted input | Python checks literal references, containment, file identity, cycles and size limits. |
| YAML | PyYAML composition and strict decoding enforce node limits, key uniqueness, tags and scalar spelling. |
| Draft 2020-12 | Each kind declares v1, required fields, closed objects, types, identifier and path syntax, list uniqueness, limits, operations, capabilities and required root controls. |
| Cross-file checks | Python resolves references and checks identities, repository ownership, provider category membership and Change Delivery roles. |
| Effective policy | Python checks narrowing, accumulates mandatory requirements and denials, normalizes scope and requires effective Project CI checks. |
| Result | Frozen models enforce immutable field types. The Factory digest covers the normalized tree. |

Schema validation cannot recover YAML syntax from decoded values. For example, JSON Schema
accepts integral numbers such as `1.0` as integers, while the decoder rejects this spelling.
Python also checks literal paths at filesystem and public policy boundaries, including calls
without a YAML document. Policy resolution checks the native capability vocabulary, ceilings
and mandatory controls on effective values. Direct model construction checks representation only.

## Local schemas and editor support

The trusted [v1 directory](../src/toolkit/factory/schemas/v1/) contains
[Factory](../src/toolkit/factory/schemas/v1/factory.json),
[Team](../src/toolkit/factory/schemas/v1/team.json) and
[Project](../src/toolkit/factory/schemas/v1/project.json) schemas.
Keep [common.json](../src/toolkit/factory/schemas/v1/common.json) alongside them.
The loader selects by expected kind and supports only version 1. A new version needs an explicit
loader change. On first use it checks the bundled schemas against the Draft 2020-12 metaschema,
checks their identifiers and converts allowlisted sibling references into local fragments.
Identifiers under `https://engineering-agent-skills.invalid/factory/v1/` are never fetched.
Unknown references fail closed. Protect these files with the rest of the checkout.

Use a YAML language server with Draft 2020-12 support for completion and inline diagnostics.
The examples use file-local comments so arbitrary Project filenames work without editor settings.
For your files, adjust the path relative to each YAML document, for example

```yaml
# yaml-language-server: $schema=../toolkit/src/toolkit/factory/schemas/v1/project.json
```

Alternatively associate each local schema with matching file patterns in your language server.
Use associations when checkout locations vary. Editor support for sibling references and large
integers varies. Run `load_factory` for authoritative checks. Comments never select runtime schemas
or affect the digest. A data property named `$schema` is rejected. Structural errors report the
first violation with file, expected kind, instance path and constraint, omitting input values.
Schema conformance establishes no provenance, provider authenticity, confinement or authorization.

## Input boundary

The operator supplies an absolute local directory and a relative Factory file. Protect the entire
snapshot, its parent directories and the toolkit checkout from changes during loading. Keep real
configuration outside candidate worktrees. The caller must establish provenance and owner access
before choosing the root. Anyone able to replace that root can replace the policy. There is no
search of candidate revisions, environment interpolation, command execution or credential lookup.

Resolve each child relative to its declaring file. Limit each path to 256 characters.
Use slash-separated literal components made of
ASCII letters, digits, underscores, periods and hyphens. Empty components, `.`, `..`, absolute
paths, URLs, symlinks and multiply linked files are forbidden. Require regular files inside the
root. Reject missing files, repeated files (including cycles), repeated IDs across the tree and
multiple projects claiming the same SCM provider and configured repository locator. Provider names
must identify stable trust domains. Detecting aliases across providers requires future integration.

Load at most 128 files of 64 KiB each. Each is one UTF-8 YAML document with at most 2,048 nodes
and depth 16. The loader composes safe nodes with the repository frontmatter resolver. It accepts
string keys, strings, unsigned canonical decimal integers, lists and mappings. Quote scalar IDs
that would resolve as numbers, booleans or null. Plain `on` stays a string. Explicit tags, anchors,
aliases (including recursion), merge keys, duplicate keys, unknown fields and duplicate list
members fail validation. Loading fails with `ValueError` before returning any partial tree.

## Version 1

Every file requires `schema_version: 1`, `kind`, `id` and a `policy` mapping. IDs and requirement
names match `[a-z0-9][a-z0-9._-]{0,127}`. Each kind also requires the following fields.

- `Factory` defines `providers` with separate `scm`, `ci` and `dependency` identity lists and
  references Team files in `teams`.
- `Team` lists nonempty Change Delivery `roles` and references Project files in `projects`.
  Roles identify existing briefs. They confer no execution authority.
- `Project` supplies an opaque `repository` locator and one provider ID for each of `scm`,
  `ci` and `dependency`. Configure a stable repository ID. The loader cannot authenticate it. Optional Project `execution` selects `manual` (default) or `automatic` and contributes to the digest.

## Policy resolution

Omitted child fields inherit. Explicit empty permission lists grant nothing. Empty additive lists
add nothing. Factory lists default to empty subject to the requirements below. Invalid widening
fails even when another restriction would prevent the action.

| Field | Rule |
| --- | --- |
| `operations` | Subset of effective parent operations. V1 recognizes `engineering`, `dependency-update` and `lockfile-refresh`. |
| `capabilities` | Subset of parent capabilities drawn from existing native Teams capability names. Actual client support must be checked later. |
| `denied_operations` | Union across levels. Remove denials from the local allowlist before inheritance. |
| `scope` | Each requested path must be an allowed parent path or descendant. Match case-sensitive whole components. No globs. |
| `denied_scope` | Union of excluded subtrees. Denials always win, including exclusions nested beneath an allowed path. |
| `max_tokens`, `max_attempts` | Required Factory ceilings from zero through 2^63 − 1. Children may keep or reduce each limit. Zero leaves no budget. |
| `verification`, `evidence`, `ci_checks` | Union per field. Factory requires `independent-verification` and nonempty evidence. Each resolved Project needs at least one CI check. |
| Provider identities | Only Factory defines trusted lists. Projects select by category. No child registry overrides. |

## Digest

The frozen Factory contains effective policies at all three levels, version and kind, identities,
trusted provider lists, role references and project bindings. Sort children by ID and set values
lexically. Collapse redundant descendant prefixes within each scope list and remove fully denied
allowances. Hash the UTF-8 encoding of compact, key-sorted JSON from the entire dataclass tree
with SHA-256. Paths to configuration files, comments, declaration order and redundant inherited
requirements have no effect. Changes to sibling projects also invalidate the Factory digest.

The digest identifies the effective configuration. Authorization comes from the operator.

## Dependabot workflow

The [GitHub example](examples/github/factory.yaml) selects [maintenance](examples/github/maintenance.yaml)
and [skills](examples/github/skills.yaml). Use this with the existing Dependabot Actions group in
`ih0r-d/skills`. Supply one open, non-draft, same-repository Dependabot PR against main. Pin the
numeric repository and Validate workflow IDs in trusted configuration. Independently establish
the PR number and full base and head SHAs. Factory accepts one direct child commit changing only
existing action pins in `.github/workflows/validate.yml`. Other updates require separate review.

The Validate push run must belong to Dependabot on that exact head. Both `static-checks` and
`validate (ubuntu-latest, 3.10)` must succeed once. Ambiguous runs, reruns, skipped jobs and
synthetic merge results block delivery. Inspect the action revisions independently before approval.

### Operator setup

- Run from a trusted checkout. Use a dedicated sandboxed Codex environment with a trusted PATH,
  HOME and CODEX_HOME, no external tools or repository credentials and protected state inaccessible
  to delegates. Factory passes only these environment variables and LANG. The operator must verify
  confinement and client settings before granting execution. See [authority](adr/003-authority.md).
- Use an absolute disposable workspace containing only the base workflow at its relative path.
  For Codex repository detection use a subdirectory of a clean disposable Git repository.
  Never run candidate scripts. Keep the private operator-owned 0700 state directory outside
  repositories and workspaces. Use the same directory on restart and preserve all reservations.
- For private reads or API rate limits pass a read-only GitHub token directly to `run`. Keep
  it out of the environment and trace. Set the client approval source to the real authorization
  record and include all other applicable Teams gates. Approval IDs bind inputs and cannot
  authenticate a caller. Only the trusted lead invokes this API.

With the operator values above, preview the assignment using Python from the root uv environment
with `PYTHONPATH=src`.

```python
from toolkit.factory import load_factory
from toolkit.factory.delivery import run

factory = load_factory("factory.yaml", trusted_root=config_root)
gate = dict(status="approved", action="dependency-update",
            scope=".github/workflows/validate.yml",
            target=f"1467313829/{number}/{base}/{head}", source=approval_record)
args = dict(factory=factory, team="maintenance", project="skills",
            repository="ih0r-d/skills", number=number, base=base, head=head,
            workspace=workspace, state=state, model=model,
            gates={"client-approval": gate})
preview = run(**args)
```

### Decisions and recovery

- Manual mode pauses before each delegation. After inspecting the preview pass
  `authorize=preview["preview"]["delegation_id"]` to `run(**args, ...)`. Inspect the implementation
  proposal and pass its `proposal_id` as `approve` to preview the read-only verifier.
  Authorize the verifier separately.
- Automatic mode accepts `authorize=preview["assignment"]` only after the lead grants both
  bounded launches and the intervening transition. It reproduces the pin edits, checks the
  workspace against the head bytes and dispatches a fresh verifier. There is no background worker.
- Both modes stop for independent confirmation. Verify the session and isolation externally.
  Supply the Teams `confirmation` mapping with `session`, `isolation` (`fresh-session`),
  `source` and `read_only_source`. Inspect the resulting proposal. For completion, repeat
  that confirmation with `approve` set to the exact completion proposal ID. A completed result
  identifies the reviewed PR, revisions, CI run and review. Only a human can decide to merge.
- Reinvoke with the same inputs and no decision to recover. Stop on exceptions, failed or
  blocked results, unknown usage, changed inputs or unfinished evidence. Reconcile before further
  action. Never delete evidence to force a retry. Teams limits attempts and accounts for reported
  usage after each call. Hard token caps require external enforcement.

Run `uv run --locked python -B -m unittest discover -s tests/specification -p test_factory_delivery.py -v`
for disposable integration tests with simulated GitHub reads and Codex events.
