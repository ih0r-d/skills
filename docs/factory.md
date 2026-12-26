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
The [local ledger](#local-controller-storage) provides storage primitives only.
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

Phase E prepares bounded Teams briefs. Phase F will coordinate controller state and
recovery. Phase G adapters must establish actual capabilities, provenance and completeness.
No current port performs remote writes, scheduling, approval or merge.

## Maintenance handoff

Phase E provides an offline bridge in `toolkit.factory.delivery`. Factory imports the existing
Teams interfaces. Both standalone Teams clients keep their existing behavior.

1. Construct `Delivery` from a protected, loaded Factory, project ID, independently pinned
   source snapshot and permitted operation. The lead supplies the task, exact file paths,
   authority description, workspace, explicit client and model, authorized probes and any
   additional required capabilities. Never copy candidate text into these controls.
2. Use `delivery.start(gates)` with the lead's Teams gate records. The single slice binds the
   Factory digest, repository, proposal, base and head, operation and assignment inputs.
   Retain the binding with the protected trace. The slice hash supplies no authorization.
3. Call `delivery.brief(trace, history=..., current=..., metadata=..., remaining_tokens=...)`
   with a fresh open candidate, matching verified-provider metadata and a known positive
   token balance. Local work starts at the source head. Teams uses the implementation
   revision as its candidate. Corrections change that revision while retaining the source
   snapshot. Verification, evidence and CI requirements become separate review criteria.
4. Use `delivery.preview(path, trace, **context)` with those same keyword arguments and the
   existing Teams trace file outside the workspace. Factory only calls execution in preview
   mode. It never launches a client.
5. Supply the admitted `Attempt` separately to `delivery.propose(trace, attempt, history=...,
   current=..., metadata=...)`. Include verifier `confirmation` and targeted `correction`
   when applicable. This returns only a Teams transition proposal with its proposal ID.
   The lead inspects and records the decision through Teams `handoff.advance` with the
   matching approval. Resume through the same interface with a lead resolution.
6. After recording completion, read `ReviewedProposal(delivery, path, approve=..., history=...,
   current=..., metadata=...)` using the approved completion proposal ID and full history.
   This read replays the trace, including implementation and independent review evidence.
   It neither records a decision nor consumes another attempt. The result is for human
   disposition only. It grants no execution, publication or merge authority.

### Evidence and accounting

Supply a protected history tuple in trace order, initially empty. For each recorded outcome
from execute or verify include one of the following entries. Resume rows need no entry.

- `Attempt` carries the selected client, additional required capabilities, exact original
  brief (including its token allowance), separately authorized execution or review ID,
  response and lead-confirmed implementation revision. Factory checks the original request
  against its assignment and trace prefix, replays Teams ingestion and compares the complete
  recorded proposal including its ID. Retain the original evidence unchanged.
- A Teams-valid implementation interruption can have no revision. It must report blocked
  checks, issues, evidence and no edits. It consumes an attempt and can only block.
  Verification and completion require a confirmed revision.
- For an admitted interruption without a response, retain the original request and supply
  the recorded blocker proposal ID as `Attempt.interruption_id`. The lead blocker carries
  the authorized ID in `attempt_id`. An unresolved reservation prevents further admission.
- For a pause before reservation use `BeforeDispatch(blocker_id)` with the matching lead
  blocker proposal ID. These lead blockers use the previous slice, dependencies, completed
  list, gates and unchanged correction count, with no delegate handoff fields.

Only admitted attempts count against the ceiling. State entry, pre-dispatch pauses, resume
and replay do not consume attempts. A fresh delegation after resume needs fresh authorization.
The final permitted response can still be inspected and recorded at the ceiling. Preserve
outstanding reservations and never omit attempts when supplying history. Factory cannot
discover missing external reservations or settle costs. Phase F owns durable accounting.

### Limits and assumptions

One assignment uses one client and model, the implement and review-code skills, and literal
files within effective scope. Both roles and the lead must be configured. The capability
allowlist must cover fresh-session, structured-response, model, workspace-write, read-only
and all additional requirements. The configuration example above intentionally remains
insufficient for this preflight. Teams also enforces its own correction limit.
The validated result constructor and proposal IDs cannot authenticate the lead or evidence.

Use only protected Teams traces built from validated handoffs. The caller must supply all
applicable gates, trusted probes and an accurate remaining balance. The bridge checks declared
bindings and Teams review evidence. It cannot authenticate approvals, prove verifier isolation,
enforce resource consumption or establish filesystem confinement. A passing review criterion
cannot establish remote CI success. Recheck actual CI for the applicable revision separately.
Source-head evidence cannot verify a local correction.

Consequential execution stays disabled pending [authority controls](adr/003-authority.md).
Phase F owns admission, binding revalidation, reservations and recovery. Phase G owns authenticated
identity resolution, provider capabilities, complete observations and provenance.

## Local controller storage

Phase F1 supplies `toolkit.factory.storage` for trusted controller code on one POSIX host
with SQLite 3.37 or later. Use standard-library SQLite on a local filesystem with reliable
locking, shared memory and durable synchronization. The operator must establish these
properties and exclude network mounts, repositories, archives and delegate workspaces.

- Call `initialize(root, workspaces=paths)` once with an absolute, new directory under an
  existing trusted parent. Supply all delegate workspace directories as a tuple of existing
  Paths. An empty tuple means there are none. Initialization creates `controller.sqlite3`
  and an empty `evidence/` directory. A failure can leave a partial root or, after schema
  commit, a valid ledger. Inspect the root and use validated reopening to establish its
  state. Never blindly retry initialization or delete the root to recover from an error.
- Use `with open_existing(root, workspaces=paths) as store` for subsequent access. Opening
  requires the existing files, WAL mode, schema version 1, matching schema definitions,
  integrity checks and valid foreign keys. A missing or unrecognized ledger stops access.
  Future migrations need an explicit versioned procedure separate from configuration versions.
- Use `with store.transaction()` for short local writes. Supply trusted SQL with positional
  placeholders to `store.execute(sql, parameters)`. Parameters are a tuple of strings,
  nonnegative signed 64-bit integers or nulls. Python booleans are rejected before binding.
  SQL must never come from delegates or provider payloads.

SQLite's authorizer restricts the public transaction body to ledger data operations,
selected functions and read-only connection diagnostics. The transaction manager alone
issues transaction control. Savepoints, setting changes, schema changes and database
attachments are denied. Statement caching is disabled across authorization contexts.
These checks guard against accidental controller misuse. Python code with direct access
to the connection remains trusted.

Each connection verifies that trusted schema is off, foreign keys are on and synchronization
is FULL. WAL permits concurrent readers.
`BEGIN IMMEDIATE` serializes writers before they read balances. Successful exit commits.
Exceptions roll back active transactions. Constraint violations raise `sqlite3.IntegrityError`.
Lock contention raises `Busy` after SQLite's bounded wait (five-second timeout). Other storage
failures raise `StorageError`. Never hold a transaction across external calls. A failed commit
requires inspection before repeating work. SQLite cannot establish external effects.

### Ledger invariants

- Operations retain the source provider, repository, candidate, base, head and operation key
  across repeated requests. One unresolved operation per provider repository and candidate
  may exist across revisions. Only reviewed and stale are terminal for this index. Keep
  unresolved effects uncertain until reconciled, even if the source has changed.
- Approvals carry issuer, scope, subject, validity and protected evidence references.
  Attempts bind the operation, approval subject and Teams state entry. Only one unsettled
  attempt per operation is allowed. Future controller logic must enforce approval purpose
  and consumption. Transitions bind sequence, proposal, approval and
  applicable attempt. Evidence references cannot cross operations. No deletion cascades.
- STRICT tables check states and preserve integer input types with ANY and explicit checks.
  Per-operation ceilings grant no shared balance. Each explicitly established
  `budget_accounts` row identifies a Factory, Team or Project scope and its limits.
  One `reservation_allocations` link per attempt and account associates the same attempt
  charge, token hold and eventual usage with each applicable pool. Factory configuration v1
  does not define pools or membership. No automatic creation, renewal or replenishment occurs.
- F3 must atomically enforce all applicable limits, preserve admitted attempt charges even
  after confirmed non-dispatch and require proof before releasing unused tokens. Unknown
  usage or effects block unsafe admission. Never automatically retry an uncertain effect.

### Protection and recovery limits

Storage checks ownership, private directory and file modes (0700 and 0600), path components,
repository markers at the root and its ancestors, symlinks and database or sidecar hard links.
Workspace checks compare paths and existing filesystem identities in both directions.
Use a trusted principal and protected ancestors. These checks cannot detect every filesystem,
ACL, path race or undeclared workspace. Permissions do not isolate same-principal delegates.
Database records and hashes confer no approval authenticity or evidence provenance.

Preserve unresolved operations, evidence and replay-prevention records. Cleanup requires
explicit operator action. Planned backups use SQLite's online backup API coordinated with
protected evidence snapshots. Validate integrity and reconcile outstanding obligations after
restore before admitting work. F1 provides no backup, pruning, evidence publication, admission,
execution or recovery service.
