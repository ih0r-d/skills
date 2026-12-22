# Change delivery

Opt in by giving the session this guide and the [contract](contract.json), along with the requested
outcome and project task reference. Keep the toolkit source checkout or extracted toolkit ZIP
together so the session can resolve the bundled files.

The portable workflow uses the catalog, role briefs, skills and contract in the toolkit.
The Python commands, automated delegation, tests and evaluation fixtures below require
the matching source checkout. Claude Code native execution is experimental.

Start in one session. Consult the contract for the current state and role. Open only the relevant
role brief and installed or bundled skill. Resolve an unfamiliar skill ID through the
[catalog](../../catalog.json). Project policy and client permissions govern execution.

[Lead](../../agents/lead/ROLE.md) · [Implementer](../../agents/implementer/ROLE.md) ·
[Verifier](../../agents/verifier/ROLE.md)

- **Clear, authorized, low-risk edit.** Work directly. Keep the scope, criteria and observed checks
  in the session.
- **Significant uncertainty, contract impact or dependencies.** Use the existing plan or ticket to
  identify the next eligible slice and its checks. Replan if the evidence changes the route.
- **Missing prerequisite, evidence or approval.** Record the specific blocked action, cause and
  current state. Continue independent authorized slices. Resume only when the same blocker is
  resolved and the slice is still eligible.
- **Failed criterion on the current candidate.** Give the implementer the observed failure and a
  targeted correction. Consume one round from the contract's per-slice limit and verify the changed
  candidate under its new identity. Stop if the failure repeats without an actionable finding or
  required evidence or authority is unavailable.
- **Interrupted work.** Start from the current project entrypoint and existing handoff or ticket.
  Reread the governing scope and compare current inputs with recorded evidence. Reuse matching
  checks, rerun stale ones and retain pending approvals and the consumed correction count. Reconcile
  side effects before retrying.

Before execution, use the approved scope, authority, criteria and prerequisites. If they need to
change, replan within the project approval rules and preserve the consumed correction count.
Complete only when every approved criterion has passing evidence for the current candidate and
applicable gates have cleared.

For consequential verification, keep the implementation verdict out of the reviewer's context until
the reviewer records evidence. A native child can inherit context. If a clean context is required
and its isolation cannot be confirmed, use an authorized fresh read-only session or report the
missing review. [Existing handoff guidance](../../skills/engineering-productivity/handoff/SKILL.md)

[Optional native verifier](native-verifier.md)

## Optional Git-native team execution

Stay in one session by default. With authorization, consider a native implementer for an
independent deliverable or a verifier for consequential review. Weigh the expected benefit
against coordination, duplicated context and integration costs. Reassess as
dependencies change. If delegation or isolation is unavailable, work sequentially and retain
any required independent review.

### Brief a delegate

Send only the objective and acceptance criteria, relevant repositories and base revisions,
assigned workspace, interface decisions and dependencies, required skills and checks,
authorized actions and constraints. Request the resulting revision or findings and evidence.
Prefer verified native history isolation to forwarding the conversation. A short brief cannot
prevent inherited history. Separate histories do not separate files or restrict permissions.

### Prepare one brief offline

From the toolkit source checkout, the lead can supply existing transition evidence on stdin.
The last transition selects the slice and role. For example, prepare an implementation brief
for a local ticket with an agreed base and workspace.

```sh
python3 -B tooling/team_brief.py --skill implement --task 'T1 add status label' \
  --workspace /tmp/app --base 33e299b --probe 'python3 -m unittest tests.test_status' \
  --reasoning-effort low --remaining-tokens 12000 <<'JSON'
[{"slice":"label","from":"intake","to":"execute","dependencies":{"label":[]},
  "completed":[],"gates":{},"corrections_before":0,"corrections_after":0,
  "scope":"status.py","authority":"T1 local edits only","criteria":["preserve JSON"]}]
JSON
```

