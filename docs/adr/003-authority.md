# ADR 003 — Authorization, execution and evidence

**Proposed** — Phase A.2 Critical and High findings translated into admission and recovery
requirements for [Factory](002-factory.md). These are design conditions, not guarantees of the
current clients. Require demonstrated controls before enabling consequential operations.

Phase B supplies a [normalized policy digest](../factory.md#digest) for future binding.
Phase D supplies identity and revision fields for these bindings. Include the trusted provider
identities, candidate ID and applicable verification requirements in future approval. Authenticate
provider responses and pin the resolved repository independently of the configured locator.
The loader assumes a protected snapshot. It cannot authenticate the snapshot or issue approval.

## Conditions the controller can enforce

- Bind approval to immutable repository identity, base and candidate object IDs, operation, allowed
  paths, capabilities, budget, trusted configuration digest and validity window. Verify provenance
  against an operator-controlled trust root. Recheck before each effect. Invalidate stale approvals
  on drift. Require conditional writes where races matter or block the operation.
- Accept CI evidence only from the expected provider, repository, trusted workflow and required
  checks for the exact authorized revision. Distinguish head and synthetic merge revisions. Reject
  missing, stale, skipped or mismatched evidence. Revalidate at handoff.
- Require independent verification against the same candidate and protected inputs. Separate
  verifier authority from the author, prevent author-written verdicts and preserve dissent. A second
  prompt alone provides no independence. Withhold merge permissions from automation. Require human
  merge authority and independently enforced repository protections.
- Atomically reserve worst-case enforceable costs and attempts before dispatch. Use a unique
  operation key across retries and a separate attempt ID. Record completion and settle actual usage
  transactionally. Retain uncertain reservations after interruption. Post-run token counters detect
  overspend only after execution. Without a provider-enforced bound, refuse work requiring a hard
  cap.
- Record durable intent and provider idempotency keys where supported. Query for prior effects
  before retrying. Local uniqueness prevents duplicate admission only. An ambiguous timeout requires
  reconciliation or human resolution, never blind replay.

## Controls requiring external enforcement

- Treat source, issue text, dependency metadata, logs and model output as untrusted data. Keep
  authorization outside prompts. Validate structured requests against the approved operation.
  Delimiters and injection warnings reduce risk but cannot constrain tool authority.
- Use scoped short-lived credentials in trusted provider processes. Pass only allowlisted
  environment variables, executable paths, arguments and descriptors to subprocesses. Keep
  credentials out of worktrees, prompts, child environments and logs. Redaction is best effort.
- Workspace write flags and path checks express intent. Require verified OS or sandbox confinement
  for restricted filesystem and network access, including symlink escapes. Deny execution if a
  required isolation capability is unavailable.
- Write evidence through a trusted owner outside the writable workspace. Protect provenance,
  revision, attempt, content digests and verdicts with an independently protected manifest. Verify
  integrity before resume, verification and handoff. Quarantine missing or altered records. Hashes
  stored beside attacker-writable data cannot establish authenticity.

Before adoption, require offline denial and recovery tests for revision changes, forged
configuration, wrong-revision CI, leaked environment sentinels, unavailable confinement,
simultaneous reservations, crashes around remote writes, tampered evidence and self-verification.
Verify external controls separately before claiming enforcement.
