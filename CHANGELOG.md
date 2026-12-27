# Changelog

<!-- release-preparation-v1 {"baselines":{"analyze-incident/v0.1.0":"d0862b67c150ace89687ff1d1cde65f0defcdf0f","analyze-performance/v0.1.0":"d0862b67c150ace89687ff1d1cde65f0defcdf0f","clarify-requirements/v0.1.0":"d0862b67c150ace89687ff1d1cde65f0defcdf0f","debug/v0.1.0":"d0862b67c150ace89687ff1d1cde65f0defcdf0f","deploy/v0.1.0":"d0862b67c150ace89687ff1d1cde65f0defcdf0f","design-system/v0.1.0":"d0862b67c150ace89687ff1d1cde65f0defcdf0f","handoff/v0.1.0":"d0862b67c150ace89687ff1d1cde65f0defcdf0f","implement/v0.1.0":"d0862b67c150ace89687ff1d1cde65f0defcdf0f","maintain-build/v0.1.0":"d0862b67c150ace89687ff1d1cde65f0defcdf0f","maintain-containers/v0.1.0":"d0862b67c150ace89687ff1d1cde65f0defcdf0f","manage-ci-cd/v0.1.0":"d0862b67c150ace89687ff1d1cde65f0defcdf0f","manage-git/v0.1.0":"d0862b67c150ace89687ff1d1cde65f0defcdf0f","plan-work/v0.1.0":"d0862b67c150ace89687ff1d1cde65f0defcdf0f","refactor-code/v0.1.0":"d0862b67c150ace89687ff1d1cde65f0defcdf0f","release-software/v0.1.0":"d0862b67c150ace89687ff1d1cde65f0defcdf0f","review-architecture/v0.1.0":"d0862b67c150ace89687ff1d1cde65f0defcdf0f","review-code/v0.1.0":"d0862b67c150ace89687ff1d1cde65f0defcdf0f","review-security/v0.1.0":"d0862b67c150ace89687ff1d1cde65f0defcdf0f","test-code/v0.1.0":"d0862b67c150ace89687ff1d1cde65f0defcdf0f","v0.1.0":"d0862b67c150ace89687ff1d1cde65f0defcdf0f","v0.2.0":"7c46506fadbb188cf3b54640c92b2ea240395ac0","v0.3.0":"1a4d873712a6aa83e52c16a5b75279f2849ede70","write-docs/v0.1.0":"d0862b67c150ace89687ff1d1cde65f0defcdf0f","write-spec/v0.1.0":"d0862b67c150ace89687ff1d1cde65f0defcdf0f"},"source":"df8abc721b375042f916093b6f99ae8a70848044","versions":{"toolkit":"0.6.1"}} -->

This file records concise, user-facing toolkit changes by release.

## Unreleased

- Install the Factory CLI to run scoped local changes in isolated Git worktrees, review results
  and resume interrupted checks with named Teams and Projects.
- Keep release preparation titles and commit subjects aligned when reusing the bot branch.

## v0.6.1

- Coordinate one approved change across fresh Codex sessions from a source checkout. Review
  each delegation, resume from saved evidence and account for reported tokens across roles.
- Replay verifier evidence offline with optional Promptfoo tooling. Live rubric grading
  requires separate disclosure and cost approval.
- Include root `LICENSE` and `NOTICE` files in toolkit and standalone skill ZIPs when present.
- Synchronize the Codex plugin version with the catalog during release preparation.
- Add a portable change-delivery workflow with lead, implementer, and verifier roles. Run approved
  small edits in one session and use explicit approval, verification, and correction limits for
  consequential changes.
- Resume interrupted work from project records, preserving pending approvals and completed side
  effects while rechecking evidence for changed candidates.
- Offer optional native verifier delegation in Codex CLI. The Claude Code adapter is experimental.
  Claude Code users can use the portable workflow.
- Bundle workflows, roles, and optional adapters in the toolkit ZIP while preserving standalone
  installation and packaging for individual skills.
- Review infrastructure changes and drift with `manage-infrastructure`, including Terraform plans
  and Azure resource identity. Local definition edits require an explicit request.
- Check infrastructure design, security, tests, CI approvals and GitOps reconciliation with the
  existing architecture, testing and delivery skills.
- Check generated documentation, diagrams and runbooks with `write-docs`.

### Added skills

- `manage-infrastructure`

## v0.3.0

- Trace consequential changes to downstream consumers and verify their public contracts.
- Verify consequential acceptance independently and set clear limits for correction and rechecks.
- Prefer existing project and platform capabilities, and record when significant deferred
  limitations should be revisited.
- Resume interrupted work from existing project records and rerun checks whose inputs changed.
- Delegate when parallel work or independent review justifies the coordination, with clear
  ownership of integration and verification.
- Verify worktree bases, paths, and integration targets before making authorized Git changes.

## v0.2.0

- Adapt specification, task sizing, and test-first verification to the risk and scope of a change.
- Trace acceptance criteria to public behavior and observed checks, including UI states,
  accessibility evidence, and CLI diagnostics.
- Resume eligible work from existing project evidence and refresh only the affected architecture
  context while preserving system-wide review coverage.
- Compare workflow outcomes against explicit revisions with offline probes for recovery and
  boundary behavior.
- Choose a patch, minor, or major release in the existing preparation workflow. Publication
  rechecks required CI for the exact candidate and uses reproducible, reviewed release notes.

### Added skills

- `bootstrap-project`
- `prototype`

## v0.1.0

- Established 21 standalone engineering skills across six categories, with stable IDs and linked,
  task-specific references.
- Added Codex and Claude Code installation support for user and project scopes, with copy and
  relative symlink modes.
- Added specification, catalog, packaging, security, and evaluation checks for repeatable skill
  maintenance.
- Consolidated engineering guidance around requirements, implementation, and verification.
