# Unified versioning

[`catalog.json`](../catalog.json) is the sole authoritative release version source. Its root
`version` applies to the toolkit and every skill. Skill entries contain stable IDs only. Packages
and manifests derive their version from the committed root value; no skill has an independent
version or release tag.

Use stable `MAJOR.MINOR.PATCH` values without a `v` prefix. During `0.x`, patch releases contain
compatible corrections and smaller improvements, minor releases add substantial capabilities or make
incompatible changes, and major releases mark an approved stable-contract transition. Run
`task version` to show the current development version. [Semantic Versioning](https://semver.org/) ·
[Agent Skills specification](https://agentskills.io/specification)

```sh
task version
task version:check
task version:diff -- --base HEAD
task version:bump -- patch --dry-run
```

`version:bump` edits only the root version. The [release workflow](releases.md) updates the catalog,
README, changelog and Codex plugin manifest together and handles tag creation after approval.

`version:diff` compares committed package blobs with the current working tree. It detects additions,
removals, moves and changes to nested files or executable bits. `version:check` checks catalog
layout and, when passed `--toolkit-base REV`, checks the candidate against a committed toolkit
release baseline. Changes to distributed roles, workflows or adapters also require a new toolkit
version after publication. Shared `LICENSE` and `NOTICE` changes affect the toolkit and every
standalone archive. Local version inspection requires neither a GitHub token nor the GitHub
CLI. [Packaging and artifact verification](packaging.md) · [Release workflow](releases.md)

Preparation derives the [plugin manifest](../.codex-plugin/plugin.json) version from the catalog.
Publication verifies the generated metadata. [Marketplace distribution](releases.md#changelog-and-marketplace)
is deferred.

## Historical compatibility

Previously published v0.1.0 artifacts keep their original bytes and release identities. Historical
catalogs that include a matching version on every skill remain readable as baselines. Current
catalog validation rejects per-skill versions. This keeps old archives verifiable without carrying
independent skill version management into new releases.
