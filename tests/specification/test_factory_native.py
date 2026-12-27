"""Opt-in offline checks using local evidence or an installed native sandbox."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from toolkit.factory.isolation import backend, environment_keys, prefix, runtime
from toolkit.teams import codex, execution, handoff


class FactoryNative(unittest.TestCase):
    def test_check_metadata_is_limited_to_hidden_parents(self):
        home = Path.home().resolve()
        root = home / ".factory"
        work = root / "run" / "evidence" / "scratch"
        command = prefix("sandbox-exec", root, (), work, "check")
        parents = [arg.split("=", 1)[1] for arg in command if arg.startswith("PARENT")]
        self.assertEqual(parents, list(map(str, (work.parent, root / "run", root, home))))
        grants = [line for line in command[-1].splitlines() if "PARENT" in line]
        self.assertEqual(grants, [
            f'(allow file-read-metadata (literal (param "PARENT{i}")))' for i in range(len(parents))
        ])

    @unittest.skipUnless(sys.platform == "darwin" and os.getenv("FACTORY_TEST_NODE") == "1",
                         "requires native Seatbelt and Node")
    def test_check_node_entry_point(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp).resolve()
            root = home / ".factory"
            repo = home / "checkout"
            repo.mkdir()
            work = root / "run" / "evidence" / "scratch"
            candidate = work / "candidate"
            candidate.mkdir(parents=True)
            hidden = [home / "credentials", root / "factory.yaml", work.parent / "log", repo / "source"]
            for path in hidden:
                path.touch()
            (candidate / "check.cjs").write_text("""
const fs = require('node:fs');
const assert = require('node:assert/strict');
const denied = {code: 'EPERM'};
assert.equal(fs.realpathSync(__filename), __filename);
for (const path of process.argv.slice(2)) {
    assert.throws(() => fs.lstatSync(path), denied);
    assert.throws(() => fs.readFileSync(path), denied);
}
for (const parent of ['../..', '../../..', '../../../..', '../../../../..']) {
    assert.ok(fs.lstatSync(parent).isDirectory());
    assert.throws(() => fs.readdirSync(parent), denied);
}
fs.writeFileSync('output', 'ok');
assert.throws(() => fs.writeFileSync('../../escape', 'x'), denied);
require('node:net').connect(1, '127.0.0.1')
    .on('error', error => assert.equal(error.code, 'EPERM'))
    .on('connect', () => assert.fail('network allowed'));
""")
            with patch.object(Path, "home", return_value=home):
                launch = prefix(backend("system"), root, [repo], work, "check", shutil.which("node"))
            result = subprocess.run([*launch, "node", "check.cjs", *hidden], cwd=candidate,
                                    env={"PATH": os.environ["PATH"]}, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(os.getenv("FACTORY_REPLAY_EVIDENCE"), "requires recorded StageFlow evidence")
    def test_recorded_handoff(self):
        evidence = Path(os.environ["FACTORY_REPLAY_EVIDENCE"])
        run, = (evidence / "trace.json.codex-runs").iterdir()
        brief = execution.decode((run / "request.json").read_bytes())["brief"]
        report = execution.decode((run / "result.json").read_bytes())
        response = codex.read_turn(run / "events.jsonl", report)
        expected = brief["response"]["execution_id"]
        self.assertEqual([i for i, c in enumerate(expected) if response["execution_id"][i] != c], [28])
        self.assertEqual(report["usage"]["total_tokens"], 36757)
        self.assertIn("exit 127", report["sandbox_denial"])
        trace = evidence / "trace.json"
        with self.assertRaisesRegex(ValueError, "stale or mismatched execution_id"):
            handoff.advance(trace, brief=brief, response=response)
        with self.assertRaisesRegex(ValueError, "expected changed paths"):
            handoff.advance(trace, brief=brief, response=dict(response, execution_id=expected))

    @unittest.skipUnless(os.getenv("FACTORY_TEST_NODE") == "1", "requires native Codex, Node and npm")
    def test_native_toolchain(self):
        env = {k: os.environ[k] for k in environment_keys("codex") if k in os.environ}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            work = root / "candidate"
            repo = root / "repo"
            repo.mkdir()
            from toolkit.factory.workspace import create, git, revision, tree_entries
            git(repo, "init", "--template=")
            (repo / "source").touch()
            git(repo, "add", "source")
            git(repo, "-c", "user.name=fixture", "-c", "user.email=test@example.invalid", "commit", "-m", "base")
            base = revision(str(repo))
            create(str(repo), base, work, "feature/test", tree_entries(repo, base))
            (root / "factory.yaml").touch()
            for role in ("implement", "review"):
                with runtime((backend("system"), root, (str(repo),)), work, role, "codex",
                             shutil.which("codex"), ["source"]) as launch:
                    for command, allowed in (("cat source", True), ("node --version", True),
                                             ("npm --version", True), ("echo x > source", role == "implement"),
                                             ("git add source", False), ("echo x >> .git", False),
                                             ("echo x >> ../repo/.git/config", False),
                                             ("echo x > ../repo/source", False), ("echo x > other", False), ("cat ../factory.yaml", False)):
                        result = subprocess.run([*launch, "sandbox", "-P", "factory", "-C", str(work),
                                                 "/bin/sh", "-c", command], env=env, cwd=work,
                                                capture_output=True, timeout=20)
                        self.assertEqual(result.returncode == 0, allowed, (role, command, result.stderr))