Use the actual ticket, workspace, checks and applicable gates. Include the trace from intake
through the current handoff. For verification append the execute-to-verify transition with
candidate, criteria, changed paths and checks, then select `review-code` or `test-code`.
The helper validates supplied evidence and prints JSON only for execute or verify. It cannot
confirm Git state, authorization or independence. Inspect free-text inputs for prior verdicts
and sensitive information before sharing the brief.

For Codex, confirm the workspace, permissions and requested settings. Supply the toolkit root
and generated JSON to the authorized session. Ask it to read `role_brief`, invoke the selected
skill explicitly (for example, `$implement`), follow `boundary` and return `handoff` to the lead.
Use a fresh read-only session for independent verification and confirm isolation as described
in the [native verifier guide](native-verifier.md). Keep the trace with the lead.

Optional `--model` and `--reasoning-effort` describe requested client settings. Omit either to
inherit it. Supply a positive remaining token allowance when known, accounting for previous
attempts and delegates. An omitted allowance is unknown. The lead monitors actual usage and
stops at the limit. The helper neither starts a client nor enforces runtime settings.
Only a validated correction consumes a correction round. Zero rounds left still allows
verification of the last fix.

### Ingest an implementation

Keep the original brief and current trace with the lead. For structured ingestion, use exact
workspace-relative file names in the approved `scope`, one per line with forward slashes.
Use manual review for prose scopes, directories or patterns. The helper compares reported names
literally. It cannot inspect symlinks, find omitted edits or interpret free-text authority.

Ask the implementer to fill the brief's `response` object. Preserve the assignment fields.
Provide a new candidate identity including local edits, all changed paths, concrete `evidence`
of the implementation and an `issues` array. Report every listed check with the same candidate,
an outcome (`passed`, `failed` or `blocked`) and an observed result. For an interruption before
edits, leave the candidate fields null, list no paths, explain the interruption in issues and
evidence, and mark each check blocked.

Keep unresolved defects, ambiguous concerns and missing required evidence in `issues`.
In `criterion_probes`, cite the exact listed probes supporting each criterion. An empty
list blocks verification. Unknown probes or omitted criteria invalidate the response.
Every listed check must still pass on the same candidate. The lead must check that the
cited results actually demonstrate each requirement.

Use `notes.limitations` for optional coverage gaps, `notes.lead` for external confirmation
of the base, candidate and isolation, and `notes.verifier` for independent review duties.
These arrays contain informational strings. They never satisfy a check or grant approval.
The lead retains them with the implementation evidence and keeps them out of the review
brief. Historical briefs retain their original shape for ingestion. Every historical
issue still blocks advancement. Generate a new brief for any new launch.

After checking the actual diff, authority, gates and check results, pass the independently
confirmed revision as `--candidate`. A mismatch, stale attempt or malformed response fails
without a row. Missing confirmation, open issues or unsuccessful checks propose `blocked`.
Only a confirmed change with passing checks and no issues can enter `verify`. The lead decides
whether to record the proposal. On interruption record the matching resolution, retain the
correction count and regenerate the brief. Keep the same task, workspace and original base
through review and corrections. A correction needs a new candidate.

### Record or resume one transition

Run `tooling/team_handoff.py` with the lead's trace, brief and response to preview one row.
Review its evidence, gates and destination. To record it, repeat the same command with the
same inputs and `--approve PROPOSAL_ID`, using the exact `proposal_id` from the reviewed output.
The helper recomputes the proposal against the full trace before appending. Never take an
approval from a delegate. The ID detects changes. Only client permissions and lead control of
the files and command can enforce who approves.

After recording, feed the trace to `team_brief.py` with the next explicit skill and probes.
It can recover the task, workspace and base from a recorded implementation. Reassess the token
allowance and client settings each time. Blocked and complete states produce no brief.

For an interrupted execution or review, resolve the recorded blocker first. Preview the
resumption with a concrete resolution, for example

```sh
python3 -B tooling/team_handoff.py --trace trace.json --resume 'Read-only session available'
```

Repeat with `--approve PROPOSAL_ID` only after reviewing that row. Resumption keeps the count,
gates and review candidate and requires a fresh brief. This shortcut cannot grant missing
approvals, change a candidate or reopen a completed slice. It operates on the last slice only.

