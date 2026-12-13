# Packaging and artifact verification

Build portable ZIP artifacts from a local Git commit with a versioned `catalog.json`. The packager
reads the catalog and package blobs from the same commit, preserves Git file modes, and leaves
source packages and versions unchanged. Staged, unstaged, and untracked working-tree files are
excluded.

## Build an artifact batch

Choose a source revision and a dedicated directory for each batch. A ref such as `HEAD` resolves to
one commit. Pass the full commit ID when reproducing a build later. The default output is the
checkout's ignored `dist/` directory.

```sh
task package:toolkit -- --rev HEAD --output dist/toolkit
task package:skills -- --rev HEAD --skill implement --skill review-code --output dist/selected
task package:all -- --rev HEAD --output dist/all
task package:combined -- --rev HEAD --skill debug --output dist/combined
```

Use `--all-skills` with `package:combined` to build the toolkit and every standalone archive
together. The direct entrypoint is `python3 -B tooling/package_skills.py build MODE`, where `MODE`
is `toolkit`, `skills`, or `combined`. It takes the same `--rev`, `--output`, repeated `--skill`,
and `--all-skills` options. `package:all` supplies `--all-skills` for standalone packaging.

| Archive                              | Contents                                                                                                |
| ------------------------------------ | ------------------------------------------------------------------------------------------------------- |
| `engineering-agent-skills-0.1.0.zip` | The committed catalog and skill packages, plus any tracked `agents/` and `workflows/` trees at that revision. |
| `review-code-0.1.0.zip`              | `review-code/SKILL.md` and the complete standalone package under `review-code/`.                        |

These paths preserve nested references, scripts, assets, and any other tracked files in the skill
package. The toolkit omits checkout files such as repository tooling, tests, fixtures, and Git
metadata. The packager rejects unsafe or conflicting paths and nonregular package entries. It checks
required `SKILL.md` files and bundled resource links with the offline skill validator. The Agent
Skills specification gate covers full YAML frontmatter and belongs to source validation.

The writer uses ordered paths, stored ZIP members, a fixed timestamp of `1980-01-01 00:00:00`, and
Unix modes `0644` and `0755`. Standalone archives contain package bytes only. Provenance stays in
the batch manifest, so an unrelated commit can change the manifest while leaving an unchanged skill
ZIP byte-identical. A batch is staged before it replaces an empty output directory. Rebuilding an
identical batch is a no-op. A directory containing other files or different bytes requires a fresh
output path.

## Batch metadata

`manifest.json` contains the following fields.

| Field             | Meaning                                                                                                                             |
| ----------------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| `product`         | Product identifier from the catalog.                                                                                                |
| `mode`            | `toolkit`, `skills`, or `combined`.                                                                                                 |
| `source_revision` | Full resolved Git commit ID.                                                                                                        |
| `toolkit_version` | Present when the batch includes a toolkit archive.                                                                                  |
| `skills`          | Map of included skill IDs to exact versions. A toolkit or combined batch includes all toolkit skills here.                          |
| `artifacts`       | Ordered records with `filename`, `skill_id`, `size` in bytes, and `sha256` in hexadecimal. The toolkit record has `skill_id: null`. |

`SHA256SUMS` contains checksums for the ZIPs and manifest. The checksum file is omitted from its own
list. From inside a batch directory, verify the checksums with `shasum -a 256 -c SHA256SUMS` on
macOS or `sha256sum --check SHA256SUMS` on Linux.

## Verify and clean a batch

```sh
task package:verify -- --rev HEAD --output dist/combined
task package:clean -- --output dist/combined
```

The direct commands are `python3 -B tooling/package_skills.py verify --rev REV --output DIR` and
`python3 -B tooling/package_skills.py clean --output DIR`. Verification uses the explicitly selected
commit to check archive names, entries, exact blob contents, modes, versions, manifest, and
checksums. It reads ZIPs without extracting them and rejects duplicate paths, unexpected or missing
files, and noncanonical archive metadata. Cleanup removes the files of a complete verified batch and
leaves the output directory in place. A damaged batch or a directory with unrelated files needs
manual review.

SHA-256 detects changes when checked against a trusted digest. To verify correspondence to source,
use a trusted Git revision. Publisher authenticity requires trusted provenance beyond these
checksums.

## Use a bundled workflow

Keep the extracted toolkit together and pass the path to its workflow contract when opting in.
Start in a single session and load the relevant role and skill on demand. To try native
delegation, follow the workflow's optional adapter instructions. The skill installer continues
to manage skill directories only. Standalone skill ZIPs keep their existing layout.
[Portable change delivery workflow](../workflows/change-delivery/README.md)

The selected source commit determines the toolkit payload. Historical revisions without
`agents/` or `workflows/`, including published v0.3.0, keep the catalog-and-skills payload.
Existing archive records and digests cover all toolkit entries, including the optional adapters.

## Check release readiness separately

Artifact generation selects and archives committed files. Verification establishes integrity and
correspondence to the selected source. Release eligibility also depends on the source validation
gates, the applicable released baselines, and the publication policy.

Use `task version:check -- --rev REV` to inspect the same committed candidate. When published
baselines exist, pass `--toolkit-base REV`. Packaging can start from the first versioned commit,
before any tags exist. Historical v0.1.0 catalogs with skill version fields remain readable as
release baselines. [Versioning policy](versioning.md)

The release workflow verifies the chosen commit and toolkit batch before approved publication.
Native installation and distribution are planned for
[ih0r-d/marketplace](https://github.com/ih0r-d/marketplace). [Release workflow](releases.md) ·
[Repository architecture](architecture.md)
