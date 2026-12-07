# Release workflow

Release preparation and publication use the protected GitHub Actions workflows and the unified
version in [`catalog.json`](../catalog.json). The local tools remain offline and do not require a
personal access token or GitHub CLI.

## Prepare and merge

From protected `main`, run **Prepare release pull request** after push CI passes on the dispatch
commit. It verifies those CI results, derives the next patch version, updates the unified catalog, generated README catalog, and
toolkit CHANGELOG, then opens or updates one preparation pull request. Review the release notes and
required checks, then merge the pull request through the normal protected branch process. For a
minor or major release, edit the unified version in the reviewed preparation change and keep the
CHANGELOG heading consistent.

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
corruption and the workflow rechecks it before publication.

```sh
task package:toolkit -- --rev MERGED_SHA --output dist/release
task package:verify -- --rev MERGED_SHA --output dist/release
task version:check -- --rev MERGED_SHA --toolkit-base v0.1.0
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

Publication is blocked pending a maintainer decision on the license or other distribution
terms, contributor permissions and applicable notices. Record the approval and specify which
files must accompany toolkit and standalone ZIPs. If notices must ship, implement and verify that
payload in the candidate before approval. The current archive layout contains the catalog and
skill packages for the toolkit and the individual skill package for standalones. A repository-root
notice alone would not appear in either archive.
[Packaging contents](packaging.md#build-an-artifact-batch)

## CHANGELOG and marketplace

[`CHANGELOG.md`](../CHANGELOG.md) is the single concise, toolkit-level history. It groups meaningful
user-facing changes under one version heading. Release notes use that section and add the source
revision and artifact verification instructions. Internal maintenance details and per-skill release
descriptions are excluded from future entries. Existing standalone v0.1.0 records remain verifiable
as historical releases, while future versions use only `v<VERSION>`.

Marketplace synchronization uses the published toolkit manifest and source revision as its inputs.
This repository does not write to or publish the external marketplace. Review marketplace source
references against the published tag and confirm the manifest's unified version before syncing.
[Marketplace](https://github.com/ih0r-d/marketplace) · [Packaging guide](packaging.md)

Run release regression coverage locally with
`python3 -B -m unittest discover -s tests -p 'test_release*.py' -v`. These tests use disposable Git
repositories and mocked GitHub operations; they do not publish a release.
