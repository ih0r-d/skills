"""Verify the local clients and enforce the same process boundary for each launch."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from toolkit.teams.brief import ROOT


def preflight(client, boundary, role):
    engine, root, checkouts = boundary
    executable = shutil.which(client)
    if not executable or not os.path.isabs(executable):
        raise ValueError(f"{client} unavailable: install it on a trusted absolute PATH")
    path = Path(executable).resolve()
    if any(path.is_relative_to(directory) for directory in (root, *checkouts)):
        raise ValueError(f"install {client} outside registered checkouts and Factory state")
    if client == "codex":
        args = ["exec", "--help"]
        required = {"--json", "--ephemeral", "--cd", "--sandbox", "--skip-git-repo-check"}
        required.add("--output-schema")
    elif client == "claude":
        args = ["--restricted", "--help"]
        required = {"--bare", "--no-session-persistence", "--session-id", "--permission-mode",
                    "dontAsk", "--strict-mcp-config", "--tools", "--allowedTools", "--disallowedTools",
                    "--output-format", "--json-schema"}
    else:
        raise ValueError(f"unsupported client {client}")
    with tempfile.TemporaryDirectory(dir=root) as temp:
        work = Path(temp)
        with runtime(boundary, work, role, client, executable, (), validate=True) as launcher:
            env = {key: os.environ[key] for key in environment_keys(client) if key in os.environ}
            try:
                result = subprocess.run([*launcher, *args], stdin=subprocess.DEVNULL, capture_output=True,
                                        env=env, cwd=work, timeout=15)
            except (OSError, subprocess.TimeoutExpired) as error:
                raise ValueError(f"{client} preflight failed: {error}") from error
    if result.returncode or b"could not create PATH aliases" in result.stderr:
        raise ValueError(f"{client} startup failed under {engine}: check sandbox runtime permissions "
                         f"and client installation (exit {result.returncode})")
    missing = required.difference(re.findall(r"[\w-]+", result.stdout.decode(errors="replace")))
    if missing:
        raise ValueError(f"upgrade or repair {client}: help failed or missing capabilities {sorted(missing)}")
    if client == "claude" and not os.environ.get("ANTHROPIC_API_KEY"):
        raise ValueError("set ANTHROPIC_API_KEY for Claude Code bare mode")
    return str(path)


def backend(policy):
    system = {"darwin": "sandbox-exec", "linux": "bubblewrap"}.get(sys.platform)
    if not system or policy not in ("system", system):
        raise ValueError(f"required isolation {policy} unavailable on {sys.platform}")
    return system


def environment_keys(client):
    return ("PATH", "HOME", "LANG", "ANTHROPIC_API_KEY" if client == "claude" else "CODEX_HOME")


def toolchain_paths():
    value = os.environ.get("FACTORY_TOOLCHAIN_READ")
    if not value:
        return []
    paths = []
    for name in value.split(os.pathsep):
        path = Path(name)
        if not path.is_absolute():
            raise ValueError("expected absolute toolchain paths")
        paths.append(str(path.resolve(strict=True)))
    return sorted(set(paths))


def codex_config(boundary, work, home, executable, files):
    # The trusted client reads credentials. Its tools receive only the named profile.
    _, root, checkouts = boundary
    paths = {":minimal": "read", str(root): "none", str(home): "none",
             str(Path.home()): "none", **{path: "none" for path in checkouts},
             str(Path(executable).resolve().parent): "read", str(work): "read",
             str(ROOT / "agents"): "read", str(ROOT / "skills"): "read"}
    auth = home / "auth.json"
    if auth.is_symlink():
        paths[str(auth.resolve())] = "none"
    protected = [root, home, Path.home(), *map(Path, checkouts)]
    if auth.is_symlink():
        protected.append(auth.resolve())
    for name in toolchain_paths():
        path = Path(name)
        if any(path.is_relative_to(p) or p.is_relative_to(path) for p in protected):
            raise ValueError(f"toolchain overlaps protected path: {name}")
        paths[name] = "read"
    for name in files:
        paths[str(work / name)] = "write"
    config = """default_permissions = "factory"
