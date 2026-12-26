"""Drive real Teams execution and recovery with disposable GitHub and Codex transports."""

from base64 import b64encode
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from toolkit.factory import load_factory
from toolkit.factory.delivery import run
from toolkit.factory.github import WORKFLOW, changes

BASE, HEAD = "a" * 40, "b" * 40
BEFORE = b"      - uses: astral-sh/setup-uv@" + b"1"*40 + b" # v10.4.0\n"
AFTER = BEFORE.replace(b"1"*40, b"2"*40).replace(b"10.4.0", b"10.4.2")


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.config = root / "config"
        shutil.copytree(ROOT / "docs/examples/github", self.config)
        self.project = self.config / "skills.yaml"
        self.state = root / "state"
        self.state.mkdir(mode=0o700)
        work = root / "work"
        work.mkdir()
        self.workflow = work / WORKFLOW
        self.workflow.parent.mkdir(parents=True)
        self.workflow.write_bytes(BEFORE)
        self.options = dict(team="maintenance", project="skills", repository="ih0r-d/skills", number=7,
                            base=BASE, head=HEAD, workspace=work, state=self.state, model="example", gates={
                                "client-approval": dict(status="approved", action="dependency-update",
                                                        scope=WORKFLOW, target=f"1467313829/7/{BASE}/{HEAD}",
                                                        source="fixture isolation and client grant")})
        repo = {"id": 1467313829}
        self.pr = dict(number=7, state="open", draft=False, changed_files=1,
                       user=dict(id=49699333, login="dependabot[bot]"),
                       base=dict(repo=repo, sha=BASE, ref="main"), head=dict(repo=repo, sha=HEAD))
        self.job = dict(id=1, name="static-checks", run_id=8, head_sha=HEAD, status="completed", conclusion="success")
        self.ci = dict(id=8, repository=repo, head_repository=repo, workflow_id=426695343, run_attempt=1,
                       actor=self.pr["user"], path=WORKFLOW,
                       head_sha=HEAD, event="push", status="completed", conclusion="success")
        jobs = [self.job, dict(self.job, id=2, name="validate (ubuntu-latest, 3.10)")]
        self.api = {"/pulls/7": self.pr,
                    f"/actions/workflows/426695343/runs?head_sha={HEAD}&event=push":
                        dict(total_count=1, workflow_runs=[self.ci]),
                    "/actions/runs/8/attempts/1/jobs?per_page=100": dict(total_count=2, jobs=jobs)}
        for rev, raw, tree, blob in [(BASE, BEFORE, "c"*40, "d"*40), (HEAD, AFTER, "e"*40, "f"*40)]:
            self.api[f"/git/commits/{rev}"] = dict(sha=rev, tree=dict(sha=tree), parents=[dict(sha=BASE)])
            self.file = dict(path=WORKFLOW, type="blob", mode="100644", sha=blob, size=len(raw))
            self.api[f"/git/trees/{tree}?recursive=1"] = dict(sha=tree, truncated=False, tree=[self.file])
            self.api[f"/git/blobs/{blob}"] = dict(
                sha=blob, encoding="base64", content=b64encode(raw).decode())
        self.enterContext(patch("socket.socket", side_effect=AssertionError))
        self.enterContext(patch("toolkit.factory.delivery.GitHub.request",
                                side_effect=lambda path: deepcopy(self.api[path])))
        self.client = self.enterContext(patch("subprocess.run", side_effect=self.launch))

    def launch(self, command, *, input, stdout, **kwargs):
        brief = json.loads(input.splitlines()[-1])
        response = brief["response"]
        probe, = brief["probes"]
        self.assertEqual(command[0], "codex")
        self.assertLessEqual(set(kwargs["env"]), {"PATH", "HOME", "CODEX_HOME", "LANG"})
        sandbox = command[command.index("--sandbox") + 1]
        if brief["state"] == "execute":
            self.assertEqual(sandbox, "workspace-write")
            self.workflow.write_bytes(AFTER)
            response.update(candidate=HEAD, changed_paths=[WORKFLOW], evidence="setup-uv v10.4.2")
            response["checks"][probe].update(candidate=HEAD, outcome="passed", result="setup-uv v10.4.2")
            for probes in response["criterion_probes"].values():
                probes.append(probe)
        else:
            self.assertEqual(sandbox, "read-only")
            self.assertEqual(self.workflow.read_bytes(), AFTER)
            response.update(context="fresh", prior_verdict_visible=False, read_only=True)
            for observation in response["observations"].values():
                observation.update(outcome="passed", probe=probe, result="setup-uv v10.4.2")
        events = [dict(type="thread.started", thread_id=brief["state"]), dict(type="turn.started"),
                  dict(type="item.completed", item=dict(type="agent_message", text=json.dumps(response))),
                  dict(type="turn.completed", usage=dict(input_tokens=12, output_tokens=3))]
        for event in events:
            stdout.write(json.dumps(event).encode() + b"\n")
        return subprocess.CompletedProcess(command, 0)

    def invoke(self, **options):
        factory = load_factory("factory.yaml", trusted_root=self.config)
        return run(factory, **(self.options | options))

    def automatic(self):
        self.project.write_text(self.project.read_text().replace("manual", "automatic"))
        return self.invoke()["assignment"]

    def finish(self, result):
        self.assertEqual(result["reason"], "independence confirmation")
        confirmation = dict(session=result["session"], isolation="fresh-session",
                            source="fixture session", read_only_source="fixture tools")
        proposal = self.invoke(confirmation=confirmation)["proposal"]
        self.assertEqual(proposal["to"], "complete")
        result = self.invoke(confirmation=confirmation, approve=proposal["proposal_id"])
        self.assertEqual(result["disposition"], "human review")
        self.assertEqual((result["head"], result["runs"], result["tokens_used"]), (HEAD, {"426695343": 8}, 30))
        self.assertEqual(self.invoke(), result)
        self.assertEqual(self.client.call_count, 2)

    def test_manual(self):
        preview = self.invoke()["preview"]
        self.assertEqual(self.invoke(authorize="wrong")["status"], "blocked")
        self.client.assert_not_called()
        edit = self.invoke(authorize=preview["delegation_id"])
        self.assertEqual(edit["proposal"]["to"], "verify")
        review = self.invoke(approve=edit["proposal"]["proposal_id"])["preview"]
        self.assertEqual(review["permission"], "read-only")
        self.finish(self.invoke(authorize=review["delegation_id"]))

    def test_automatic(self):
        grant = self.automatic()
        self.client.assert_not_called()
        self.finish(self.invoke(authorize=grant))

    def test_stale_and_untrusted(self):
        grant = self.automatic()
        for data, key, value in [(self.pr, "draft", True), (self.pr["user"], "id", 3),
                                 (self.pr["head"], "sha", BASE), (self.pr["base"]["repo"], "id", 3),
                                 (self.ci, "event", "pull_request"), (self.ci, "head_sha", BASE),
                                 (self.ci, "run_attempt", 2), (self.job, "conclusion", "skipped"),
                                 (self.file, "mode", "120000"), (self.pr, "state", "closed")]:
            with self.subTest(key=key), patch.dict(data, {key: value}), self.assertRaises(ValueError):
                self.invoke(authorize=grant)
        with self.assertRaises(ValueError):
            self.invoke(authorize=grant, model="different")
        self.client.assert_not_called()

    def test_workspace_and_storage(self):
        grant = self.automatic()
        self.state.chmod(0o755)
        with self.assertRaises(ValueError):
            self.invoke(authorize=grant)
        self.state.chmod(0o700)
        self.workflow.rename(self.config / "outside")
        self.workflow.symlink_to(self.config / "outside")
        with self.assertRaises(ValueError):
            self.invoke(authorize=grant)
        self.client.assert_not_called()

    def test_interrupted_reservation(self):
        grant = self.automatic()
        self.client.side_effect = OSError("interrupted")
        self.assertEqual(self.invoke(authorize=grant)["status"], "failed")
        with self.assertRaises(ValueError):
            self.invoke(authorize=grant)
        self.client.assert_called_once()

    def test_drift_after_launch(self):
        grant = self.automatic()
        def drift(*args, **kwargs):
            self.pr["head"]["sha"] = BASE
            return self.launch(*args, **kwargs)
        self.client.side_effect = drift
        with self.assertRaises(ValueError):
            self.invoke(authorize=grant)
        self.client.assert_called_once()

    def test_unreported_change_outside_workflow(self):
        tree = self.api["/git/trees/" + "e"*40 + "?recursive=1"]
        tree["tree"].append(dict(path="extra", type="blob", mode="100644", sha="1"*40))
        with self.assertRaises(ValueError):
            self.invoke()
        self.client.assert_not_called()

    def test_only_existing_pins(self):
        self.assertEqual(len(changes(BEFORE, AFTER)), 1)
        for data in (BEFORE, AFTER.replace(b"setup-uv", b"other"),
                     AFTER + b"      - run: echo extra\n", AFTER.replace(b"2"*40, b"main")):
            with self.subTest(data=data), self.assertRaises(ValueError):
                changes(BEFORE, data)

    def test_configuration_and_gate(self):
        self.project.write_text(self.project.read_text().replace("manual", "unattended"))
        with self.assertRaises(ValueError):
            self.invoke()
        self.project.write_text(self.project.read_text().replace("execution: unattended", ""))
        self.assertEqual(self.invoke()["preview"]["client"], "codex")
        with self.assertRaises(ValueError):
            self.invoke(gates={})
        self.client.assert_not_called()

    def test_attempt_limit(self):
        self.project.write_text(self.project.read_text().replace("policy:", "policy:\n  max_attempts: 1"))
        grant = self.automatic()
        result = self.invoke(authorize=grant)
        self.assertEqual(result["reason"], "delegation limit")
        self.client.assert_called_once()

    def test_review_requires_matching_session_and_intact_evidence(self):
        result = self.invoke(authorize=self.automatic())
        confirmation = dict(session="execute", isolation="fresh-session", source="fixture",
                            read_only_source="fixture sandbox")
        self.assertEqual(self.invoke(confirmation=confirmation)["proposal"]["to"], "blocked")
        response = Path(result["evidence"]) / "response.json"
        data = json.loads(response.read_bytes())
        data["candidate"] = BASE
        response.write_text(json.dumps(data))
        self.assertEqual(self.invoke()["status"], "blocked")
        self.assertEqual(self.client.call_count, 2)
