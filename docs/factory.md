# Factory configuration and execution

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
`29be5c8bf6863bf18681ddb327bb487b9a0106e88ca11fc0d6785e06f3666e16`.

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
| `operations` | Subset of effective parent operations. V1 recognizes `dependency-update` and `lockfile-refresh` only. |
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