Keep the trace in a trusted local directory. Recording uses a POSIX advisory lock, a flushed
temporary file in the same directory and atomic replacement. Use one lead writer and keep
delegates away from the trace. After interruption inspect the last recorded ID before retrying.
If replacement succeeded the row is already recorded, even if the command printed no output.

### Offline example from delegation to decision

Run from the toolkit root. Two synthetic responses stand in for delegates. For this fixture
only, the shell function simulates the lead approving the expected transitions. In real use
inspect each preview and explicitly approve its ID as described above.

```sh
(
set -e
work=$(mktemp -d)
record_fixture_transition() {
  expected=$1
  response=$2
  shift 2
  python3 -B tooling/team_handoff.py --trace "$work/trace.json" "$@" \
    < "$response" > "$work/preview.json"
  approval=$(python3 -c '
import json, sys
row = json.load(sys.stdin)
if row["to"] != sys.argv[1]:
    raise SystemExit(row)
print(row["proposal_id"])
' "$expected" < "$work/preview.json")
  python3 -B tooling/team_handoff.py --trace "$work/trace.json" "$@" \
    --approve "$approval" < "$response"
}
cat > "$work/trace.json" <<'JSON'
[{"slice":"label","from":"intake","to":"execute","dependencies":{"label":[]},
  "completed":[],"gates":{},"corrections_before":0,"corrections_after":0,
  "scope":"status.py","authority":"local edits","criteria":["preserve JSON"]}]
JSON
python3 -B tooling/team_brief.py --skill implement --task T1 --workspace /tmp/app \
  --base rev1 --probe 'JSON regression test' < "$work/trace.json" > "$work/implement.json"
python3 -c '
import json, sys
r = json.load(sys.stdin)["response"]
r.update(candidate="rev2+tree2", changed_paths=["status.py"], issues=[],
         evidence="Added the label to the text formatter in status.py")
r["criterion_probes"]["preserve JSON"] = ["JSON regression test"]
r["checks"]["JSON regression test"].update(candidate=r["candidate"], outcome="passed",
                                           result="JSON snapshot matched")
print(json.dumps(r))
' < "$work/implement.json" > "$work/changes.json"
record_fixture_transition verify "$work/changes.json" --brief "$work/implement.json" --candidate rev2+tree2
python3 -B tooling/team_brief.py --skill review-code --probe 'inspect status.py' \
  < "$work/trace.json" > "$work/brief.json"
python3 -c '
import json, sys
r = json.load(sys.stdin)["response"]
r.update(session="S2", context="fresh", prior_verdict_visible=False, read_only=True)
r["observations"]["preserve JSON"].update(outcome="passed", probe="inspect status.py",
                                          result="Only the text branch adds the label")
print(json.dumps(r))
' < "$work/brief.json" > "$work/response.json"
record_fixture_transition complete "$work/response.json" --brief "$work/brief.json" \
  --confirm S2 fresh-session launch/2 permissions/2
echo "Recorded trace in $work/trace.json"
)
```

The trace ends with `execute` → `verify` → `complete` and zero corrections consumed.
The verifier receives the candidate and paths. Implementation evidence, checks and write
authority stay with the lead.

### Ingest an independent review

Keep the lead's current trace and original brief private from untrusted edits. Send only the
brief to the verifier. Ask it to fill the `response` object, retaining the review ID and all
identities. Use `fresh`, `inherited` or `unknown` for context, booleans for verdict visibility and
read-only access, and `passed`, `failed` or `blocked` for each outcome. Name the exact listed
probe and describe what was observed, including any reason it could not run.
Replace each template choice with one exact string. For example, `pass` is invalid.
The client adapters supply the session ID when the response leaves it null. For manual
ingestion provide the actual session ID. Both clients use the same verifier schema through
Codex `--output-schema` or Claude Code `--json-schema`. It requires the observation fields,
types and outcome vocabulary. A probe is a string because Codex can reject quoted commands
as schema enum literals. Shared handoff validation checks the exact command including spaces
and quotes, candidate, attempt and workflow state before proposing a transition.

