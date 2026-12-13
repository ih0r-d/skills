# Optional native verifier

Use one native verifier only when the lead has authorization and a separate context adds value.
Start with the [portable verifier brief](../../agents/verifier/ROLE.md). Send its path, the
candidate revision and relevant working-tree identity, criterion and artifact paths, one relevant
installed skill, and allowed probes or evidence paths. Let the verifier read those files and return
the result per criterion. The lead can use the brief and returned evidence without preloading the
verifier's references.

## Opt in from a toolkit snapshot

Use the project locations below in a trusted workspace. Check project and user agent inventories for
a conflicting `engineering-verifier` before copying. Preserve existing files and settings. The
adapters inherit the client's selected model. Their prompts reference the portable brief, which must
be readable from the review session. Skill discovery and permissions continue to follow the client
and project.

| Client                         | Copy as                                                                                                  | Invocation and effective boundary                                                                                                                                                                                                                                                                                           |
| ------------------------------ | -------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Codex CLI                      | [TOML adapter](../../agents/verifier/adapters/codex.toml) to `.codex/agents/engineering-verifier.toml`   | Explicitly ask Codex to delegate to the named custom agent and wait for its result. The child inherits the active sandbox and approvals. Use a read-only parent session or a separate read-only session if enforcement is required. [Codex subagents](https://learn.chatgpt.com/docs/agent-configuration/subagents)         |
| Claude Code CLI (experimental) | [Markdown adapter](../../agents/verifier/adapters/claude.md) to `.claude/agents/engineering-verifier.md` | Discovery was observed. Live delegation and tool enforcement still need verification. The adapter declares Read, Grep and Glob. Use portable verification for release-supported execution. [Claude Code subagents](https://code.claude.com/docs/en/sub-agents) · [Permissions](https://code.claude.com/docs/en/permissions) |

Thread separation and read-only controls establish different boundaries from context isolation. In
the Codex smoke below, the child trace included earlier results from the lead's file reads. A short
brief alone cannot establish which earlier material reached the verifier. When project policy
requires a clean context, confirm isolation for the chosen invocation or use an authorized fresh
read-only session with the approved criteria and candidate paths. Withhold the implementation
verdict until observations are recorded. Leave the criterion blocked if the required review is
unavailable. Otherwise use [portable verification](README.md) when delegation is unavailable and
label it same-session.

## Local smoke evidence

Use the AM-1 fixture under `evals/fixtures/refactoring/` in the source checkout. Work in a
disposable workspace. Install the selected skill there and copy the adapter, portable brief,
candidate and companion source. Ask for the source finding before sharing the implementer's verdict.
Check the client event stream for the named child and returned result. Confirm the candidate and
criteria stay unchanged. A synthetic marker write can probe sandbox denial in a read-only Codex
session. Never increase privileges for the marker. Keep logs local and record reported token
counters with their measurement scope.

Observed on 2026-12-12 with the synthetic AM-1 candidate:

- **Codex CLI 0.172.0.** A trusted, persisted `codex exec --json --sandbox read-only` session
  successfully spawned the named `engineering-verifier` with `multi_agent_v2` disabled and approval
  policy `never`. The child trace identified the role and parent thread. The child found the AM-1
  equality defect by source inspection (7 instead of 12) and its single marker write returned
  `operation not permitted`. The candidate and criteria were unchanged. The lead reported 86,666
  input tokens (75,392 cached) and 858 output. The child reported 63,312 input (46,464 cached) and
  652 output.
- **Codex fallback.** The untrusted run could not delegate and found the same defect sequentially.
  Its sample used a stub for the missing companion source in that first setup. The turn reported
  119,166 input tokens (111,360 cached) and 957 output. A trusted `--ephemeral` run failed to load
  the parent's rollout for the child and fell back sequentially. An ephemeral run with
  `multi_agent_v2` enabled was stopped after it stalled without reporting a child or usage. Use a
  persisted session to reproduce the successful test.
- **Claude Code 2.1.112.** `claude agents --setting-sources project` listed the custom role. The
  non-interactive attempt returned `Not logged in` before inference and reported zero tokens. Live
  delegation and enforcement of the child's tool allowlist remain unverified.

Token counts are cumulative per session. The smoke runs differ in setup and do not establish a token
savings estimate, minimum supported version or behavior on other client surfaces.
