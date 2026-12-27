"""Run the installed CLI and real checks with offline native client stand-ins."""

import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[2]

CLIENT = r'''
import json, os, sys
from pathlib import Path
if Path(sys.argv[0]).name == 'codex':
    import tomllib
    config = tomllib.loads((Path(os.environ['CODEX_HOME']) / 'config.toml').read_text())
    assert not config['features']['apps'] and not config['features']['plugins']
    assert config['project_doc_max_bytes'] == 0 and not config.get('mcp_servers')
    assert not config['features']['skill_mcp_dependency_install']
    assert config['default_permissions'] == 'factory'
    if sys.argv[1] == 'login':
        sys.exit(0)
    if sys.argv[1] == 'mcp':
        print('[]')
        sys.exit(0)
    if sys.argv[1] == 'sandbox':
        print('factory-probe-ok')
        sys.exit(0)
    assert '--sandbox' not in sys.argv
if '--help' in sys.argv:
    if Path(sys.argv[0]).name == 'codex':
        print('--json --ephemeral --cd --sandbox --skip-git-repo-check read-only --output-schema workspace-write')
    else:
        print('--bare --no-session-persistence --session-id --permission-mode dontAsk --strict-mcp-config '
              '--tools --allowedTools --disallowedTools --output-format --json-schema')
    sys.exit(0)
assert 'SECRET_SENTINEL' not in os.environ
assert ('ANTHROPIC_API_KEY' in os.environ) == ('--session-id' in sys.argv)
prompt = sys.stdin.read()
brief = json.loads(prompt.splitlines()[-1])
assert not Path('.agents').exists() and not Path('.codex').exists()
if '--session-id' in sys.argv:
    assert '--bare' in sys.argv and '--strict-mcp-config' in sys.argv and 'mcp__*' in sys.argv
else:
    skill = Path(prompt.split(f"Invoke ${brief['skill']} using ", 1)[1].split('. Follow', 1)[0])
    assert skill.is_absolute() and skill.is_file() and not skill.is_relative_to(Path.cwd())
for private in (Path('../factory.yaml'), Path('../../repo/src/main')) if '--session-id' in sys.argv else ():
    try:
        private.read_bytes()
    except (PermissionError, FileNotFoundError):
        continue
    raise AssertionError('unprotected file')
if '--output-schema' in sys.argv:
    schema = json.loads(Path(sys.argv[sys.argv.index('--output-schema') + 1]).read_text())
    key = 'execution_id' if brief['state'] == 'execute' else 'review_id'
    assert schema['properties'][key]['enum'] == [brief['response'][key]]
response = brief['response']
task = brief['task']
probe, = brief['probes']
session = brief['role']
usage = dict(input_tokens=10, output_tokens=2)
if brief['state'] == 'execute':
    assert brief['skill'] == 'implement'
    assert Path('src/main').read_text() == 'before'
    Path('src/main').write_text('after')
    if task == 'tools':
        tools = Path(sys.argv[0]).resolve().parents[2] / 'tools'
        assert config['permissions']['factory']['filesystem'][str(tools)] == 'read'
    if task == 'inject':
        Path('.codex').mkdir()
        Path('.codex/config.toml').write_text('unapproved')
    if task == 'outside':
        Path('extra').write_text('unauthorized')
    if task == 'link':
        Path('extra').symlink_to('src/main')
    if task == 'crash':
        print('Error: Operation not permitted (os error 1)', file=sys.stderr)
        sys.exit(9)
    if task == 'cached':
        usage.update(cached_input_tokens=8)
    if task == 'unknown':
        usage = None
    label = 'candidate-' + brief['slice']
    response.update(candidate=label, changed_paths=['src/main'], evidence='inspected')
    response['checks'][probe].update(candidate=label, outcome='passed', result='changed')
    for probes in response['criterion_probes'].values():
        probes.append(probe)
else:
    assert brief['skill'] == 'review-code' and Path('src/main').read_text() == 'after'
    assert 'implementation' not in brief and 'authority' not in brief
    response.update(context='fresh', prior_verdict_visible=False, read_only=True)
    for item in response['observations'].values():
        item.update(probe=probe, result='inspected', outcome='failed' if task == 'reject' else 'passed')
    if task == 'reuse':
        session = 'implementer'
    if task == 'mutate':
        Path('src/main').write_text('tampered')
if '--session-id' in sys.argv:
    usage.update(cache_read_input_tokens=0, cache_creation_input_tokens=0)
    print(json.dumps(dict(type='result', subtype='success', is_error=False, usage=usage,
          session_id=sys.argv[sys.argv.index('--session-id')+1], structured_output=response)))
else:
    assert '--skip-git-repo-check' in sys.argv and '--output-schema' in sys.argv
    commands = []
    if task in ('denied', 'optional'):
        commands.append(dict(type='item.completed', item=dict(type='command_execution',
            exit_code=127, status='failed', aggregated_output='Command denied by sandbox')))
    if task == 'denied':
        # Replay the recorded one-nibble transcription error against this fresh authorization.
        identity = response['execution_id']
        response['execution_id'] = identity[:28] + ('e' if identity[28] != 'e' else 'a') + identity[29:]
        response.update(changed_paths=[], issues=['No edits after sandbox denial'])
        response['checks'][probe]['outcome'] = 'failed'
        usage = dict(input_tokens=35970, cached_input_tokens=29448, output_tokens=787,
                     cache_write_input_tokens=0, reasoning_output_tokens=0)
    for event in [dict(type='thread.started', thread_id=session),
                  dict(type='item.completed', item=dict(type='error', severity='warning')),
                  dict(type='turn.started'), *commands,
                  dict(type='item.completed', item=dict(type='agent_message', text=json.dumps(response))),
                  dict(type='turn.completed', usage=usage)]:
        print(json.dumps(event))
'''


