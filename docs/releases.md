# Release workflow

Release preparation and publication use the protected GitHub Actions workflows and the unified
version in [`catalog.json`](../catalog.json). Local version and packaging checks work offline.
Hosted preparation and publication use the job's GitHub token.

## Prepare and merge

From protected `main`, run **Prepare release pull request** after push CI passes on the dispatch
commit. Choose **patch**, **minor** or **major** using the [versioning policy](versioning.md).
Choose **keep** when the catalog already contains the intended unpublished version.
The workflow verifies CI and derives the version from the catalog. It updates `catalog.json`,
the README, the changelog and `.codex-plugin/plugin.json` together in one preparation pull
request. Land reviewed distribution files on the source branch before preparation.

Under **Settings → Actions → General**, confirm GitHub Actions can create pull requests. A
preparation PR created or updated with the workflow token can show **Approve workflows to run**.
An authorized maintainer can approve those validation runs from the PR. Review the generated
metadata, notes, and required checks. Preparation replaces the verified bot branch under a Git
lease so the PR contains one commit. Check that the PR title, commit subject and final squash
subject all say `chore(release): prepare v<VERSION>` for the target catalog version before merging. The preparation diff
must remain based on the reviewed `main` commit. If `main` advances, prepare again for the new tip
after its push CI passes.
[GitHub token trigger rules](https://docs.github.com/en/actions/concepts/security/github_token#when-github_token-triggers-workflow-runs)

## Publish and approve

After merge, run **Publish verified release** from protected `main`, selecting the merged source
revision after its push CI passes. The workflow verifies those CI results, builds a reproducible
toolkit archive and checksums, and verifies the bundle before the protected
`release-publication` environment gate. Reviewers approve the environment after checking the
run summary, release notes and distribution decision. The approved job verifies exact-SHA CI
again before creating or updating any remote release state.

Regular pull request and push CI run on Ubuntu. Both release workflows consult GitHub Actions for
the latest `validate.yml` push run on `main` for the exact source SHA. The run must complete, and
`validate (ubuntu-latest, 3.10)` and `static-checks` must succeed in its latest attempt. Wait for
pending CI or resolve failures before retrying. If a partial rerun lacks evidence for either
required job, rerun all jobs in the source CI run. PR check results can refer to a different commit.
[GitHub workflow runs](https://docs.github.com/en/rest/actions/workflow-runs#list-workflow-runs-for-a-workflow) ·
[GitHub workflow jobs](https://docs.github.com/en/rest/actions/workflow-jobs#list-jobs-for-a-workflow-run-attempt)

After approval, the workflow creates the annotated `v<VERSION>` tag automatically and publishes the
release assets. It checks an existing tag before creation. Retries accept only the same tag target;
they never move an existing tag or rewrite a matching published release. Existing assets are checked
against their recorded sizes and digests before any retry upload. A conflicting or incomplete
immutable release stops for maintainer review.

Before enabling `RELEASE_PUBLICATION_ENABLED`, verify these hosted settings with a maintainer.

- The protected `main` rules require `validate (ubuntu-latest, 3.10)` and `static-checks`.
  The manual **Check macOS compatibility** workflow is optional.
- The `release-publication` environment is restricted to protected `main` and has required
  reviewers. Verify the required independent approval and the repository's bypass settings.
- The `v*` tag rules allow the publication token to create annotated tags while blocking updates
  and deletions. GitHub immutable releases are enabled.
- The maintainer has approved the distribution terms and payload described below.

GitHub stores an annotated tag object separately from its tag reference; the workflow creates both,
verifies the peeled commit, and reconciles a concurrent retry without moving an existing reference.
[Git annotated tags](https://git-scm.com/docs/git-tag) ·
[Create a tag object](https://docs.github.com/en/rest/git/tags#create-a-tag-object) ·
[Create a reference](https://docs.github.com/en/rest/git/refs#create-a-reference)

The publication workflow has read-only permissions while preparing artifacts and obtains
`contents: write` in its approved job. Checking repository-level immutability settings requires
administrative read access, so the maintainer checks those settings separately.
[GitHub deployment environments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments)
·
[Immutable releases](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases) ·
[Repository settings API](https://docs.github.com/en/rest/repos/repos#get-immutable-releases-settings-for-a-repository)

## Artifacts and retries

The toolkit ZIP, `manifest.json`, and `SHA256SUMS` are produced from one committed source revision.
The manifest records the unified version and source revision. ZIP generation is deterministic;
verification compares archive entries and file modes to committed Git blobs. `SHA256SUMS` detects
corruption and the workflow rechecks it before publication. Replace `MERGED_SHA` with the
approved commit and `BASELINE_TAG` with the explicitly selected published toolkit tag.

```sh
task package:toolkit -- --rev MERGED_SHA --output dist/release
task package:verify -- --rev MERGED_SHA --output dist/release
task version:check -- --rev MERGED_SHA --toolkit-base BASELINE_TAG
```

Publication is safe to retry. A successfully published immutable release is verified and left as-is.
If a run stops after tag creation, rerun the same source revision; the existing annotated tag must
still resolve to that revision. If GitHub metadata is unavailable or inconsistent, resolve that
state before retrying. Never reuse a tag for different contents.

A GitHub HTTP 502 during upload can leave an empty asset in state `starter`. The publisher stops
and preserves existing assets. A maintainer should verify the draft release ID, tag and source
SHA, then confirm the asset has the expected filename, state `starter` and size zero. Remove only
that confirmed empty draft asset, then rerun publication for the same SHA. Preserve uploaded
assets and stop for inspection if the release is published or any identity differs.
[GitHub release asset API](https://docs.github.com/en/rest/releases/assets#upload-a-release-asset)

## Distribution approval

A root `LICENSE` is optional for preparation and publication. Packaging includes it when
committed. Keep `RELEASE_PUBLICATION_ENABLED` disabled until maintainers confirm contributor
permissions, decide on redistribution terms and record approval for the reviewed source and payload.

The history review through `1cab29a` found one author identity on all changes under
`skills/`, `agents/` and `workflows/`. A second human identity added the initial README
in `039e623`. Automation changed release metadata and a CI action pin. Confirm authority
to license the retained contributions, including the initial skill set (`dd458c5`), any
material originating outside Git and any employer or client rights. Git authorship alone
cannot establish ownership.

The portable trees include technical references, a commit validation script, workflow
contracts and client configuration. The review found external documentation links and no
identified vendored library or upstream notice in those trees. Confirm the provenance of
any copied or adapted prose, examples, scripts and templates. Keep required attribution,
modification notices and upstream terms with the affected content. Promptfoo, the pinned
specification validator and their installed dependencies are outside the ZIP payloads.

Review applicable upstream terms. Add a root `NOTICE` only for applicable shared notices.
Check both [archive layouts](packaging.md#build-an-artifact-batch) against the approved
files and verify their checksums. GitHub publication includes only the toolkit ZIP,
manifest and checksums. Standalone ZIPs remain local packaging options.

## CHANGELOG and marketplace

[`CHANGELOG.md`](../CHANGELOG.md) is the single concise, toolkit-level history. It groups meaningful
user-facing changes under one version heading. Release notes use that section and add the source
revision and artifact verification instructions.

For reviewed release notes, add one bullet per user-facing change under `## Unreleased` on `main`,
including explicit breaking behavior where applicable. After publication, add the next
`## Unreleased` heading above the latest toolkit version heading and keep the previous preparation
metadata and release entries in place. Preparation verifies that the previous candidate was
published, promotes the new bullets into the selected version, and replaces the metadata.

With no Unreleased section, git-cliff renders the range from the verified published baseline using
the committed source configuration. The generated notes also list added and removed skill IDs when
the catalog changes. Review the output for meaningful changes and omit routine internal maintenance.
Correct the source inputs on `main` and rerun preparation after CI when the notes need edits.
Publication regenerates and checks the prepared section, so direct edits to generated notes fail
verification. Verified historical toolkit entries appear once, and published v0.1.0 artifacts and
standalone records keep their original identities.

Use `python3 -B tooling/changelog.py --rev SHA --check` to verify the working changelog against a
committed development changelog or a regenerated release candidate. When development notes retain a
preparation marker, the command verifies publication of the previous candidate.

Marketplace distribution for Codex and Claude Code is deferred. The Codex source manifest
is maintained for version consistency. There is no Claude Code plugin manifest in this checkout.
Future marketplace synchronization uses the published toolkit manifest and source revision as its inputs.
This repository does not write to or publish the external marketplace. Review marketplace source
references against the published tag and confirm the manifest's unified version before syncing.
[Marketplace](https://github.com/ih0r-d/marketplace) · [Packaging guide](packaging.md)

Run release regression coverage locally with
`uv run --locked python -B -m unittest discover -s tests -p 'test_release*.py' -v`.
These tests use disposable Git repositories and mocked GitHub operations. They do not publish a release.