approval_policy = "never"
web_search = "disabled"
project_doc_max_bytes = 0
[agents]
enabled = false
[features]
apps = false
plugins = false
multi_agent_v2 = false
memories = false
hooks = false
skill_mcp_dependency_install = false
external_agent_memory_import = false
shell_snapshot = false
[permissions.factory.network]
enabled = false
[permissions.factory.filesystem]
"""
    return config + "".join(f'{json.dumps(k, ensure_ascii=False)} = "{v}"\n' for k, v in paths.items())


@contextmanager
def runtime(boundary, workspace, role, client, executable, files, validate=False):
    if client != "codex":
        yield [*prefix(*boundary, workspace, role), executable]
        return
    with tempfile.TemporaryDirectory(prefix="factory-codex-") as temp:
        home = Path(temp).resolve()
        auth = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "auth.json"
        if auth.is_file():
            (home / "auth.json").symlink_to(auth.resolve(strict=True))
        scope = files if role == "implement" else ()
        if validate and role == "implement":
            scope = ("allowed",)
        (home / "config.toml").write_text(codex_config(boundary, workspace, home, executable, scope))
        launcher = ["/usr/bin/env", f"CODEX_HOME={home}", str(Path(executable).resolve())]
        env = {key: os.environ[key] for key in environment_keys(client) if key in os.environ}
        if validate:
            login = subprocess.run([*launcher, "login", "status"], cwd=workspace, env=env,
                                   capture_output=True, timeout=15)
            if login.returncode:
                raise ValueError("Codex authentication unavailable. Run codex login and check CODEX_HOME")
        servers = subprocess.run([*launcher, "mcp", "list", "--json"], cwd=workspace, env=env,
                                 capture_output=True, timeout=15)
        if servers.returncode or servers.stdout.strip() != b"[]":
            raise ValueError("Codex must report an empty MCP server list. Check managed client configuration")
        # Use the exact native profile. Never wrap a client that launches Seatbelt itself.
        script = """set -eu
