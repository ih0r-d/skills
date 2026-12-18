# Documentation as Code

Use the project's versioned source, generator configuration and release manifest as primary
evidence. Trace one affected claim through the following checks.

1. Identify the audience, owner, supported branch or release and exact source revision. Trace inputs
   such as schemas, code, includes, templates and overrides in their effective order. Record the
   generator, plugin and tool versions, invocation, working directory, output paths, generated
   boundaries and navigation entry. Resolve conflicting sources before editing.
2. Compare the affected output with the authoritative contract, including defaults and examples. A
   current revision stamp can accompany stale content when an included schema changed. An older
   release page may correctly differ from the default branch. Check the intended release.
3. When permitted, reproduce the existing generation command in an isolated copy with matching
   inputs and versions. Inspect side effects first. Start with an empty output directory or use the
   project's clean generation procedure in the disposable copy. Preserve hand-written inputs and
   mixed pages. Compare the complete generated inventory and content with the checked-in baseline,
   including new and obsolete files. An incremental run can leave pages from removed inputs
   untouched. If a clean comparison is unsafe or unavailable, report obsolete output as unverified.
   Investigate timestamps, ordering and environment differences before dismissing noise. Never
   discard unexplained differences.
4. In review or verification, leave the checkout untouched. If regeneration is unavailable or
   unsafe, report the specific gap and continue static checks. In an authorized fix, correct the
   owning source, regenerate only approved outputs and verify the diff preserves manual sections. If
   only the output is stale, avoid changing correct source or hand-patching a generated region.
5. Use available project checks for formatting, local paths, rendered fragments, navigation,
   diagrams, snippets and site output. Check versioned URLs and case sensitivity. Separate remote
   reachability from local resolution. Block checks requiring unapproved downloads, service access
   or publication. A successful site build alone cannot establish accuracy.

For projects using Git, [directory comparisons](https://git-scm.com/docs/git-diff) with `--no-index`
report differences with exit status 1. Inspect the diff before classifying drift.