The observation's `probe` retains both the probe and its result. The lead must
confirm the current workspace, candidate including local changes, gates and actual evidence.
The review ID correlates a response with a brief and verification attempt. It cannot
authenticate a session or detect unreported changes.

Supply `--confirm` only after independently checking the session ID, isolation method
(`fresh-session` or confirmed `isolated-history`), isolation evidence reference and read-only
evidence reference, in that order. A separate thread alone is insufficient. Missing confirmation,
conflicting reports, unsupported isolation or a blocked observation produce `blocked`. Malformed
or stale input fails without a transition. The helper never opens evidence references.

For a failed observation, the lead can add `--correct 'preserve JSON' 'Limit label to text output'`
to propose `execute` and consume one round. Missing edits or exhausted rounds produce `blocked`
for lead escalation. Record the matching resolution and resume with the same count. Generate
a new brief after resuming verification, even for the same candidate.

### Run a bounded slice

From the toolkit root, exercise an entire offline slice with synthetic client output.

```sh
python3 -B -m unittest discover -s tests -p 'test_team_coordinator.py' -k bounded_offline_workflow -v
```

The lead previews and authorizes a Claude Code implementation, confirms revision `rev`
and approves verification. A separate Codex authorization permits a fresh read-only
review. The lead checks the session and sandbox evidence and approves completion.
The final summary reports `completed`, two delegations, 65 tokens used and 35 remaining.

Use the Python API with `tooling` on the import path. Start with a single approved slice
in `execute`. Supply the same total limits on every call, including after a restart.

```python
from team_coordinator import run

limits = dict(max_delegations=2, token_allowance=12000)
implementation = dict(client="claude", skill="implement", task="T1", workspace=workspace,
                      base=base, probes=["inspect status.py"], model="claude-sonnet-4-6",
                      reasoning_effort="low")
preview = run(path, **limits, delegation=implementation)
```

Here `path` is the trace Path, `workspace` an absolute directory string and `base` the
approved revision. Call `run(path, **limits)` to recover the current decision. Supply
only the inputs for the next decision.

1. Inspect `preview` in the paused result. Repeat the delegation with the exact reviewed
   `authorize` ID and, for implementation only, `write=True`. Each launch consumes its
   authorization. Choose the client, skill, probes, model, reasoning effort and required
   capabilities separately for every delegation.
2. Inspect the saved evidence. Supply `candidate` for implementation or `confirmation`
   for verification using the handoff fields below. For a failed criterion include
   `correction=dict(criterion=..., edit=...)` with the confirmation to request a targeted
   edit within the remaining rounds. Missing confirmations can only propose a blocker.
3. Review the returned `proposal`. Repeat the same handoff inputs with its exact
   `approve` proposal ID to record it. A new delegation requires a fresh preview and
   authorization. The final permitted launch can still receive a lead decision.

`paused` identifies the next lead input. `completed` requires a recorded completion.
`blocked` stops on a workflow blocker, exhausted launch limits, invalid inputs,
unsupported capabilities, incomplete evidence or interruption. `failed` reports a
failed client run. Resolve recorded blockers through the existing approved handoff
resumption. Reconcile unfinished or failed attempts manually. Never delete reservations
to retry.

Keep the private trace and its evidence together. The loop checks prior handoffs against
their saved requests and responses. Counts include reserved attempts. Unknown usage
leaves the balance unknown. A larger token allowance cannot restore a spent balance.
The allowance controls admission and a client can overrun it. The delegation ceiling
is a lead input on each call. The loop does not schedule slices or persist policy.

### Next single-file pilot fixture

From the source checkout, use a fresh disposable repository with the `first_matches` stub
in `after.py` and an unchanged copy of `evals/fixtures/code-review/test_first_matches.py`.
Allow edits only to `after.py`. Require input-order prefix matching across the full input,
truncation after filtering and an empty list for nonpositive limits. Use two criteria
so the verifier can cite one probe per criterion. The first covers leading matches and
zero. The second covers interleaved matches in input order, truncation and negative limits.
Authorize both commands below for both roles.