/bin/pwd
/bin/cat "$1" >/dev/null
if /bin/cat "$2" >/dev/null 2>&1; then exit 12; fi
if /bin/cat "$3" >/dev/null 2>&1; then exit 13; fi
if (echo x > "$4") 2>/dev/null; then exit 14; fi
if [ "$5" = yes ]; then echo x > allowed; fi
echo factory-probe-ok"""
        deny = workspace / (".factory-" + home.name)
        check = subprocess.run([*launcher, "sandbox", "-P", "factory", "-C", str(workspace),
                                "/bin/sh", "-c", script, "probe", str(ROOT / "agents/implementer/ROLE.md"),
                                str(boundary[1] / "factory.yaml"), str(home / "config.toml"), str(deny),
                                "yes" if validate and scope else "no"],
                               cwd=workspace, env=env, capture_output=True, timeout=20)
        if check.returncode or b"factory-probe-ok" not in check.stdout or deny.exists():
            raise ValueError(f"Codex native shell isolation failed (exit {check.returncode}). "
                             "Check permission profile support and run Factory outside nested sandboxes")
        yield launcher


def prefix(engine, root, checkouts, workspace, role, executable=None):
    """Confine checks and Claude tools that lack the Codex shell sandbox."""
    writable = role != "review"
    home = Path.home().resolve()
    tool = Path(executable).resolve(strict=True) if executable else None
    if role == "check" and tool and (not tool.is_file() or any(
            tool.is_relative_to(p) for p in (root, *checkouts))):
        raise ValueError("check executable overlaps protected paths")
    if engine == "sandbox-exec":
        rules = ['(version 1)', '(allow default)', '(deny file-write*)',
                 '(deny file-read* (subpath (param "ROOT")))',
                 '(allow file-read* (subpath (param "WORK")))',
                 '(allow file-write* (literal "/dev/null"))']
        args = ["/usr/bin/sandbox-exec", "-D", f"ROOT={root}", "-D", f"WORK={workspace}"]
        if role == "check":
            args.extend(["-D", f"HOME={home}"])
            rules.insert(3, '(deny file-read* (subpath (param "HOME")))')
            # Node realpathSync lstats each parent of the check entry point.
            # Literal metadata grants keep listings and sibling files hidden.
            for index, parent in enumerate(workspace.parents):
                if parent.is_relative_to(home) or parent.is_relative_to(root):
                    args.extend(["-D", f"PARENT{index}={parent}"])
                    rules.append(f'(allow file-read-metadata (literal (param "PARENT{index}")))')
            if tool:
                args.extend(["-D", f"TOOL={tool}"])
                rules.append('(allow file-read* (literal (param "TOOL")))')
        for index, path in enumerate(checkouts):
            args.extend(["-D", f"REPO{index}={path}"])
            rules.append(f'(deny file-read* (subpath (param "REPO{index}")))')
        if writable:
            rules.append('(allow file-write* (subpath (param "WORK")))')
        if role == "implement":
            args.extend(["-D", f"GITFILE={workspace / '.git'}"])
            rules.append('(deny file-write* (literal (param "GITFILE")))')
        if role == "check":
            rules.append('(deny network*)')
        return [*args, "-p", "\n".join(rules)]
    binary = shutil.which("bwrap")
    if not binary or not os.path.isabs(binary):
        raise ValueError("required isolation unavailable: install bubblewrap (bwrap)")
    args = [binary, "--die-with-parent", "--unshare-pid", "--new-session", "--ro-bind", "/", "/",
            "--proc", "/proc", "--dev", "/dev"]
    if role == "check":
        args.extend(["--tmpfs", str(home)])
        if tool and tool.is_relative_to(home):
            args.extend(["--ro-bind", str(tool), str(tool)])
    for path in (root, *checkouts):
        args.extend(["--tmpfs", str(path)])
    args.extend(["--bind" if writable else "--ro-bind", str(workspace), str(workspace)])
    if writable and (workspace / ".git").is_file():
        args.extend(["--ro-bind", str(workspace / ".git"), str(workspace / ".git")])
    for path in (root, *checkouts):
        args.extend(["--remount-ro", str(path)])
    if role == "check":
        args.extend(["--remount-ro", str(home), "--unshare-net"])
        if executable:
            workspace = workspace / "candidate"
    return [*args, "--chdir", str(workspace), "--"]


_PROBE = """
import errno, os, sys
def denied(path, mode):
    try:
        with open(path, mode): pass
    except (PermissionError, FileNotFoundError, IsADirectoryError):
        return True
    except OSError as error:
        if error.errno == errno.EROFS: return True
        raise
    return False
root, role, *repos = sys.argv[1:]
if denied('input', 'rb') or denied('output', 'xb') != (role == 'review'):
    sys.exit('wrong workspace permissions')
if not denied(root + '/factory.yaml', 'rb') or not denied('../escape', 'xb'):
    sys.exit('unprotected state')
for repo in repos:
    try: os.listdir(repo)
    except PermissionError: continue
    if os.listdir(repo): sys.exit('visible source checkout')
"""


def probe(engine, root, checkouts, roles):
    with tempfile.TemporaryDirectory(dir=root) as temp:
        for role in roles:
            work = Path(temp) / role
            work.mkdir()
            (work / "input").touch()
            command = prefix(engine, root, checkouts, work, role)
            if role == "check":
                command.extend(["/bin/sh", "-ec", 'cat input >/dev/null && touch output; test -f output; '
                                'if cat "$1/factory.yaml" 2>/dev/null || touch ../escape 2>/dev/null; then exit 1; fi; '
                                'shift; for repo do test -z "$(ls -A "$repo" 2>/dev/null)"; done', "probe", str(root), *checkouts])
                result = subprocess.run(command, cwd=work, env={"PATH": os.environ["PATH"]},
                                        capture_output=True, timeout=15)
                if result.returncode:
                    raise ValueError(f"{engine} isolation probe failed for check: {result.stderr!r}")
                continue
            result = subprocess.run([*command, sys.executable, "-ISB", "-c", _PROBE, str(root), role, *checkouts],
                                    cwd=work, env={"PATH": os.environ["PATH"]}, capture_output=True, timeout=15)
            if result.returncode:
                reason = result.stderr.decode(errors="replace").strip()
                raise ValueError(f"{engine} isolation probe failed for {role}: {reason}")
