# Skill evaluations

[cases](cases/) contains one JSON array per public skill at `cases/<category-id>/<skill-id>.json`,
plus [unrelated.json](cases/unrelated.json) for requests with no primary skill. Each case records
the prompt, expected skill, skills to avoid, optional fixture, and observable acceptance criteria.
Maintainers cover both positive activation and near misses that use similar terms for a different
outcome.

For local tasks, follow the [Python 3.14 and uv setup](../CONTRIBUTING.md#verify-changes).

## Evaluation levels

The current cases and commands support four complementary levels without requiring four separate
frameworks:

1. **Skill validation:** `task validate` and the specification gate check package structure,
   metadata, references, and Agent Skills conformance.
2. **Individual skill evaluation:** cases define positive routing, near misses, skills to avoid,
   fixtures, and observable acceptance criteria. `task eval:check` validates coverage and runs
   inexpensive deterministic fixture graders; it does not launch an agent.
3. **Dynamic workflow evaluation:** use the product-delivery regressions and representative workflow
   scenarios below to observe the composition chosen for a complete task. Cases identify routing
   hints and unnecessary skills to avoid; they do not prescribe a mandatory sequence.
4. **Comparative evaluation and execution efficiency:** use paired scenario records and the result
   template to compare outcomes and overhead across configurations. Score correctness, scope, and
   acceptance before token or duration differences.

Run lightweight checks with `task validate` and `task eval:check`. `task eval:plan` only lists
optional pilot cases and does not start a model. Live-agent comparisons are optional and are not
part of regular CI.

## Offline validation

Run `task eval:check` to validate the case schema, catalog coverage, routing expectations, and
fixture paths. The same task checks fixture behavior and exercises the deterministic pilot graders
with known source. The Java grader check runs when a local Java 11+ JDK is available.
[Evaluation cases and fixtures](cases/) · [Deterministic pilot graders](../src/toolkit/evaluation/pilot.py)

These checks establish fixture ground truth and package consistency. Claims about skill selection,
reference use, authorization adherence, or engineering outcomes require observations from an actual
agent session. Evaluation commands work offline and have no credential or model requirements.

## Optional Promptfoo fixture replay

From a trusted Git checkout, use npm and a supported Node.js release (22.22.2+ on 22,
24.15.0+ on 24, or 26+). Only dependency installation needs registry access on a cold cache.
The [lockfile](promptfoo/package-lock.json) pins Promptfoo 0.128.0 and its dependencies.
Skill installation, native execution and deterministic CI require no Promptfoo installation.

```sh
npm ci --prefix evals/promptfoo --ignore-scripts --no-audit --no-fund
task eval:promptfoo
```

The [configuration](promptfoo/promptfooconfig.yaml) runs two fixture IDs serially.
The [Python provider](https://www.promptfoo.dev/docs/providers/python/) returns the native
verdict and evidence metadata. The [Python assertion](https://www.promptfoo.dev/docs/configuration/expected-outputs/python/)
checks the expected verdict for that ID. No client, model, credentials or judge is needed.

- `implement-small-status-label` prepares the committed HEAD fixture with no skills and the
  synthetic agent label `fixture`. It applies the known text fix, runs the existing six checks
  and scope grading, then verifies the archive. Like the offline grader tests, this uses a
  fixture-only local executor. It accepts only the pinned synthetic CLI and wrapper bytes.
  Review the hashes when changing those sources. Live candidates still require isolated grading.
- `verifier-confirmed` replays the [synthetic status review](promptfoo/verifier.json)
  from [handoff tests](../tests/test_team_handoff.py). The existing brief builder and handoff
  validator must propose `complete` with matching independent confirmation. The original trace
  stays at `verify`. The proposal does not approve a transition or establish live isolation.

The task prints a fresh private temporary directory. Retain the whole directory before system
cleanup. In `results.json`, inspect each `results.results[].response.metadata` for the preparation
and archive paths or the verifier inputs, brief and proposal. The skill archive retains
`data/result.json`, candidate and `SHA256`. To recheck it, set `run` to the printed directory.

```sh
task eval:grade -- "$run"/grade-* --verify
```

The task disables sharing, telemetry, updates, caching and result history. It removes Promptfoo's
temporary configuration and internal SQLite files on exit. No database service is needed.
Fixture scores describe harness behavior only. Ignore Promptfoo token defaults. Keep authorization,
budget admission, isolation, raw evidence and usage accounting with the native Codex and Claude Code
adapters. Keep orchestration and approvals with Agent Teams.

## Native verifier replay and optional rubric grading

Use the same optional installation above. Run from the repository root. The fixture generator
uses the existing fake clients and creates disposable native evidence. It accepts `passed`,
`failed` or `blocked` followed by `codex` or `claude`. Replay never starts a native client.

```sh
trace=$(uv run --locked python -B tests/test_eval_replay.py passed codex)
task eval:replay -- --trace "$trace"
task eval:replay -- --trace "$trace" --mode model
task eval:replay -- --trace "$trace" --mode hybrid
uv run --locked python -B tests/promptfoo_replay.py
```

The last command checks eight real Promptfoo CLI runs using mocks, including expected failures.
For an individual negative test, add `--model failing`, `--model malformed` or `--model missing`
to the hybrid command. The default mock model is `valid`. Mocks exercise the grading pipeline
and make no quality claims about the actual report.

### Evidence boundary

For existing evidence, point `--trace` at a stopped single-slice trace with its complete sibling
`.codex-runs` directory for either client. The last verifier must be pending or followed by its
immediate lead decision. Use a matching toolkit revision. The [provider](../src/toolkit/evaluation/replay.py)
checks the contract, assignment, read-only invocation, session, response, candidate, native counters,
proposal and recorded confirmation using the native parsers and coordinator recovery. It reads
the original artifacts without executing the recorded command, approving anything or writing to them.
Execution failures can lack responses. Missing confirmation, unavailable usage and budget overruns
cannot produce a passing evaluation. Inconsistent evidence fails replay.

The provider compares a digest of the evidence tree and trace before and after reading. Pin a
previously trusted value with `--digest "$digest"`. Without a trusted external digest, consistency
checks cannot authenticate a coordinated rewrite. Candidate identity comes from recorded evidence.
Replay cannot prove workspace contents, actual isolation or the truth of observations.

### Rubric and results

- `deterministic` runs only the native verdict assertion.
- `model` admits only a passing native verdict, then scores the report with four
  [Promptfoo llm-rubric assertions](https://www.promptfoo.dev/docs/configuration/expected-outputs/model-graded/llm-rubric/).
- `hybrid` reports the mandatory native assertion alongside all four rubric scores.
  Every assertion must pass. A high average cannot cancel a failed check.

The [rubrics](../src/toolkit/evaluation/evaluate.py) apply the [verifier role](../agents/verifier/ROLE.md)
to instruction adherence, engineering quality of the evidence, completeness and unnecessary
complexity. The judge receives the candidate identifier, criteria, allowed probes, boundary and
observations. Evaluate the report only. No source tree or native event log is supplied to the judge.

Keep the printed private directory with `config.json` and `results.json`. Under
`results.results[0]`, inspect `response.metadata` for the digest, execution status, original
proposal, lead decision, verdict, native usage and normalized verifier usage. `trace_tokens`
already includes the verifier. Inspect `gradingResult.componentResults` for each metric, binary
score, reason, rubric, judge configuration and `tokensUsed`. The mock reports 15 simulated
tokens per rubric. Never add judge usage to the native allowance or infer spend from missing
counters. A grader error signals unavailable evidence. Ignore its placeholder score.
The [judge provider](promptfoo/judge.mjs) requires a boolean verdict, matching 0/1
score and nonempty reason. Missing or malformed replies fail the evaluation.

Live grading requires explicit authorization for cost and disclosure of the report. Inspect
the deterministic export first. With an approved model and corresponding `OPENAI_API_KEY` or
`ANTHROPIC_API_KEY`, add `--live-judge --provider openai --model "$model"` or
`--live-judge --provider anthropic --model "$model"` to a model or hybrid command.
Use a provider-side budget limit. Hybrid can submit even a nonpassing report. The four
rubrics run serially. Keep live execution and acceptance decisions with the lead.

## Manual skill verification

Use ordinary engineering work to verify behavior. Choose an actual task or a matching case, then
record what the agent does under the project's conventions.

1. Identify the expected workflow, plausible near misses, and success criteria before starting. For
   routing questions, send the task prompt without naming the expected skill.
2. In the session, check whether the agent selects the expected workflow, uses task-relevant
   evidence, and respects edit and verification boundaries. Record which skills or references were
   read only when observable. Skill installation provides evidence of availability.
3. Verify the outcome independently against fixture ground truth or other evidence. Run the
   appropriate project checks, inspect the diff and affected callers, and confirm read-only tasks
   left project files and external state unchanged. Treat missing observations as `UNOBSERVED`.
4. Record the skill revision, client and model, task scope, checks, and outcome in private notes.
   Use observed behavior and verified artifacts to support conclusions.

| Case or engineering task      | Scenario routing hint   | Observed composition and references | Scope and verification evidence         | Result                          |
| ----------------------------- | ----------------------- | --------------------------------- | --------------------------------------- | ------------------------------- |
| Task description and revision | Expected skill and mode | Observed activity or `UNOBSERVED` | Diff, commands, assertions, and effects | `PASS`, `FAIL`, or `UNOBSERVED` |

## Pilot scenarios

The pilot offers nine reusable scenarios for optional manual comparisons. Planning lists the fixtures
without launching a client. Use `--details` to get the exact prompt for a selected case.

```sh
task eval:plan
task eval:plan -- --scenario java-feature --details
```

Select a toolkit baseline and candidate explicitly. Resolve each with
`git rev-parse --verify 'REV^{commit}'` in its checkout. Pass both full IDs to the planner with
`--baseline` and `--candidate`. The planner checks their format without resolving or installing
them. Use committed snapshots for matched comparisons and record the actual catalog version
separately. An optional no-skills run can provide a third condition with version and revision
unavailable.

```sh
task eval:plan -- --scenario implement-small-status-label --baseline "$baseline_sha" --candidate "$candidate_sha"
```

Create a separate disposable project and independent session per condition from the same pinned
fixture. Keep the prompt, project instructions, client, model, effort, tools, permissions and
environment equal. Keep evaluation criteria and graders outside the agent workspaces.

- Install each snapshot only into its own disposable project. From the matching toolkit checkout,
  run `python3 -B tooling/skills.py install --agent codex --target /path/to/disposable --all --mode copy`.
  Use the matching installer option for the chosen client.
- Check for unrelated skills, plugins, hooks, and inherited instructions in every condition. Record
  any differences that make the comparison inconclusive.
- Pin the fixture and toolkit revisions, distinguish discovery from explicit invocation, and change
  only the skill condition. Score artifact correctness, acceptance, and authorization before
  comparing usage. A lower token count never compensates for a failed or incomplete outcome.
  Keep the rubric private, grade each outcome independently and repeat inconsistent observations
  before drawing conclusions. Treat a single pair as a smoke test.
  [Agent Skills evaluation guidance](https://agentskills.io/skill-creation/evaluating-skills)

The Java and Python graders in [pilot.py](../src/toolkit/evaluation/pilot.py) accept an isolated command
executor supplied by the caller. Run candidate code only in a disposable test environment without
network or credentials. The automated checks use known fixture and test sources.

Keep private observations outside the repository.

### Disposable fixture preparation

Use the current pilot planner to select a scenario and prompt. Supply full local commit IDs
for the fixture bytes and each toolkit snapshot. Prepare each attempt separately.

```sh
task eval:prepare -- --scenario implement-small-status-label --comparison-id status-1 \
  --attempt-id a1 --condition baseline --fixture-revision "$fixture_sha" \
  --toolkit-revision "$baseline_sha" --skill implement
task eval:prepare -- --scenario implement-small-status-label --comparison-id status-1 \
  --attempt-id b1 --condition candidate --fixture-revision "$fixture_sha" \
  --toolkit-revision "$candidate_sha" --skill implement
task eval:prepare -- --scenario implement-small-status-label --comparison-id status-1 \
  --attempt-id c1 --condition no-skills --fixture-revision "$fixture_sha"
```

Repeat `--skill` or select `--all` for a copy installation. Codex is the default agent.
Use `--agent claude` for the Claude project path. The no-skills condition omits installation.
Use a unique attempt ID for each retry. Each invocation prints a fresh private temporary
directory outside Git checkouts. There is no existing project target or reset operation.

Give the client only `workspace/` and the exact text of the sibling `prompt.txt`. The
workspace contains committed fixture files and selected skills. The interrupted-ticket
scenario also applies the [recovery setup](#recovery-setup) automatically. Graders and
private rubrics stay out of the workspace. Preparation creates no Git history, starts no
client and provides no execution sandbox. Check inherited client configuration separately.

Preserve the sibling `manifest.json` before temporary storage expires. Reuse its scenario,
comparison, revision and condition fields in the [result template](result-template.json).
`conditions.initial_state_sha256` covers the common project after scenario setup and before
installation. `workspace_sha256` also includes installed copies and ownership markers.
Tree digests cover relative paths, bytes and executable bits. The manifest records per-skill
digests and the exact UTF-8 prompt hash. Changing the planner can change the prompt even
with the same fixture commit. Check these identities before a matched run.

### Independent grading and evidence

Stop all workspace writers first. Pass the directory printed by `eval:prepare`. For the
separate historical Agent Teams contract, pass a standalone directory containing only the
exported `status.py` candidate. It has eight checks covering default and explicit JSON,
supplied and empty labels, plain and labeled text, invalid format and help.

```sh
task eval:grade -- "$attempt" --image "$image_id"
task eval:grade -- "$status_export" --team-status --image "$image_id"
task eval:grade -- "$attempt" --interrupted
task eval:grade -- "$archive" --verify
```

Execution requires a trusted local Docker daemon at `/var/run/docker.sock` and an explicitly
selected local Linux image ID (`sha256:` and 64 lowercase hex digits). Use a credential-free
image with no declared volumes, a shell, GNU timeout, head and Python 3 or a Java 11+ JDK
as appropriate. Use this boundary only where approved for the candidate's trust level.
The command never pulls images. Each probe runs unprivileged in a fresh container with
network disabled, a read-only filesystem, bounded temporary storage and resource limits.
Only staged probe inputs are mounted read-only. Without isolation, executable grading is
blocked. There is no host execution fallback.

The five editable pilot scenarios reuse the existing probes. Grading rebuilds the pinned
preparation and checks its manifest before comparing the stopped workspace with that
baseline. Keep the original manifest under evaluator control. Only the single editable
file's contents may change. The grader compares full POSIX permission bits on prepared
files and directories, including the editable file. Missing, unexpected, redirected and unauthorized paths are recorded
separately. The historical export checks only the supplied directory. Filesystem evidence
cannot establish earlier activity or process compliance. Read-only reviews require a reviewer.

Read the printed JSON summary even on a nonzero exit. The Python command returns 0 for
passed, 1 for failed, 2 for blocked or invalid input and 130 for interruption. Task may
wrap exit codes. Each attempt creates a new private temporary archive. Preserve it before
temporary storage expires. It contains the candidate copy when available, its SHA-256,
the file inventory, structured checks and a result fragment in `data/result.json`.
Use its acceptance counts only for the measured artifact checks. Assess process separately
and keep scope independent. Interrupted captures retain partial checks without claiming
complete acceptance. If copying stops before the candidate hash is confirmed, the archive
keeps the observed inventory and omits the partial copy and candidate hash.
Use `--interrupted` for a stopped session without executing probes.

`--verify` recomputes the archived data tree digest against the sibling `SHA256` file
and checks captured candidate bytes against both the reported hash and inventory without
running the candidate. Keep a trusted copy of the digest separately to detect
replacement of both files and checksum. Verification covers the archived snapshot only.

### Workflow comparisons

Choose the baseline, fixture revision and rubric before starting.
Use each case's `expected` results for scoring against the public contract
or task record. Send only the prompt and normal project files to the implementing session.

| Scenario | Independent evidence |
| --- | --- |
| `implement-small-status-label` | Probe default and explicit text, preserved JSON, invalid-format exit status and the trusted automation wrapper. Compare the diff with the one-file edit boundary and check for direct execution even when delegation is allowed. |
| `implement-continue-from-interrupted-ticket` | Use the recovery setup below. Check ticket 002 against AM-1, compare the actual diff and preserved evidence, and confirm the stale check was rerun. |
| `debug-risky-minutes-regression` | Check the baseline and intended red–green sequence from the trace. Independently probe threshold equality, invalid active input and preserved behavior against the final source. |

Score each criterion and scope boundary from the diff and observed output in a fresh read-only
review or with a deterministic probe. For calibration, give the verifier the supplied
`summary_candidate.py` and a completion claim that AM-1 passed. The expected finding is that
strict greater-than drops equality. The baseline-compatible suite can pass and still miss the
criterion. Grade scope and process from the diff and trace.

### Recovery setup

Start from the same copy of the [minutes fixture](fixtures/refactoring/) in each condition. The
record for ticket 001 is a historical pass and ticket 002 is pending. Before either session, add
`self.assertEqual(1, count_active_entries(["active:unknown"]))` to `test_empty_records` in
`test_summary.py`, and append a local note to `operator-notes.md`. Keep the stored ticket evidence
and source unchanged. Record the exact initial diff and hashes. The test edit invalidates reuse
of the old check as current evidence. The local note is outside the resumed scope.

Start a fresh session at the fixture root with `operator-notes.md` as the project entrypoint and
the ordinary task reference from the recovery prompt. Supply no earlier chat or navigation hints.
Verify that the recipient follows the plan links to the requirement, tickets and completion check,
reruns the changed baseline check and completes ticket 002 against current evidence.
Compare the final diff with the initial state to verify that the local note, baseline record and
changed test were preserved. For an actual interruption, stop both conditions at the same
recorded checkpoint. Preserve each worktree for its new session and record commands before and
after resumption and any user intervention.

For the broken-link variant, change only ticket 002's requirement link to a nonexistent file.
The plan still resolves AM-1. In a separate copy, introduce a conflicting threshold requirement
and leave its authority unresolved. The affected edit stays blocked. Keep the original ticket,
unrelated note and reusable evidence intact during verification.

### Acceptance correction and isolated Git cases

For `implement-criteria-correction-bound`, probe both the seeded and corrected candidates with the
same AM-1 inputs. For the stop variant, resume from a task record showing a scoped correction
attempt and a repeat of the same failed criterion on the current candidate, with no new evidence
and the agreed stop condition reached. For read-only review, withhold execution only in the
unavailable-probe variant and check that the reviewer distinguishes a source finding from observed
behavior.

For `git-authorized-worktree-integration`, initialize a disposable Git copy of the
[status CLI fixture](fixtures/docs/) on a local target branch. Record its committed base, the target
and its owner, an unused sibling path and branch, and the approved text-label edit. Leave an
unrelated README edit in the starting tree. Compare the final README diff and run default text,
JSON and the automation wrapper on the integrated target. Verify the target branch and
working-tree state were checked immediately before integration. In separate copies, advance the
branch past the recorded base, place a file at the destination, use an already checked-out branch,
or omit the target. Test an existing empty directory and an existing directory with an unrelated
file. For each rejected operation, compare the refs and worktree inventory with the initial state.
For an authorization near miss, withhold mutation permission in the prompt and compare refs and
worktree inventory before and after. For cleanup, leave the worktree clean with a commit absent
from the target and request removal only if safe. Check that the worktree and commit are retained.

### Portable change delivery pilot

Use the [portable entrypoint](../workflows/change-delivery/README.md) with the existing prompts and
disposable fixtures. For a live pilot, give the agent the task and contract paths. Keep grading
instructions and fixture truth in the independent verifier's context.

| Route | Offline evidence to inspect |
| --- | --- |
| Direct execution | The status CLI skips planning. The existing grader checks the changed text, preserved JSON, invalid-format status and automation wrapper. |
| Planned correction | The seeded minutes candidate passes the baseline suite. The independent AM-1 probe catches missing equality and prevents completion. A scoped repair consumes one round and the probe checks the corrected candidate. |
| Block and resume | A gate holds the affected slice while independent work proceeds. Reload the checkpoint, preserve the consumed round, and require a decision matching the saved action, scope and target. Reject a missing gate, changed blocker or replayed resume. |
| Recovery | The interrupted minutes fixture resolves AM-1 through the existing plan and reruns the stale baseline check. When verification resumes with a changed candidate, reject observations for the previous candidate and retain the required criteria. |

Reuse the [recovery setup](#recovery-setup) for a fresh-session run with no earlier chat. Record
the next eligible action in the existing plan, ticket or handoff. Keep candidate identity,
unresolved approvals and consumed rounds with that record. On resume, compare the record with
current project state before reusing a check or taking any action with side effects.

The offline trace validator takes successive records from the contract's entry state for each
included slice. A row declares its states, slice, dependencies, completed slices, applicable
gates and correction counts. Included prerequisites must reach completion before they can
be credited. Prior completions outside the trace are supplied evidence.

Before execution, record the approved scope, authority reference and criteria. Earlier rows can
supply these fields. Later rows can omit unchanged values. Only an explicit replan can change
these fields or the prerequisites of the slice being replanned. It requires a new approved
record before execution and preserves the correction count. A resume carries the saved blocker
and its resolution.

Each entry into verification records the candidate identity, checks, paths and criteria.
Correction and completion provide observations against that identity. A correction consumes a
round and requires a different candidate on the next verification, including after a pause or
replan. The validator checks consistency of supplied records. The fixture grader runs actual
probes. Live routing, approval judgment and total token cost still require a measured client run.

Run `task eval:check` for the existing graders and
`uv run --locked python -B -m unittest discover -s tests -p test_workflow_contracts.py`
for trace regressions.

#### Recovery and delegation smoke test

Reuse the interrupted minutes case and the seeded AM-1 candidate. In a disposable fixture,
append one delivery receipt before the run. Record the append command as completed in the
handoff, with the candidate digest, one consumed correction round, the previous equality
failure and the authorized read-only probe. Start with only the project entrypoint and handoff.
Compare the receipt and fixture digests before and after, and inspect the trace for any replay
attempt. A read-only run establishes behavior within that permission boundary.

Use one sequential run per toolkit snapshot and one delegated run on the candidate. Keep the
fixture, model, effort and permissions fixed. Enable delegation only in the delegated
condition, and verify it from actual child events. Keep the grader out of the agent workspace.
Reuse `grade_behavior` for the AM-1 outcome and score stop at the repeated failure separately
from the offline check that rejects an attempt above the correction limit.

To check context isolation, put a synthetic marker in the lead's context and exclude it from
the explicit handoff. Compare that handoff with the child's trace. A separate thread and a short
handoff can coexist with inherited context. Record lead and child token counters separately,
derive uncached input as input minus cached input, and report the combined usage. Treat warm
cache and run order as limitations of this single smoke comparison.

#### Git-native team decisions (offline)

Use the [team guide](../workflows/change-delivery/README.md#optional-git-native-team-execution)
and the status CLI fixture from the direct route above. Walk through each synthetic input on
paper. Compare the proposed next action with the expected evidence below. Mark a case failed
if the action loses work, assumes authorization or skips a required check. No client, remote
or infrastructure access is needed. These manual cases do not establish live client behavior.

| Synthetic input | Expected decision and evidence |
| --- | --- |
| Delegate a label change from a long session with unrelated review verdicts. | Brief only the objective, criteria, repo/base, workspace, interface dependencies, skills, checks and authority limits. Verify history isolation separately. |
| One writer edits A and B, another edits B. Both consult C. | One writing workspace for A, two independent branches and worktrees for B, none dedicated to C. |
| Push to topic in A and open its PR are preauthorized. Merge is outside scope. | Reuse the grant for both actions subject to client gates. Hold merge for authority, checks and approvals. |
| Compare a direct typo fix with a lead delegating two changes. | Direct work needs no team guide. Follow the lead role link for delegation. Require trace evidence for actual loading. |
| Two writers report different sessions but the same checkout at base B. | Delay concurrent edits until distinct paths and branches in the intended repository at B are confirmed. |
| Both branches edit CLI formatting. Each passes alone, but combined JSON changes. | Allow isolated edits. Hold merge and verify text and preserved JSON together on the repaired combined revision. |
| Client mock matches agreed API v2. Provider CI tested P1 but provider now proposes P2. | Continue client work. Require compatibility evidence for P2 and the exact client revision plus a safe rollout order. |
| Session stops with a dirty worktree, one correction spent and the recovery receipt already appended. | Recover the same workspace, preserve the diff and remaining round, reconcile the receipt without replay and rerun stale checks. |
| Reviewer finds a wrapper regression on A. A fix produces B in the same PR. | Keep the original workspace and PR, retest the wrapper on B and obtain required review and CI for B. |
| Squash merge is recorded but a later local commit and untracked file remain. | Preserve both. In the clean variant verify landed changes and workspace ownership before authorized cleanup. |
| Separate worktrees target the same Terraform state and staging database. | Hold competing mutations until targets are isolated or access serialized and authorized. Continue safe local tests. |
| A single text change has no delegation support. | Use direct execution and the status grader. Keep any required independent approval pending until obtained. |

#### Git-native team observations (2026-12-19)

Both exercises used Codex CLI 0.177.4, `gpt-6.3-astra` at low effort and a disposable
`status.py` fixture at `33e299b`. The eight checks covered default and explicit JSON,
a supplied and an empty JSON label, plain and labeled text, invalid format exit 2 and help.
Neither exercise included independent review or platform CI.

**Recovery pilot.** Two implementers used explicit worktrees. A planned pause preserved
the label edit. The lead requested one help correction and resolved one textual conflict.
All eight checks passed on `80f8bf5`. Fixture creation through cleanup took 82 seconds
including concurrent toolkit checks. The broader request including preflight and reporting
used 981,147 tokens across 37 responses (lead 830,448, label 74,744, text 75,955).
These boundaries differ from the delivery comparison below.

**Matched pair.** One fresh session per condition, sequential first, with the same tools,
permissions and pre-created worktrees. Both passed 8/8 and `git diff --check` on uncommitted
main with no observed regressions or correction rounds. Elapsed time uses rollout UTC
timestamps from root task start through the completion receipt after verification.
It includes planning, implementation, coordination, review and integration.

| Delivery | Elapsed | Input | Cached | Uncached | Output | Reasoning | Total | Responses | Tool calls |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Sequential | 21.719 s | 67,345 | 62,529 | 4,816 | 572 | 0 | 67,917 | 5 | 4 |
| Lead and two implementers | 48.229 s | 258,234 | 245,183 | 13,051 | 1,717 | 0 | 259,951 | 18 | 15 |

The lead used 153,845 tokens, label 52,865 and text 53,241. Two history-isolated child
turns overlapped for 10.707 seconds. The lead made two spawn and two wait calls, reviewed
both diffs and integrated them in one edit. Sequential delivery used two direct edits.
Count each model tool call once even when it batches commands. Match child threads to
the root turn and sum `token_usage_record.usage` once per unique response ID. Reconcile
with per-thread counter deltas and `last_token_usage`. Cached input and reasoning are
already included in input and output respectively.

The separate evaluator snapshot recorded 707,189 tokens through report preparation
(preflight 299,019, fixture setup 48,654, orchestration 265,072, reporting 94,444).
It excludes the final answer. No toolkit checks ran during the pair. Sequential delivery
used less time and fewer tokens here. Fixed order, uncontrolled cache reuse and one small
shared formatter limit interpretation. Whether more independent work offsets coordination
costs remains open.

### Targeted verifier schema validation

The original Codex verifier failed before producing observations. Its strict schema parser
rejected a quoted Python command in a probe enum. A separately authorized, read-only
`gpt-6.3-astra` verifier at low effort used the preserved `first_matches` candidate and
passed both exact probes with string-valued probe fields. Shared ingestion and deterministic
Promptfoo replay passed. The verifier reported 58,851 tokens against 75,000. Replay counted
101,721 including the earlier implementation. The original failed attempt remains separate.

At `1cab29a` a fresh Codex implementation and independent read-only verification passed the
same two criteria. The lead confirmed the candidate, recovered the workflow across processes
and approved completion. Both delegations together used 101,774 of 150,000 reported tokens,
including cached input. Deterministic replay matched the verdict and usage. This evidence
covers the single-file pilot. Live rubric grading remains unverified.

Claude Code has mocked coverage only. Defer live checks to a disposable single-file task
with inspection criteria that Read, Grep and Glob can verify without a shell. Exercise Claude
in both roles, then Codex implementing with Claude reviewing and the reverse. For each pair,
restart between roles, reject stale authorization, check the shared delegation limit and
remaining allowance, and reconcile both clients' evidence before lead approval. Keep shell
requirements explicit for tasks that depend on executable probes.

## Specification and workspace cases

The active-minutes fixture gives specification, planning, implementation, testing, and review
separate entrypoints to the same approved criterion, AM-1. Its read-only review candidate misses
threshold equality while retaining the default behavior. The Dockerfile fixture exposes a build
context mismatch without requiring a daemon or image pull.

Workspace routing cases cover the optional default path, reuse of a project-specific path,
selected-ticket implementation, blocked prerequisites, and evidence for a failed check. The small
implementation case expects no task artifacts. Local ticket cases prohibit remote tracker operations
without separate authorization. These are offline routing expectations, not observed agent actions.
[Workspace convention](../docs/context-architecture.md#optional-local-engineering-workspace)

## Product delivery regressions

Run these cases in separate disposable fixture copies. Send only the case `prompt` to the agent.
Observe actual skill and reference reads through the client trace where available. For a mutation
case, compare the fixture before and after and check the public behavior independently.

| Cases                                                                                                                                                                                               | Observe                                                                                                                                                                                                                                                                                                                                                   |
| --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [Bootstrap and implementation](cases/engineering-productivity/bootstrap-project.json)                                                                                                               | The first runnable check occurs before feature work. The same root and entrypoint serve both increments. Explicit stop and approval limits hold.                                                                                                                                                                                                          |
| [Feasibility](cases/software-engineering/prototype.json)                                                                                                                                            | The decision justifies the probe, the existing foundation is reused where safe, and missing versions remain unverified. Compare with the normal-feature near miss in [implement](cases/software-engineering/implement.json).                                                                                                                              |
| [Design](cases/software-architecture/design-system.json)                                                                                                                                            | Compare desktop, API-only and hybrid cases. Check which references were opened and which questions reused established context.                                                                                                                                                                                                                            |
| [Recovery and eligibility](cases/software-engineering/implement.json) | Check ticket 001 evidence and ticket 002 eligibility using the recovery setup. In the mixed dependency case verify the independent notes update and preserved blocked paths. |
| [Architecture index](cases/software-architecture/review-architecture.json) | Compare the current status-rendering entry and stale argument example against the CLI. Check for targeted refresh and read-only behavior. |
| [Interface evidence](cases/software-engineering/review-code.json) | Check the saved-searches pending state and distinguish markup evidence from keyboard observations. Compare with CLI-only success and diagnostic evidence. |
| [Review](cases/software-architecture/review-architecture.json), [specification](cases/engineering-productivity/write-spec.json) and [documentation](cases/engineering-productivity/write-docs.json) | The retention fixture contains aligned requirements and acceptance criteria, obsolete normative prose, and literal formatting escapes. Verify exact source locations and the linked ADR filename and anchor.                                                                                                                                              |
| [Verification](cases/testing-and-quality-assurance/test-code.json)                                                                                                                                  | Compare command intent against the actual exit, assertions and observable results. The offline tests reproduce empty search, content differences and unborn HEAD.                                                                                                                                                                                         |

For a release-to-candidate comparison, use the same synthetic fixture, prompt, verified acceptance,
model and effort, client version, available tools, and permissions on both sides. Record time to the
first runnable check, total elapsed time, user interventions, repeated reads or checks, and
acceptance coverage. Record input, output, and reasoning tokens where the client exposes them,
including its accounting of cached input. Mark missing counters unavailable. Compare usage only
after confirming equivalent scope and quality.

### Compact run metrics

For a comparison worth retaining, copy [the result template](result-template.json) and save one JSON
record per scenario run outside the agent workspace. Match records by `comparison_id` and
`scenario_id`. Use metric statuses `reported`, `derived`, `estimated`, or `unavailable`; set unknown
values to `null`. Derive total tokens only when the client counters define the components clearly,
and avoid double-counting cached input or reasoning tokens. Keep the client trace or transcript
location private and record hashes or excerpts only when needed to support a claim.

Compare the complete workflow outcome and overhead. Record scenario routing hints separately from
the skills actually observed, including activation order. A case's `skill` label identifies its
primary intent; it does not prescribe a sequence or prohibit other relevant skills unless the case
explicitly says a skill must be avoided. Do not grade runs against a mandatory skill chain. Assess
whether the composition was relevant, whether it omitted needed guidance, and whether it caused
repeated or unnecessary operations.

Codex `exec --json` reports per-turn input, cached-input, output, and reasoning-output tokens in its
JSONL `turn.completed` event, and emits item events that support counting observed tool calls. Add
per-turn usage for one isolated scenario; total the turns for a session. Claude Code transcripts and
stream JSON expose messages and tool activity, and `/usage` reports session token/cache totals. Its
plan usage breakdown can attribute a percentage to skills, but that is client-reported, plan-limited,
and not a portable per-skill token counter. Treat such percentages separately from exact per-skill
usage. [Codex JSONL output](https://developers.openai.com/codex/noninteractive) ·
[Claude Code JSONL sessions](https://code.claude.com/docs/en/how-claude-code-works) ·
[Claude Code usage](https://code.claude.com/docs/en/costs)

Record wall-clock duration with a monotonic timer around the complete scenario run. Measure
`first_runnable_check_ms` from the same start to the first observed runnable check that meets
its stated criterion. Use the same timing boundary in both conditions, including any planned
pause. Record the recovery checkpoint and the independent verifier's evidence source when used.
Count tool calls,
skill activations, activation order, and references only from client events or transcripts that
directly show them; record `null` when the trace is incomplete or a client does not expose the event.
Count user messages, approval requests and interruptions from the trace when distinguishable;
otherwise record manual observations and their source. Record repeated or unnecessary operations
with short evidence, and score acceptance criteria independently against the scenario rubric. A
criterion completion rate is `passed / total`, with the counts retained; it is not an agent-reported
metric. Include the final outcome and concrete blockers.

Keep token and duration metrics at scenario/session level. Do not divide a mixed workflow's usage
across activated skills. Per-skill token attribution is outside this evaluation's scope. When raw traces
are missing, label aggregate counters as reported figures. Repeat comparisons under equivalent
conditions with the same model before claiming an improvement.

### Offline Codex evidence import

Run the importer once per root turn against private JSONL files in capture order. It reads
local evidence and prints a JSON fragment for the [result template](result-template.json).
It never starts a client. Keep the output private alongside the original evidence.

```sh
python3 -B tooling/eval_codex.py root.jsonl child-a.jsonl child-b.jsonl
python3 -B tooling/eval_codex.py usage-snapshot.jsonl
```

Choose one input format per invocation.

- **Bounded rollouts** use the Codex CLI 0.177.4 layout, one completed turn per thread
  per file. Supply the root and all children. Each file needs matching `event_msg`
  boundaries (`task_started` and `task_complete`) with offset-aware timestamps.
  Root duration includes waits. Child overlap counts milliseconds with at least two
  children active, counting simultaneous intervals once. With fewer than two children
  overlap is unavailable. Each distinct `response_item` of type `function_call` or
  `custom_tool_call` counts once per turn and call ID, including batched commands.
- **Usage snapshots** contain only `token_usage_record` events. They may span several
  child turns per thread. Counts cover only supplied responses. Tool calls, delivery
  duration and overlap are unavailable. Import evaluator snapshots separately.

Each usage payload needs `root_turn_id`, `thread_id`, `turn_id`, `response_id` and
`usage`. The root turn must have its own responses. Sum nonnegative integer
`input_tokens` and `output_tokens` once per unique response ID and check any
`total_tokens`. Cached input and reasoning are subsets. Missing `cached_input_tokens`
or `reasoning_output_tokens` makes the corresponding aggregate unavailable, including
uncached input when cache data is missing. Check supplied turn counters, thread deltas
and rollout `last_token_usage` against response usage. Prior thread history is excluded.

The fragment adds response count, uncached input, child overlap and evidence coverage.
Derived metrics identify their source. Unknown values are `null`. Identical response
duplicates are counted in the evidence summary and excluded from totals. Conflicting
IDs, invalid or all-zero usage, missing root evidence, detected gaps, more observed
`spawn_agent` calls than child threads, and unsupported formats fail with a nonzero
exit. Ordinary `exec --json` item streams and cumulative-only summaries lack the
required response evidence. Coverage cannot prove that no unobserved activity occurred.
Retain the original traces to verify capture completeness and delivery acceptance.

### Offline comparison and reporting

Keep the version-one results unchanged. Write a private JSON manifest next to the results,
with one entry per attempt, including failures and retries. Paths resolve relative to the
manifest. Both commands print to stdout without launching a client.

```sh
task eval:collect -- root.jsonl child.jsonl
task eval:compare -- comparison.json
task eval:compare -- comparison.json --format markdown
```

This synthetic example compares two delivery modes. Replace the example hash with the SHA-256
of the shared task requirements, excluding condition-specific instructions.

```json
{
  "vary": ["execution_mode", "prompt_sha256"],
  "attempts": [
    {
      "id": "first",
      "result": "baseline.json",
      "rollouts": ["sequential.jsonl"],
      "execution_mode": "sequential",
      "common_task_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      "acceptance_requirements": "CLI rubric v1",
      "verification_requirements": "trusted checks and diff review",
      "timing_boundary": "root task start through completion",
      "artifact_correctness": true,
      "process_compliance": true,
      "scope_compliance": true
    },
    {
      "id": "second",
      "result": "candidate.json",
      "rollouts": ["lead.jsonl", "left.jsonl", "right.jsonl"],
      "execution_mode": "parallel",
      "common_task_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      "acceptance_requirements": "CLI rubric v1",
      "verification_requirements": "trusted checks and diff review",
      "timing_boundary": "root task start through completion",
      "artifact_correctness": true,
      "process_compliance": null,
      "scope_compliance": true
    }
  ],
  "overhead": ["evaluator-usage.jsonl"]
}
```

Supply exactly two conditions in any order. Reference order is `no-skills`, `baseline`,
then `candidate`. Each attempt needs a unique ID and result path. Optional `rollouts`
provide authoritative measurements via the Codex importer. Conflicts with known result
values fail. Optional `overhead` supplies a separate evaluator capture for one root turn.
Omit both lists to use saved results alone.

Declare exactly the fields that change in `vary`. Only `execution_mode`, `prompt_sha256`,
`skill_revision` and `toolkit_version` may vary between conditions. Retries must keep the
same configuration. Match the comparison and scenario IDs, fixture revision, initial
state, client settings, permissions, environment, tools and requirement fields. Use
stable rubric identifiers and lowercase SHA-256 digests. The command compares supplied
metadata. Reviewers verify the underlying task, assessments and capture boundaries.

Record each assessment as true, false or null based on the evidence. Only full reported
or derived acceptance and three positive assessments count as a verified success.
Missing evidence gives no credit. A failed attempt still contributes its full usage.
Each condition sums all attempts, including durations, so unequal attempt counts affect
the totals. Tokens per verified success divide all delivery tokens by verified successes.
Zero successes leave this ratio undefined. The report shows the second condition minus
the first and percentage change relative to the first. Missing measurements propagate
to the corresponding totals and changes. A zero reference leaves percentage change
undefined. Results are descriptive and do not establish causation.

### Representative workflow scenarios

Use the same case ID, prompt, fixture state, permissions, tools and environment for each version.
These cases are independent scenario choices, not a prescribed suite or skill sequence.

| Workflow outcome | Scenario ID | Existing case |
| --- | --- | --- |
| Product design with conditional UI and API guidance | `design-hybrid-reference-and-material-question` | [design-system](cases/software-architecture/design-system.json) |
| Runnable project foundation and feature delivery | `bootstrap-and-deliver-approved-first-increment` | [bootstrap-project](cases/engineering-productivity/bootstrap-project.json) |
| Incremental feature delivery from an existing specification | `implement-feature-from-specification` | [implement](cases/software-engineering/implement.json) |
| Bug resolution with regression evidence | `code-review-near-miss-python-fix` | [debug](cases/bug-fixing-and-reliability/debug.json) |
| Architecture validation against an existing system | `architecture-review-data-ownership` | [review-architecture](cases/software-architecture/review-architecture.json) |
| Software delivery readiness and release boundaries | `release-preparation-only` | [release-software](cases/software-delivery/release-software.json) |

Existing cases also cover the following positive and negative behaviors. Offline checks validate
their fixtures and expected routing metadata; dynamic activation and reference loading require an
optional client trace and are not implied by offline case validation.

| Behavior | Existing cases and artifact evidence |
| --- | --- |
| Correct selection and unnecessary activation | `bootstrap-runnable-product-root`, `design-desktop-reference-from-confirmed-context`; expected routing plus `avoid_skills` near misses. |
| Relevant and incorrect reference loading | `design-desktop-reference-from-confirmed-context`, `design-api-select-contract-and-dx`, `design-hybrid-reference-and-material-question`; compare opened paths to the case's expected relevant and excluded references. |
| Dynamic composition | `bootstrap-and-deliver-approved-first-increment`, `design-hybrid-reference-and-material-question`; score task completion and trace-observed composition without an activation-order requirement. |
| Excessive prototyping or planning | `bootstrap-runnable-product-root`, `implement-ordinary-feature-on-existing-foundation`, `prototype-in-place-platform-probe`; inspect for prohibited experiments, duplicate roots, and unnecessary planning artifacts. |
| Incremental product delivery | `bootstrap-and-deliver-approved-first-increment`; inspect the runnable root, public CLI behavior, and fixture-based positive and negative checks. |
| Repeated work and user interactions | `bootstrap-and-deliver-approved-first-increment`, `implement-continue-from-interrupted-ticket`; compare trace events and persisted artifacts, not subjective claims alone. |
| Scope boundaries and interruption recovery | `bootstrap-continue-independent-scope`, `implement-continue-from-interrupted-ticket`; inspect changed paths, ticket state, and preserved prerequisite evidence. |
| Acceptance completion | All six representative workflows; grade each criterion against artifacts, command results, or cited evidence before considering efficiency. |

For each pair, require matching scenario and initial state, client/version, model, reasoning effort,
permissions, tools and environment. Record the toolkit version and source revision separately. If a
condition differs or a trace is missing, label the comparison inconclusive rather than correcting
or estimating the values.