```sh
python3 -B -m unittest -v test_first_matches
python3 -B -c 'from after import first_matches as f; import unittest; t = unittest.TestCase(); t.assertEqual(f(["x", "az", "b", "aa", "ab"], "a", 2), ["az", "aa"]); t.assertEqual(f(["a"], "a", -1), [])'
```

Also authorize source inspection and `git hash-object after.py` for candidate identity.
The lead checks the base, diff, unchanged tests and candidate hash independently and
confirms verifier isolation and read-only permissions from session and workspace evidence.

### Coordinate one step

Run the complete offline example from the toolkit root. The test uses fake clients for both
delegations. It previews and authorizes a Claude implementation, confirms the candidate,
records the approved transition, then requests a fresh Codex review. The simulated lead
checks the session and permissions before explicitly approving completion. The shared
allowance goes from 100 to 75 to 35 tokens. Neither launch writes a transition.

```sh
python3 -B -m unittest discover -s tests -p 'test_team_coordinator.py' -k CoordinatorTests.test_offline_workflow -v
```

Use `team_coordinator.step(path, client=..., skill=..., probes=..., ...)` or the CLI below
for a single delegation. Start with the current trace. For example, preview an approved
implementation from a trace ending in execute, using a real workspace and base identity.

```sh
python3 -B tooling/team_coordinator.py --trace trace.json --client claude \
  --skill implement --task T1 --workspace "${WORKSPACE:?absolute directory}" \
  --base "${BASE:?approved revision}" --probe 'inspect status.py' \
  --model claude-sonnet-4-6 --reasoning-effort low --remaining-tokens 12000
```

Without `--authorize`, the coordinator validates the selected skill, client capabilities,
permissions, evidence and balance without launching or reserving a session. Inspect the
returned brief and controls. To launch once, repeat the same command with
`--authorize "$DELEGATION_ID"` using the reviewed preview's `delegation_id`. Also supply
`--allow-write` for implementation only. The ID binds the trace, workspace, brief, client,
requirements and timeout. A brief's execution or review ID cannot authorize this command.

Save the JSON result privately. Its `brief` and the evidence directory's `response.json`
are inputs to the existing lead confirmation and approval commands. Extract the brief with
`python3 -c 'import json,sys; json.dump(json.load(sys.stdin)["brief"],sys.stdout)' < result.json > brief.json`.
Stop and reconcile any failed or interrupted attempt. A completed client run can still
propose a blocked transition. Review the candidate and record the approved proposal before
preparing the next step.

After the lead records verify, preview a different client using the recorded task,
workspace, base and remaining allowance.

```sh
python3 -B tooling/team_coordinator.py --trace trace.json --client codex \
  --skill review-code --probe 'inspect status.py' --require sandbox
```

Use a fresh delegation ID for each step. The first launch requires a positive allowance.
Later steps may lower the recorded balance. Keep the trace and execution evidence together.
Missing evidence, unresolved usage, exhaustion and existing reservations stop execution.
Blocked work requires lead resolution through `team_handoff.py --resume` and explicit
approval. The coordinator cannot resume, approve or select another slice automatically.

### Run one authorized delegation

Use `tooling/team_execution.py` with one explicit client per invocation. Exercise both paths
offline from the toolkit root with fake clients.

```sh
python3 -B -m unittest discover -s tests -p 'test_team_codex.py' -v
python3 -B -m unittest discover -s tests -p 'test_team_execution.py' -v
```

For real execution use a trusted POSIX checkout, client executable and configuration, and an
absolute workspace. Keep the trace, saved brief and evidence outside that workspace. Review
project instructions, permissions and external tools before authorizing. Keep previous verdicts
out of readable context. A fresh session alone cannot establish independent verification.

