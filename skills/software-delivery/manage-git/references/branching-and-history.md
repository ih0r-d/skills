# Branching and history workflows

Load when selecting a branch model or worktree, integrating a change, resolving a conflict, or
maintaining release lines. Follow the repository's documented policy and hosting protections.

## Choose the local model

- Prefer the strategy already used by the repository. Trunk-based workflows keep integration
  frequent and branches short-lived; they rely on fast validation and can use feature flags for
  incomplete work.
- GitFlow-style long-lived development, release, and hotfix branches can suit repositories that
  support parallel release trains, but increase merge and maintenance work. Use them only when
  release ownership and branch lifecycle are explicit.
- Feature branches and pull requests are a collaboration mechanism, not a complete release strategy.
  Check how default-branch protection, required checks, and release automation interact with the
  chosen pattern.

## Isolate authorized work in a worktree

Prefer the current working tree. Use a separate worktree when isolation has a concrete benefit
and creation is explicitly authorized. Before creation, resolve the destination on the filesystem
and stop before creating the worktree if the path exists, including an empty directory. Confirm
branch ownership, the approved base commit, and the integration target and owner. Stop on a
mismatch or ambiguity. Before editing, verify the new worktree's path, branch, HEAD and local
state. Preserve unrelated changes in other trees.

Inspect the scoped delta. Immediately before authorized integration, confirm the intended target
branch and that its current working-tree state allows integration without disturbing local work.
Rerun affected checks on the integrated revision. Before authorized removal, check both
working-tree changes and commits still outside the intended target. A clean tree can contain
unintegrated commits. Retain the worktree if either check finds outstanding work.

## Integrate changes safely

- Merge preserves branch topology and is appropriate when the repository records integration
  history. Rebase replays commits onto a new base and changes their IDs; use it for
  private/unpublished work when policy permits, never as a silent rewrite of shared history.
- Cherry-pick creates a new commit applying a selected change. Use it for a deliberate backport or
  isolated fix, then record the source commit and verify the target branch's behavior. It does not
  automatically keep the branches synchronized.
- Resolve conflicts using surrounding invariants and tests, not a blanket "ours" or "theirs" choice.
  Inspect the full resolved diff and rerun checks for the affected contracts.
- Prefer a revert commit to undo a change already shared through protected history. Reverting a
  merge requires selecting the mainline parent and can affect future merges; inspect history and
  repository guidance first.
- Before creating a release or hotfix branch, confirm supported lines, branch naming, ownership, and
  backport policy with the repository's release process.

## Pull request readiness

Check intended base branch, commit scope, task identifier rules, review state, required checks,
generated files, and migration or release notes. A green local check does not satisfy hosted
required checks. Do not bypass protection or rewrite shared history to make a branch appear ready.

Sources: [Git branching](https://git-scm.com/book/en/v2/Git-Branching-Branching-Workflows),
[Git merge](https://git-scm.com/docs/git-merge), [Git rebase](https://git-scm.com/docs/git-rebase)