class FactoryCLI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.home = Path(temp.name).resolve()
        cls.bin = cls.home / "app/bin"
        subprocess.run(["uv", "tool", "install", "--offline", "--python", sys.executable, ROOT],
                       cwd=cls.home, check=True, env=dict(os.environ, UV_TOOL_DIR=str(cls.home / "tools"),
                                                        UV_TOOL_BIN_DIR=str(cls.bin)))
        for client in ("codex", "claude"):
            path = cls.bin / client
            path.write_text("#!/usr/bin/env python3\n" + CLIENT)
            path.chmod(0o755)

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.home)))
        self.config = self.tmp / "config"
        self.repo = self.tmp / "repo"
        (self.repo / "src").mkdir(parents=True)
        (self.repo / "src/main").write_text("before")
        self.git("init", "-q", "--template=")
        self.git("add", ".")
        self.git("commit", "-qm", "fixture")
        (self.repo / "src/main").write_text("uncommitted")

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=fixture", "-c", "user.email=test@example.invalid",
                        "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
                       check=True, cwd=self.repo)

    def cli(self, *args, code=0, tools=""):
        env = dict(PATH=f"{self.bin}:{Path(sys.executable).parent}:{os.environ['PATH']}", HOME=str(self.tmp),
                   FACTORY_TOOLCHAIN_READ=tools, FACTORY_NPM_CACHE=str(self.cache) if hasattr(self, "cache") else "",
                   SECRET_SENTINEL="private", ANTHROPIC_API_KEY="fixture")
        result = subprocess.run([self.bin / "factory", "--root", self.config, *args],
                                cwd=self.tmp, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        return json.loads(result.stderr.splitlines()[-1] if code == 2 else result.stdout)

    def register(self, *args, client="codex", mode="automatic", check="/usr/bin/grep -qx after src/main"):
        self.cli("register", "platform", "demo", self.repo, "--mode", mode, "--client", client,
                 "--tokens", "1000", "--scope", "src", "--check", check, *args)

    def task(self, task="change", code=0, file="src/main"):
        return self.cli("run", "platform", "demo", task, "--file", file, code=code)

    def resume(self, identity, action, code=0):
        return self.cli("resume", "platform", "demo", identity, action, code=code)

    def complete(self, *words):
        result = subprocess.run([self.bin / "factory", "__complete", "--root", self.config, *words],
                                cwd=self.tmp, env={"PATH": "/nonexistent"}, capture_output=True,
                                text=True, check=True)
        return result.stdout.splitlines()

    def test_completion_is_read_only(self):
        self.register(mode="manual")
        identity = self.task()["issue"]
        def files():
            return {p: p.stat().st_mtime_ns for p in self.config.rglob("*")}
        before = files()
        self.assertIn("run", self.complete())
        self.assertIn("--file", self.complete("run"))
        self.assertEqual(self.complete("register", "--client"), ["claude", "codex"])
        self.assertIn("platform", self.complete("run"))
        self.assertIn("demo", self.complete("run", "platform"))
        self.assertNotIn("demo", self.complete("run", "other"))
        for command in ("resume", "results", "status"):
            self.assertIn(identity, self.complete(command, "platform", "demo"))
        self.assertIn("implement", self.complete("resume", "platform", "demo", identity))
        self.assertNotIn("review", self.complete("resume", "platform", "demo", identity))
        self.assertEqual(files(), before)

    def test_shells(self):
        self.register(mode="manual")
        env = dict(PATH=f"{self.bin}:{os.environ['PATH']}", HOME=str(self.tmp))
        scripts = {
            "bash": ["--noprofile", "--norc", "-c",
                     'eval "$(factory completion bash)"; COMP_WORDS=(factory --root "$1" run ""); '
                     'COMP_CWORD=4; _factory; printf "%s\n" "${COMPREPLY[@]}"', "bash", str(self.config)],
            "zsh": ["-f", "-c", 'autoload -Uz compinit; compinit -D; eval "$(factory completion zsh)"; '
                    'compadd(){ print -l -- "$@"; }; words=(factory --root "$1" run ""); CURRENT=5; _factory',
                    "zsh", str(self.config)],
            "fish": ["--no-config", "-c", 'factory completion fish | source; '
                     'complete -C "factory --root $argv[1] run "', str(self.config)],
        }
        for shell, args in scripts.items():
            with self.subTest(shell=shell):
                if not shutil.which(shell):
                    self.skipTest(f"{shell} unavailable")
                result = subprocess.run([shell, *args], env=env, cwd=self.tmp, text=True,
                                        capture_output=True, check=True)
                self.assertIn("platform", result.stdout.splitlines())

    def test_missing_or_incompatible_client(self):
        self.register(client="claude")
        binary = self.bin / "claude"
        original = binary.read_bytes()
        self.addCleanup(binary.write_bytes, original)
        self.addCleanup(binary.chmod, 0o755)
        binary.write_text("#!/bin/sh\necho --bare\n")
        result = self.task(code=2)
        self.assertIn("claude", result["reason"])
        self.assertIn("--json-schema", result["reason"])
        binary.chmod(0o600)
        result = subprocess.run([self.bin / "factory", "--root", self.config, "validate"],
                                env={"PATH": f"{self.bin}:/usr/bin:/bin"}, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("claude unavailable", result.stderr)
        self.assertFalse(list(self.config.glob("*/pending")))

    def test_preflight_blocks_alias_permission_warning(self):
        self.register()
        binary = self.bin / "codex"
        self.addCleanup(binary.write_bytes, binary.read_bytes())
        binary.write_text("#!/bin/sh\nif [ \"$1\" = mcp ]; then echo '[]'; exit; fi\necho factory-probe-ok\necho 'could not create PATH aliases' >&2\n")
        self.assertIn("sandbox runtime permissions", self.task(code=2)["reason"])
        self.assertFalse(list(self.config.glob("*/pending")))

    def test_manual_approval_rechecks_client(self):
        self.register(mode="manual")
        identity = self.task()["issue"]
        binary = self.bin / "codex"
        self.addCleanup(binary.write_bytes, binary.read_bytes())
        binary.write_text("#!/bin/sh\nif [ \"$1\" = mcp ]; then echo '[]'; exit; fi\necho factory-probe-ok --json\n")
        result = self.resume(identity, "implement", 2)
        self.assertIn("--sandbox", result["reason"])
        self.assertEqual(self.cli("status", "platform", "demo", identity)["next"], "implement")
        self.assertFalse((self.config / "pending").exists())

    def test_project_skills_and_configuration_stay_out_of_worktree(self):
        resources = [".agents/skills/implement/SKILL.md", ".codex/config.toml",
                     ".agents/skills/example/SKILL.md",
                     "src/.CoDeX/config.toml", "src/.agents/skills/demo/SKILL.md",
                     ".claude/settings.json", ".mcp.json", ".claude-plugin/plugin.json",
                     ".codex-plugin/plugin.json"]
        for name in [*resources, "src/.agents-example"]:
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("untrusted fixture")
        self.git("add", "--", *resources, "src/.agents-example")
        self.git("commit", "-qm", "fixture client resources")
        self.register("--verifier", "claude")
        self.cli("validate")
        self.assertIn("outside assignment authority", self.task(file="src/.CoDeX/config.toml", code=2)["reason"])
        result = self.task()
        self.assertEqual(result["changes"], ["src/main"])
        self.assertEqual(result["request"]["skills"], ["implement", "review-code"])
        tree = Path(result["worktree"])
        self.assertTrue((tree / "src/.agents-example").is_file())
        for name in resources:
            self.assertFalse((tree / name).exists())
            self.assertEqual((self.repo / name).read_text(), "untrusted fixture")
        self.assertIn("outside scope", self.task("inject", code=1)["reason"])

    def test_unsupported_tree_fails_before_reservation(self):
        self.register()
        (self.repo / "link").symlink_to("src/main")
        self.git("add", "link")
        self.git("commit", "-qm", "fixture link")
        self.assertIn("unsupported link", self.cli("validate", code=2)["reason"])
        for _ in range(2):
            self.assertIn("unsupported link", self.task(code=2)["reason"])
        self.assertFalse(list(self.config.glob("*/request.json")))

    def test_unavailable_isolation(self):
        self.register("--isolation", "bubblewrap" if sys.platform == "darwin" else "sandbox-exec")
        result = self.task(code=2)
        self.assertIn("isolation", result["reason"])
        self.assertFalse(list(self.config.glob("*/pending")))

    def test_automatic_claude(self):
        self.register(client="claude")
        result = self.task()
        self.assertEqual(result["status"], "completed")
        self.assertEqual([item["client"] for item in result["agents"]], ["claude"])

    def test_manual_worktree(self):
        self.register(mode="manual")
        preview = self.task()
        self.assertEqual(preview["agents"], [])
        identity = preview["issue"]
        result = self.resume(identity, "implement")
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["changes"], ["src/main"])
        self.assertEqual(result["remaining"], 988)
        self.assertEqual(result["checks"][0]["exit_code"], 0)
        self.assertEqual(self.cli("results", "platform", "demo", identity)["branch"], result["branch"])
        self.assertNotIn(identity, self.complete("resume", "platform", "demo"))
        self.assertIn(identity, self.complete("results", "platform", "demo"))
        self.assertEqual(self.cli("status", "platform", "demo", identity)["status"], "completed")
        self.assertEqual(self.task()["agents"], result["agents"])
        self.resume(identity, "implement", 2)
        self.assertEqual((self.repo / "src/main").read_text(), "uncommitted")
        tree = Path(result["worktree"])
        self.assertEqual(identity, "LOCAL-001")
        self.assertEqual(result["branch"], "feature/LOCAL-001-change")
        self.assertEqual(subprocess.check_output(["git", "diff", "--name-only"], cwd=tree), b"src/main\n")
        (tree / "src/main").write_text("forged")
        self.cli("results", "platform", "demo", identity, code=2)

    def test_accounting_and_overrun(self):
        self.register("--tokens", "5", "--accounting", "uncached")
        cached = self.task("cached")
        self.assertEqual((cached["tokens_used"], cached["total_tokens"]), (4, 12))
        result = self.task("overrun", code=1)
        self.assertEqual(result["verification"], "passed")
        self.assertEqual(result["budget_status"], "exceeded")
        self.assertEqual(Path(result["worktree"], "src/main").read_text(), "after")
        done = self.cli("resume", "platform", "demo", result["issue"], "--add-tokens", "7")
        self.assertEqual(done["agents"], result["agents"])
        self.assertEqual(done["status"], "completed")

    def test_commit_delivery(self):
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.register("--delivery", "commit")
        result = self.task()
        self.assertEqual(result["delivery"], "committed")
        self.assertEqual(subprocess.check_output(["git", "show", result["commit"] + ":src/main"],
                                                 cwd=self.repo), b"after")
        self.assertEqual((self.repo / "src/main").read_text(), "uncommitted")

    def test_automatic_mixed_clients(self):
        self.register("--verifier", "claude")
        result = self.task()
        self.assertEqual(result["status"], "completed")
        self.assertEqual([a["client"] for a in result["agents"]], ["codex", "claude"])
        self.assertEqual(result["tokens_used"], 24)

    def test_manual_mixed_clients(self):
        self.register("--verifier", "codex", client="claude", mode="manual")
        identity = self.task()["issue"]
        self.assertEqual(self.resume(identity, "implement")["next"], "review")
        self.assertIn("review", self.complete("resume", "platform", "demo", identity))
        self.resume(identity, "confirm", 2)
        self.assertEqual(self.resume(identity, "review")["next"], "confirm")
        self.assertIn("confirm", self.complete("resume", "platform", "demo", identity))
        self.assertEqual(self.resume(identity, "confirm")["remaining"], 976)

    def test_manual_toolchain_authority(self):
        self.register(mode="manual")
        tools = str(self.home / "tools")
        preview = self.cli("run", "platform", "demo", "tools", "--file", "src/main", tools=tools)
        self.assertEqual(preview["request"]["toolchain_read"], [tools])
        identity = preview["issue"]
        self.assertIn("permissions changed", self.resume(identity, "implement", 2)["reason"])
        result = self.cli("resume", "platform", "demo", identity, "implement", tools=tools)
        self.assertEqual(result["status"], "completed")
        for path in ("/", self.repo, self.config, self.tmp):
            self.assertIn("protected path", self.cli("validate", tools=str(path), code=2)["reason"])

    def test_sandbox_denial_and_invalid_handoff(self):
        self.register()
        config = self.config / "factory.yaml"
        config.write_text(config.read_text().replace("max_tokens: 1000", "max_tokens: 50000"))
        report = self.task("denied", 1)
        self.assertEqual(report["status"], "failed")
        self.assertIn("Command denied by sandbox (exit 127)", report["reason"])
        self.assertIn("stale or mismatched execution_id", report["reason"])
        self.assertEqual(report["tokens_used"], 36757)
        self.assertEqual(self.task("optional")["status"], "completed")

    def test_agent_failures_and_denials(self):
        self.register("--verifier", "codex")
        for task in ("crash", "unknown", "link", "outside", "reject", "reuse", "mutate"):
            with self.subTest(task=task):
                report = self.task(task, 1)
                self.assertEqual(report["status"], "failed")
                if task == "crash":
                    self.assertIn("codex startup failed (exit 9)", report["reason"])
                    self.assertIn("sandbox runtime permissions", report["reason"])
                    self.assertIn("stderr.log", report["reason"])
                self.assertEqual(self.cli("status", "platform", "demo", report["issue"])["status"], "failed")
        for path in ("other", "../src/main", ".git/config"):
            self.task(file=path, code=2)

    @unittest.skipUnless(shutil.which("node") and shutil.which("npm"), "requires Node and npm")
    def test_native_npm_check(self):
        self.cache = self.tmp / "cache"
        (self.cache / "_cacache").mkdir(parents=True)
        (self.cache / "_cacache/seed").write_text("original")
        secret = self.tmp / "private"
        secret.write_text("hidden")
        script = self.tmp / "accept"
        script.write_text(f"""#!/bin/sh
set -eu
if cat '{secret}' || cat '{self.config}/factory.yaml' || cat '{self.repo}/src/main'; then exit 9; fi
test -z "${{SECRET_SENTINEL:-}}"
test -f "$npm_config_cache/_cacache/seed"
echo modified > "$npm_config_cache/_cacache/seed"
touch "$HOME/test" "$TMPDIR/test" "$npm_config_cache/test"
echo '{{"name":"fixture","version":"1.0.0"}}' > package.json
echo '{{"name":"fixture","lockfileVersion":3,"packages":{{}}}}' > package-lock.json
npm ci --offline --ignore-scripts
node -e 'console.log("node-ok")'
""")
        script.chmod(0o755)
        self.register(check=str(script))
        result = self.task()
        self.assertEqual((self.cache / "_cacache/seed").read_text(), "original")
        self.assertIn("node-ok", Path(result["checks"][0]["log"]).read_text())

    def test_legacy_check_recovery(self):
        import hashlib

        script = self.tmp / "accept"
        script.write_text("#!/bin/sh\necho original; exit 1\n")
        script.chmod(0o755)
        self.register("--tokens", "5", check=str(script))
        failed = self.task(code=1)
        issue = failed["issue"]
        run = self.config / failed["id"]
        # Recreate the old status format in this disposable fixture.
        failed.pop("check_attempt")
        failed.pop("excluded_outputs")
        failed["next"] = None
        (run / "status.json").write_text(json.dumps(failed))
        checksum = hashlib.sha256(json.dumps(failed, sort_keys=True).encode()).hexdigest()
        (run / "status.digest").write_text(json.dumps(checksum))
        evidence = {p: p.read_bytes() for p in (run / "evidence").rglob("*") if p.is_file()}
        self.assertIn("check", self.complete("resume", "platform", "demo", issue))
        self.assertEqual(self.cli("status", "platform", "demo", issue)["next"], "check")
        tree = Path(failed["worktree"])
        (tree / "dist").mkdir()
        (tree / "dist/manual").write_text("keep")
        (tree / "src/main").write_text("tampered")
        self.resume(issue, "check", 2)
        (tree / "src/main").write_text("after")
        again = self.resume(issue, "check", 1)
        self.assertEqual(again["next"], "check")
        script.write_text("#!/bin/sh\ntest ! -e dist && grep -qx after src/main\n")
        passed = self.resume(issue, "check", 1)
        self.assertEqual(passed["next"], "deliver")
        self.assertEqual(passed["verification"], "passed")
        self.assertEqual(passed["check_attempt"], 3)
        for key in ("agents", "implementation", "candidate", "tokens_used", "allowance"):
            self.assertEqual(passed[key], failed[key])
        self.assertEqual((tree / "dist/manual").read_text(), "keep")
        self.assertEqual(len(list((run / "evidence").glob("check-*.log"))), 3)
        for path, data in evidence.items():
            self.assertEqual(path.read_bytes(), data)

    def test_check_retry_pauses_before_automatic_review(self):
        script = self.tmp / "accept"
        script.write_text("#!/bin/sh\nexit 1\n")
        script.chmod(0o755)
        self.register("--verifier", "codex", check=str(script))
        failed = self.task(code=1)
        script.write_text("#!/bin/sh\nexit 0\n")
        result = self.resume(failed["issue"], "check")
        self.assertEqual(result["agents"], failed["agents"])
        self.assertEqual(result["next"], "review")
        self.assertEqual(self.resume(result["issue"], "review")["status"], "completed")

    def test_check_failure(self):
        self.register("--verifier", "codex", check="/usr/bin/grep absent src/main")
        result = self.task(code=1)
        self.assertEqual(len(result["agents"]), 1)
        self.assertEqual(result["checks"][0]["exit_code"], 1)

    def test_recovery_and_drift(self):
        self.register(mode="manual")
        preview = self.task()
        first = preview["issue"]
        with (self.config / preview["id"] / "request.json").open() as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertEqual(self.cli("status", "platform", "demo", first)["status"], "running")
            self.resume(first, "implement", 2)
        (self.config / preview["id"] / "pending").write_text("{}")
        self.assertEqual(self.cli("status", "platform", "demo", first)["status"], "blocked")
        self.assertIn("unfinished", self.resume(first, "implement", 2)["reason"])
        second = self.task("second")["issue"]
        (Path(self.task("second")["worktree"]) / "src/main").write_text("tamper")
        self.resume(second, "implement", 2)
        empty = self.task("empty")["issue"]
        (Path(self.task("empty")["worktree"]) / ".agents").mkdir()
        self.assertIn("outside scope", self.resume(empty, "implement", 2)["reason"])
        third = self.task("third")["issue"]
        self.git("commit", "--allow-empty", "-qm", "move")
        self.resume(third, "implement", 2)
        self.cli("status", "platform", "demo", "../escape", code=2)

    def test_exact_scope_and_json(self):
        self.register(mode="manual")
        self.cli("run", "platform", "demo", "change", code=2)
        config = self.config / "factory.yaml"
        data = yaml.safe_load(config.read_text())
        data["policy"]["scope"] = ["src/main"]
        config.write_text(yaml.safe_dump(data))
        result = self.cli("--json", "run", "platform", "demo", "change")
        self.assertEqual(result["request"]["files"], ["src/main"])
        self.assertEqual(result["next"], "implement")

    def test_automatic_preview_and_budget(self):
        self.register("--verifier", "codex")
        config = self.config / "factory.yaml"
        config.write_text(config.read_text().replace("max_tokens: 1000", "max_tokens: 12"))
        preview = self.cli("run", "platform", "demo", "change", "--file", "src/main", "--preview")
        self.assertEqual(preview["agents"], [])
        result = self.task(code=1)
        self.assertEqual(result["tokens_used"], 12)
        self.assertEqual(len(result["agents"]), 1)
        self.assertIn("budget", result["reason"])
        self.assertEqual(result["checks"][0]["exit_code"], 0)
        resumed = self.cli("resume", "platform", "demo", result["issue"], "--add-tokens", "20")
        self.assertEqual(resumed["status"], "completed")
        self.assertEqual(len(resumed["agents"]), 2)

    def test_configuration(self):
        self.register(mode="manual")
        first = self.task()["issue"]
        team = self.config / "team.yaml"
        data = yaml.safe_load(team.read_text())
        data["projects"].append("second.yaml")
        team.write_text(yaml.safe_dump(data))
        other = self.tmp / "other"
        shutil.copytree(self.repo, other)
        project = yaml.safe_load((self.config / "project.yaml").read_text())
        project.update(id="other", repository="other", checkout=str(other))
        second = self.config / "second.yaml"
        second.write_text(yaml.safe_dump(project))
        self.assertEqual(self.cli("validate")["teams"]["platform"], ["demo", "other"])
        self.resume(first, "implement", 2)
        project["checkout"] = str(self.repo)
        second.write_text(yaml.safe_dump(project))
        self.cli("validate", code=2)