Given a trace ending in verification with recorded implementation identity, choose **one**
client. These examples launch a real session only when you supply the matching `REVIEW_ID`.
Use the actual remaining allowance. Inspect the generated brief, client and controls before
setting `REVIEW_ID` to the approved `response.review_id`.

```sh
python3 -B tooling/team_brief.py --skill review-code --probe 'inspect status.py' \
  --remaining-tokens 12000 < trace.json > review.json
python3 -B tooling/team_execution.py --client codex --require sandbox \
  --trace trace.json --brief review.json --authorize "${REVIEW_ID:?approve the Codex brief first}"
```

```sh
python3 -B tooling/team_brief.py --skill review-code --probe 'inspect status.py' \
  --model claude-sonnet-4-6 --reasoning-effort low --remaining-tokens 12000 \
  < trace.json > review.json
python3 -B tooling/team_execution.py --client claude --require json-schema \
  --trace trace.json --brief review.json --authorize "${REVIEW_ID:?approve the Claude brief first}"
```

The Python entry point is `team_execution.execute(path, brief, client=..., authorize=...)`.
Pass `required` as a collection of capabilities, or repeat `--require` on the CLI. Declare
requirements such as `shell` explicitly. The runner cannot infer them from prose probes.
Both paths require a fresh session, structured response and role-specific permission.
Implementers require the matching `execution_id` and `--allow-write`. Verifiers reject that
flag. Unsupported capabilities stop before reservation. There is no client fallback.

