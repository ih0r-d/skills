---
name: manage-git
description: Plan or perform scoped Git workflows, atomic commits, Conventional Commits, task identifiers, branches, pull requests, and conflict resolution. Use for repository history and change organization.
---

# Manage Git

## Workflow

1. Inspect repository instructions, current branch, status, staged diff, and relevant history.
   Identify the requested Git operation and existing commit policy.
2. Separate unrelated changes and propose atomic commit boundaries. Inspect both staged and unstaged
   changes before staging anything.
3. When preparing a commit, use the repository's format or default to Conventional Commits.
   Load the commit conventions reference for decisions about types, scopes, or task identifiers.
4. Execute only the authorized operations. When staging or committing, limit the scope to intended
   paths or hunks, inspect the staged diff and run applicable checks. For conflicts, preserve both
   sides' intended behavior and verify the resolution.
5. Report actual commit hashes and remaining changes. Stop on failed hooks, ambiguous ownership, or
   unexpected history changes.

## Reference Selection

| Reference                                                    | Load when                                                                                     |
| ------------------------------------------------------------ | --------------------------------------------------------------------------------------------- |
| [Commit conventions](references/commit-conventions.md)       | A commit message needs guidance on types, scopes, or task identifiers.                        |
| [Branching and history](references/branching-and-history.md) | Selecting or reviewing branch, worktree, integration, or pull request workflows.              |

When preparing or reviewing a commit message, run
[the read-only validator](scripts/validate-commit.py) with the proposed message (`--message`) or
Git's message-file path. It checks structure; configure project-specific types or task IDs only when
the repository requires them. It never creates commits or installs hooks.

## Constraints

- Require authorization for the relevant operation before staging, committing, switching branches,
  creating or removing a worktree, merging, rebasing, pushing, tagging or changing remotes.
- Do not use destructive reset, forced checkout, force push, or bypass hooks as a default remedy.
- Preserve unrelated user changes and never include credentials or generated caches accidentally.
- Do not invent task IDs, claim checks passed without execution, or silently rewrite shared history.
- Keep release version selection and publication in release engineering.

## Expected Output

Provide the proposed or executed operation, commit message, included scope, checks, and resulting
Git state. Report unresolved conflicts or blockers.
