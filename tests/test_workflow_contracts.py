"""Check the checked-in workflow and paired transition evidence."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from toolkit.teams.contracts import load_contract, validate_contract, validate_trace, validate_transition

CONTRACT = ROOT / "workflows" / "change-delivery" / "contract.json"


class WorkflowContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.contract = load_contract(CONTRACT)

    def test_loader_rejects_duplicate_json_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            contract = Path(directory) / "contract.json"
            contract.write_text('{"roles": {"lead": [], "lead": []}}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "contract.json: duplicate JSON key 'lead'"):
                load_contract(contract)

    def test_invalid_contracts(self):
        for field, value, message in (
            ("schema_version", True, "schema_version"),
            ("roles", {"missing": ["implement"]}, "missing role brief"),
            ("roles", {"lead": ["unknown-skill"]}, "unknown skill"),
            ("roles", {"lead": ["implement", "implement"]}, "duplicate"),
            ("states", self.contract["states"] | {"plan": "missing"}, "unknown role"),
            ("transitions", [{"from": "intake", "to": "missing", "kind": "advance"}], "unknown state"),
            ("transitions", self.contract["transitions"][:1], "unreachable"),
            ("transitions", self.contract["transitions"] + [self.contract["transitions"][0]], "duplicate"),
            ("transitions", [{"from": "verify", "to": "execute", "kind": "advance"}], "invalid edge"),
            ("correction_limit", None, "correction_limit"),
        ):
            with self.subTest(field=field, message=message), self.assertRaisesRegex(ValueError, message):
                validate_contract(self.contract | {field: value}, CONTRACT)

    def transition(self, source, destination, **overrides):
        return {
            "from": source, "to": destination, "slice": "feature",
            "dependencies": {"baseline": [], "feature": ["baseline"]},
            "completed": ["baseline"], "gates": {}, "corrections_before": 0,
            "corrections_after": 0, "scope": "summary.py", "authority": "approved ticket",
            **overrides,
        }

    def assert_pair(self, evidence, message, **overrides):
        validate_transition(self.contract, evidence)
        with self.assertRaisesRegex(ValueError, message):
            validate_transition(self.contract, evidence | overrides)

    def test_direct_and_planned_execution_require_completed_dependencies(self):
        for source in ("intake", "plan"):
            with self.subTest(source=source):
                evidence = self.transition(source, "execute")
                self.assert_pair(evidence, "incomplete prerequisite", completed=[])
                self.assert_pair(evidence, "dependency cycle", dependencies={
                    "baseline": ["feature"], "feature": ["baseline"],
                })
                self.assert_pair(evidence, "unknown dependency", dependencies={
                    "feature": ["missing"],
                })

    def test_required_gate(self):
        approval = {"status": "approved", "action": "apply", "scope": "feature",
                    "target": "local tree", "source": "user decision"}
        evidence = self.transition("plan", "execute", gates={"project-approval": approval})
        self.assert_pair(evidence, "project-approval.*denied",
                         gates={"project-approval": approval | {"status": "denied"}})
        self.assert_pair(evidence, "source",
                         gates={"project-approval": approval | {"source": ""}})

    def observations(self, outcome):
        return {"AM-1": {"candidate": "revision+tree", "outcome": outcome, "probe": "boundary check"}}

    def test_completion_requires_matching_passing_evidence(self):
        evidence = self.transition("verify", "complete", candidate="revision+tree",
                                   criteria=["AM-1"], observations=self.observations("passed"))
        self.assert_pair(evidence, "stale evidence", candidate="revision+new-tree")
        self.assert_pair(evidence, "missing passing evidence", observations={})
        self.assert_pair(evidence, "missing passing evidence", observations=self.observations("blocked"))
        self.assert_pair(evidence, "is not allowed", **{"from": "execute"})

    def test_entering_verification_requires_candidate_and_check_metadata(self):
        evidence = self.transition("execute", "verify", candidate="revision+tree",
                                   criteria=["AM-1"], changed_paths=["summary.py"], checks=["unit suite passed"])
        self.assert_pair(evidence, "candidate", candidate="")
        self.assert_pair(evidence, "changed_paths", changed_paths="summary.py")
        self.assert_pair(evidence, "checks", checks=None)

    def test_correction_consumes_last_round_and_requires_a_failure(self):
        evidence = self.transition("verify", "execute", candidate="revision+tree",
                                   criteria=["AM-1"], observations=self.observations("failed"),
                                   correction={"criterion": "AM-1", "edit": "fix boundary"},
                                   corrections_before=1, corrections_after=2)
        self.assert_pair(evidence, "correction budget exhausted", corrections_before=2, corrections_after=3)
        self.assert_pair(evidence, "correction count", corrections_after=1)
        self.assert_pair(evidence, "missing failed evidence", observations=self.observations("passed"))

    def test_block_and_resume_preserve_state_and_budget(self):
        blocker = {"action": "apply", "cause": "pending approval", "resume_state": "execute"}
        gate = {"status": "pending", "action": "apply", "scope": "feature",
                "target": "local tree", "source": None}
        blocked = self.transition("execute", "blocked", blocker=blocker,
                                  gates={"project-approval": gate},
                                  corrections_before=1, corrections_after=1)
        validate_transition(self.contract, blocked)
        resumed = blocked | {
            "from": "blocked", "to": "execute", "resolution": "confirmed decision",
            "gates": {"project-approval": gate | {"status": "approved", "source": "user"}},
        }
        self.assert_pair(resumed, "resume state", to="verify")
        self.assert_pair(resumed, "correction count", corrections_after=0)
        self.assert_pair(resumed, "resolution", resolution="")
        self.assert_pair(resumed, "project-approval.*pending", gates=blocked["gates"])

    def test_trace_keeps_blocked_slice_separate_and_restores_the_saved_checkpoint(self):
        gate = {"status": "pending", "action": "apply", "scope": "feature",
                "target": "local tree", "source": None}
        blocker = {"action": "apply", "cause": "pending approval", "resume_state": "execute"}
        pending = self.transition("execute", "blocked", blocker=blocker,
                                  gates={"project-approval": gate},
                                  corrections_before=1, corrections_after=1)
        trace = [
            self.transition("intake", "plan", criteria=["AM-1"]),
            self.transition("plan", "execute"),
            self.transition("execute", "verify", candidate="revision+tree",
                            changed_paths=["summary.py"], checks=["baseline suite passed"],
                            criteria=["AM-1"]),
            self.transition("verify", "execute", candidate="revision+tree", criteria=["AM-1"],
                            observations=self.observations("failed"), corrections_after=1,
                            correction={"criterion": "AM-1", "edit": "fix equality"}),
            pending,
            self.transition("intake", "execute", slice="independent",
                            criteria=["NOTE-1"],
                            dependencies={"feature": ["baseline"], "baseline": [], "independent": []}),
        ]
        # Simulate a fresh session reading the supplied checkpoint from a project artifact.
        trace = json.loads(json.dumps(trace))
        self.assertEqual(pending, trace[-2])
        resumed = pending | {
            "from": "blocked", "to": "execute", "resolution": "approved scope",
            "gates": {"project-approval": gate | {"status": "approved", "source": "user"}},
        }
        validate_trace(self.contract, [*trace, resumed])
        for message, overrides in (
            ("recorded blocker", {"blocker": blocker | {"action": "other"}}),
            ("matching decision", {"gates": {}}),
            ("matching decision", {"gates": {"project-approval": resumed["gates"]["project-approval"]
                                            | {"target": "another tree"}}}),
            ("count changed", {"corrections_before": 0, "corrections_after": 0}),
            ("reported complete", {"completed": ["baseline", "feature"]}),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                validate_trace(self.contract, [*trace, resumed | overrides])
        with self.assertRaisesRegex(ValueError, "expected previous state"):
            validate_trace(self.contract, [*trace, resumed, resumed])

    def test_trace_rechecks_changed_candidate_after_resuming_verification(self):
        entering = self.transition("execute", "verify", candidate="revision+tree",
                                   changed_paths=["summary.py"], checks=["suite passed"],
                                   criteria=["AM-1", "AM-2"])
        blocker = {"action": "probe", "cause": "interrupted", "resume_state": "verify"}
        trace = [
            self.transition("intake", "execute", criteria=["AM-1", "AM-2"]),
            entering,
            self.transition("verify", "blocked", blocker=blocker),
            entering | {"from": "blocked", "blocker": blocker, "resolution": "probe available",
                        "candidate": "revision+new-tree"},
        ]
        observations = self.observations("passed")
        observations["AM-2"] = observations["AM-1"]
        completion = self.transition("verify", "complete", criteria=["AM-1", "AM-2"],
                                     candidate="revision+tree", observations=observations)
        with self.assertRaisesRegex(ValueError, "candidate changed"):
            validate_trace(self.contract, [*trace, completion])
        fresh = {name: item | {"candidate": "revision+new-tree"} for name, item in observations.items()}
        completion |= {"candidate": "revision+new-tree", "observations": fresh}
        validate_trace(self.contract, [*trace, completion])
        with self.assertRaisesRegex(ValueError, "criteria changed"):
            validate_trace(self.contract, [*trace, completion | {
                "criteria": ["AM-1"], "observations": {"AM-1": fresh["AM-1"]},
            }])

    def test_contract_declares_optional_routes_without_a_python_edge_list(self):
        transitions = [edge for edge in self.contract["transitions"]
                       if (edge["from"], edge["to"]) != ("intake", "execute")]
        planned_only = self.contract | {"transitions": transitions, "gate_kinds": ["decision"]}
        validate_contract(planned_only, CONTRACT)
        with self.assertRaisesRegex(ValueError, "is not allowed"):
            validate_transition(planned_only, self.transition("intake", "execute"))
        validate_trace(planned_only, [
            self.transition("intake", "plan", criteria=["AM-1"]),
            self.transition("plan", "execute"),
        ])

    def test_contract_rejects_bypasses_cycles_and_dead_ends(self):
        transitions = self.contract["transitions"]
        for message, edges in (
            ("invalid edge", [*transitions, {"from": "intake", "to": "complete", "kind": "advance"}]),
            ("contain a cycle", [*transitions, {"from": "plan", "to": "intake", "kind": "advance"}]),
            ("without an advance route", [edge for edge in transitions
                                          if (edge["from"], edge["to"]) != ("plan", "execute")]),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                validate_contract(self.contract | {"transitions": edges}, CONTRACT)

    def test_trace_preserves_approved_plan_before_first_verification(self):
        planned = self.transition("intake", "plan", criteria=["AM-1", "AM-2"], completed=[])
        start = self.transition("plan", "execute")
        verify = self.transition("execute", "verify", candidate="revision+tree",
                                 criteria=["AM-1", "AM-2"], changed_paths=["summary.py"], checks=["ran"])
        validate_trace(self.contract, [planned, start, verify])
        for message, trace in (
            ("prerequisites changed", [planned, start | {"dependencies": {"feature": []}, "completed": []}]),
            ("scope changed", [planned, start | {"scope": "another file"}]),
            ("authority changed", [planned, start | {"authority": "another ticket"}]),
            ("criteria changed", [planned, start, verify | {"criteria": ["AM-1"]}]),
            ("approved.*criteria", [self.transition("intake", "execute")]),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                validate_trace(self.contract, trace)

        replan = self.transition("execute", "plan", criteria=["AM-1"],
                                 scope="updated scope", authority="approved revised ticket",
                                 dependencies={"feature": []}, completed=[])
        revised = {field: replan[field] for field in ("scope", "authority", "dependencies", "completed")}
        validate_trace(self.contract, [
            planned, start, replan, self.transition("plan", "execute", **revised),
            verify | revised | {"criteria": ["AM-1"]},
        ])

    def test_trace_requires_included_prerequisite_to_complete_before_use(self):
        feature = self.transition("intake", "execute", criteria=["AM-1"])
        baseline = self.transition("intake", "plan", slice="baseline",
                                   dependencies={"baseline": []}, completed=[], criteria=["BASE-1"])
        # A completed prerequisite outside the trace remains an admissible supplied input.
        validate_trace(self.contract, [feature])
        with self.assertRaisesRegex(ValueError, "baseline: reported complete before verification"):
            validate_trace(self.contract, [feature, baseline])
        baseline |= {"scope": "baseline checks", "authority": "baseline ticket"}
        validate_trace(self.contract, [
            baseline,
            baseline | {"from": "plan", "to": "execute"},
            baseline | {"from": "execute", "to": "verify", "candidate": "baseline+tree",
                        "changed_paths": [], "checks": ["baseline verified"]},
            baseline | {"from": "verify", "to": "complete", "candidate": "baseline+tree",
                        "observations": {"BASE-1": {"candidate": "baseline+tree", "outcome": "passed",
                                                     "probe": "baseline check"}}},
            feature,
        ])

    def test_trace_requires_new_candidate_after_correction_even_across_replanning(self):
        verify = self.transition("execute", "verify", candidate="revision+tree", criteria=["AM-1"],
                                 changed_paths=["summary.py"], checks=["ran"])
        prefix = [
            self.transition("intake", "execute", criteria=["AM-1"]),
            verify,
            self.transition("verify", "execute", candidate="revision+tree", criteria=["AM-1"],
                            observations=self.observations("failed"), corrections_after=1,
                            correction={"criterion": "AM-1", "edit": "fix boundary"}),
        ]
        count = {"corrections_before": 1, "corrections_after": 1}
        resumed = [
            self.transition("execute", "plan", criteria=["AM-1"], **count),
            self.transition("plan", "execute", **count),
        ]
        for history in (prefix, [*prefix, *resumed]):
            with self.assertRaisesRegex(ValueError, "correction requires a new candidate"):
                validate_trace(self.contract, [*history, verify | count])
            validate_trace(self.contract, [*history, verify | count | {"candidate": "revision+fixed"}])
        with self.assertRaisesRegex(ValueError, "correction count changed"):
            validate_trace(self.contract, [*prefix, resumed[0] | {
                "corrections_before": 0, "corrections_after": 0,
            }])

    def test_resumed_trace_honors_early_stop_and_exhausted_budget(self):
        def verify(candidate, count):
            return self.transition("execute", "verify", candidate=candidate, criteria=["AM-1"],
                                   changed_paths=["summary.py"], checks=["ran"],
                                   corrections_before=count, corrections_after=count)

        def correct(candidate, count):
            return self.transition(
                "verify", "execute", candidate=candidate, criteria=["AM-1"],
                observations={"AM-1": self.observations("failed")["AM-1"] | {"candidate": candidate}},
                correction={"criterion": "AM-1", "edit": "scoped repair"},
                corrections_before=count, corrections_after=count + 1,
            )

        interrupted = {"action": "continue correction", "cause": "interrupted", "resume_state": "execute"}
        pause = self.transition("execute", "blocked", blocker=interrupted,
                                corrections_before=1, corrections_after=1)
        trace = [
            self.transition("intake", "execute", criteria=["AM-1"]),
            verify("revision+initial", 0),
            correct("revision+initial", 0),
            pause,
            pause | {"from": "blocked", "to": "execute", "resolution": "reread saved ticket"},
            verify("revision+attempt-one", 1),
        ]
        # A repeated failure without new evidence may stop below the hard limit.
        stopped = self.transition("verify", "blocked", corrections_before=1, corrections_after=1,
                                  blocker={"action": "AM-1 acceptance", "cause": "same failure; no new evidence",
                                           "resume_state": "verify"})
        validate_trace(self.contract, [*trace, stopped])
        # A separate fixture branch supplies a new scoped attempt. Recovery spent the same budget.
        trace += [correct("revision+attempt-one", 1), verify("revision+attempt-two", 2)]
        validate_trace(self.contract, trace)
        with self.assertRaisesRegex(ValueError, "correction budget exhausted"):
            validate_trace(self.contract, [*trace, correct("revision+attempt-two", 2)])