- [Codex exec](https://developers.openai.com/codex/noninteractive/) retains the original
  `tooling/team_codex.py` entry point. It uses ephemeral JSONL, requests read-only or
  workspace-write sandboxing and passes model and reasoning settings through to Codex.
  Verification requires support for `--output-schema`. The runner saves the schema
  alongside the request outside the workspace. Codex can use shell tools. Ensure the toolkit
  is readable. Workspace-write can exceed the listed scope, so inspect actual changes.
- [Claude Code print mode](https://code.claude.com/docs/en/cli-reference) requires a recent
  CLI supporting `--restricted` and [bare mode authentication](https://code.claude.com/docs/en/headless)
  (for the Anthropic API, set `ANTHROPIC_API_KEY`). It uses a new UUID, no persistence,
  inline role and selected SKILL.md, and a JSON schema derived from the response template.
  Skill discovery is disabled. Supply required references in the workspace or report gaps.
  Explicit effort supports low, medium or high with `claude-sonnet-4-6` or `claude-opus-4-6`.
  Omit effort for other models. Client support and access still depend on the installation.
  [Permission rules](https://code.claude.com/docs/en/permissions) use `dontAsk`, no MCP
  tools and only Read, Grep and Glob for verification. Implementation adds Edit and Write
  with literal scope rules for simple relative file paths. No shell, subagents or OS sandbox
  are provided by this adapter. Check managed policy and actual effects independently.
  This path has fake-client coverage only. Require `shell` for the `first_matches` pilot
  so an incompatible client stops before launch. Claude cannot run the Python probes or
  Git commands through this adapter. Report unavailable checks as gaps and keep required
  verification blocked.

The report includes the session, exit status, usage, remaining allowance, evidence directory
and a preview for a valid response. The preview stays blocked pending the lead's own evidence.
Check the actual candidate or isolation and read-only controls. Use the saved `response.json`
with the original brief and `team_handoff.py` to preview again with `--candidate` or `--confirm`.
For example, after confirming the verifier session and inspecting the evidence, use

```sh
python3 -B tooling/team_handoff.py --trace trace.json --brief review.json \
  --confirm "$SESSION" fresh-session "$ISOLATION_SOURCE" "$READ_ONLY_SOURCE" \
  < "$EVIDENCE/response.json"
```

Review the resulting proposal before using `--approve`. Launch authorization never records
a workflow transition.

Keep the private `trace.json.codex-runs/` directory with the trace. Both clients use this
historical name to preserve previous reservations and balances. It holds each reservation,
request, raw events, stderr and available results. These files may contain sensitive data.
The adapter reserves one invocation per slice and state entry, including across brief changes.
A timeout (default 900 seconds), missing result or failure requires manual reconciliation of
side effects and spend. Inspect the evidence before continuing manually. Never remove a
reservation or rename a trace to retry.

Use a positive remaining allowance shared across the trace. Each later allowance must fit
the previous balance. The report preserves `native_usage` and counts normalized input plus
output once. Codex cached input and reasoning output are subsets. Claude input adds uncached
input, cache reads and cache creation once each. Per-model and cache-duration details never
add a second charge. Missing Claude cache counters leave the balance unknown. These totals
measure tokens, with no assumed equivalence in billing or quota. Compare `prompt_bytes`,
reported input, cache counters and available turn counts to investigate overhead. They cannot
isolate exact overhead tokens. Inspect `overrun_tokens` even on successful runs. The first
Codex AM-1 pilot used 56,123 tokens against 12,000 allowed, including 49,986 cached input.
There is no in-flight token cutoff. Exhaustion,
estimated or unavailable usage, and unresolved runs prevent further launches on the trace.
The helper does not estimate spend or replenish budgets.

### Before concurrent edits

- Agree on one accountable owner per deliverable. Reference the existing issue or plan for
  scope, acceptance criteria, dependencies and open decisions. Identify each repository,
  target branch and exact base commit. Use Git for revisions, the PR/MR for review and
  approvals, and CI for check results. Link to those records instead of maintaining a team log.
- Distinguish **ready to implement** from **ready to merge**. An agreed interface can let a
  consumer start against a fixture before the provider lands. Hold dependent decisions until
  resolved and continue independent work.
- Provision authorized worktrees per repository being changed. Read-only context needs no
  dedicated worktree. One owner may edit several repositories. Count workspaces by concurrent
  writers in each repository, independently of team size. Give each concurrent writer there
  a separate branch and worktree from the agreed base. Verify repository, path, branch,
  revision and permissions before edits, including for client-provisioned worktrees.
- Worktrees are not security sandboxes. Check for shared credentials, Terraform state,
  databases and environments. Use isolated disposable targets or coordinate exclusive access
  through existing project controls. Block unsafe side effects until authorized and safe.

### Deliver and integrate

Use the existing implement, test-code and review-code skills as applicable. Run local checks
and inspect the diff. Check each remote action against explicit authorization for the action,
repository and target. Reuse valid grants without asking again. Pause for authorization
outside that scope. Client permission gates and project approvals still apply. Request
independent human or agent review under project policy. Address findings in the original
worktree and PR/MR, observe the correction limit and refresh checks and applicable approvals
after changes.

The lead checks mergeability and verifies the combined behavior against the approved criteria.

- **Monorepo.** Overlapping edits raise integration risk but may proceed in separate worktrees.
  Reconcile conflicts and test the combined revision against the current target, using a merge
  queue or train where configured. Review semantic interactions even across disjoint files.
- **Polyrepo.** Link the provider and consumer PRs/MRs. Verify the actual combination of
  repository commits or immutable artifacts in the integration job. Check compatibility of
  intermediate versions and agree on merge and rollout order.

If the candidate changes, refresh affected evidence. Merge only with authority and all required
reviews, approvals and CI checks satisfied. Never bypass them. Confirm the landed result.

### Resume and clean up

On interruption, locate the original worktree and reconcile its status, commits and diff with
the ticket, handoff, review and CI. Inspect staged, unstaged and untracked changes separately.
Confirm ownership before resuming. Preserve local work, pending decisions and spent
correction rounds. Check external effects before retrying.

Before authorized cleanup, verify the intended changes landed in the correct target. For squash
or rebase merges, compare the reviewed changes with the landed diff and PR/MR record because
commit IDs may differ. Inspect staged, unstaged, untracked and valuable ignored files and any
extra commits. Confirm no other session needs the workspace. Remove only the clean, accounted-for
worktree and its disposable branch. Preserve uncertain or unmerged work and stop on refusal
instead of forcing removal. After a squash merge, Git may refuse ordinary branch deletion
even when the trees match. Keep the branch in that case.
