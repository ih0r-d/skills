# Offline Factory configuration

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
multiple projects claiming the same SCM provider and immutable repository ID. Provider names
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
- `Project` binds an opaque immutable `repository` ID and one provider ID for each of `scm`,
  `ci` and `dependency`. The caller must supply immutable identities. No lookup verifies them.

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

The digest alone grants no authority. [ADR 003](adr/003-authority.md) requires future approval to
bind it to immutable repository identity, base and candidate revisions, operation and modification
scope. No merge grant or independent verification bypass exists in the model. Lexical path checks
and workspace permissions cannot establish confinement. Token limits cannot enforce runtime usage.
Phase C adds schema validation, Phase D provider contracts and Phase F SQLite coordination.
Authorization, protected evidence, credentials, independent verification execution, isolation,
shared reservations and remote reconciliation remain outside this loader.
