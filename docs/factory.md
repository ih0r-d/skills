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

Run this example from the checkout root with the root Python 3.14 environment and
both PyYAML and jsonschema available. The expected digest is
`aa682542765936396f09085d950d7cb434356c4ccb11e4ca1854fbb9ca1ba323`.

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
  `ci` and `dependency`. Configure a stable repository ID. The loader cannot authenticate it.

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
SQLite coordination remains future work.
Authorization, protected evidence, credentials, independent verification execution, isolation,
shared reservations and remote reconciliation remain outside this loader.

## Provider ports

[ADR 002](adr/002-factory.md#provider-composition) defines the composition boundary.
Import the contracts from `toolkit.factory.providers`. The caller supplies one implementation
per category. There is no adapter lookup in YAML. For example, given injected implementations
and a loaded Project, this read checks declarations and resolves its configured locator.

```python
from toolkit.factory.providers import Operation, Ports

ports = Ports(scm, ci, dependency)
ports.require(project, Operation.DEPENDENCY_UPDATE)
repository = ports.scm.resolve(project.repository)
```

`Ports.require` compares each category and configured name, requires candidate and changed-path
reads, CI observations and support for the requested dependency operation. A binding mismatch
raises `ValueError`. Check effective policy separately. These declarations neither authenticate
providers nor authorize work. Provider capabilities are separate from native Teams capabilities.

| Port | Read contract |
| --- | --- |
| `SCM` | Resolve a locator, enumerate candidate IDs, read current lifecycle and revisions, return all paths changed between those revisions including deletions and both rename paths. |
| `CI` | Return observations for the requested checks with execution IDs, actual tested revisions, status, conclusion and optional opaque evidence references. |
| `Dependency` | Describe a snapshot's dependency update or lockfile refresh, optional dependency or group, opaque current and proposed versions, and metadata provenance. |

A `ProviderId` pairs category with configured trust domain. A `RepositoryId` adds an SCM-issued
stable ID. A `CandidateId` adds a repository-local proposal ID that survives new revisions.
A `Snapshot` binds that candidate to immutable base and head object IDs of no prescribed format.
Names, URLs and moving branches cannot substitute for those IDs. Future adapters must verify
the configured repository binding against trusted identity data. Consumers must compare returned
identities and snapshots with their requests and recheck current state before effects or handoff.
An unknown lifecycle cannot establish eligibility. Treat returned paths as untrusted metadata.

Only authenticated provider metadata can be classified as `VERIFIED_PROVIDER`. Titles, labels,
author names and descriptions remain untrusted. Unknown provenance cannot establish authenticity.
Even verified metadata supplies no permission. Unsupported operations fail explicitly.

### CI freshness

Resolve every configured check through a trusted mapping to a `CheckId` containing the expected
CI provider, workflow ID and stable job ID. Block unresolved or ambiguous mappings. Display
names may repeat. Given a trusted snapshot and the complete tuple of required identities:

```python
from toolkit.factory.providers import checks_pass

observations = ports.ci.observe(snapshot, required)
passed = checks_pass(snapshot, required, observations)
```

Only a nonempty, unique set with exactly one completed success per check passes. Pending,
running, absent, skipped, cancelled, failed and unknown results fail. Extra observations,
ambiguous reruns, different snapshots and synthetic merge revisions also fail. Report the
actual tested revision separately from the requested head. Never fill missing provenance
from the request. Revalidate freshness at handoff. CI alone cannot satisfy independent verification.

### Failure handling

Adapters must return complete reads or raise `ProviderError` with a fixed `Failure` code.
Never substitute empty results for partial retrieval. Suppress underlying exception chains
and keep credentials, payloads and raw diagnostics out of errors and evidence references.

- Unsupported requests and missing declared capabilities block dispatch.
- Authentication, forbidden access, missing resources and permanent failures require correction.
- Unavailability, rate limits and transient failures convey no retry permission.
- Stale revisions and conflicts require fresh state and renewed checks.
- Unknown or ambiguous outcomes block progress. If a future write might have taken effect,
  reconcile against durable intent and provider state before any retry, including after timeouts
  or interrupted responses. Escalate unresolved effects for human review.

Phase E will pass bounded work to Agent Teams. Phase F will coordinate controller state and
recovery. Phase G adapters must establish actual capabilities, provenance and completeness.
No current port performs remote writes, scheduling, approval or merge.
