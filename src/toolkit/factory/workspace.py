"""Create and validate single-issue Git worktrees."""

import hashlib
import json
import os
from pathlib import Path
import selectors
import shutil
import stat
import subprocess
import sys
import tempfile
import time

from .isolation import prefix
from .policy import local_path


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def git(directory, *args, data=None):
    env = dict(PATH=os.environ["PATH"], GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1", GIT_TERMINAL_PROMPT="0")
    result = subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",
                             "-c", "gc.auto=0", "-c", "maintenance.auto=false", *args], cwd=directory, env=env, input=data, capture_output=True,
                            timeout=120)
    if result.returncode:
        raise ValueError(f"git {args[0]} failed in {directory}")
    return result.stdout


def revision(checkout):
    if git(checkout, "rev-parse", "--show-toplevel").decode().rstrip("\n") != checkout:
        raise ValueError("checkout must be a Git root")
    return git(checkout, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()


def client_resource(name):
    """Keep client discovery paths out of the worktree."""
    reserved = {".agents", ".codex", ".claude", ".mcp.json", ".claude-plugin", ".codex-plugin"}
    return any(part.casefold() in reserved for part in name.split("/"))


def safe_path(name):
    if client_resource(tree_path(local_path(name))):
        raise ValueError("client configuration is outside assignment authority")
    return name


def tree_path(name):
    if any(part.casefold() in {"", ".", "..", ".git"} for part in name.split("/")):
        raise ValueError("Git metadata forbidden")
    return name


def tree_entries(checkout, base):
    if not (Path(checkout) / ".git").is_dir() or (Path(checkout) / ".git").is_symlink():
        raise ValueError("register a main checkout with local Git metadata")
    keys = git(checkout, "config", "--name-only", "--list").lower().splitlines()
    if any(key.startswith((b"filter.", b"core.sshcommand", b"core.worktree")) for key in keys):
        raise ValueError("unsupported repository Git configuration")
    entries = []
    for line in git(checkout, "ls-tree", "-rz", base).split(b"\0")[:-1]:
        meta, name = line.decode().split("\t", 1)
        mode, kind, oid = meta.split()
        tree_path(name)
        if client_resource(name):
            continue
        if kind != "blob" or mode not in ("100644", "100755"):
            raise ValueError(f"unsupported link, submodule or file type at {name!r} in {base}")
        entries.append((name, mode, oid))
    return entries


def create(checkout, base, workspace, branch, entries):
    if os.path.lexists(workspace):
        raise ValueError("worktree already exists")
    git(checkout, "worktree", "add", "--no-checkout", "-b", branch, str(workspace), base)
    git(workspace, "read-tree", base)
    visible = {name for name, _, _ in entries}
    hidden = [name for name in git(workspace, "ls-files", "-z").split(b"\0")[:-1]
              if name.decode() not in visible]
    if hidden:
        git(workspace, "update-index", "--skip-worktree", "-z", "--stdin", data=b"\0".join(hidden)+b"\0")
    git(workspace, "checkout-index", "--all", "--index")
    files = manifest(workspace)
    if files.keys() != visible or git(workspace, "diff-files", "--name-only", "-z"):
        raise ValueError("incomplete checkout")
    return files


def validate_tree(workspace, request, report):
    checkout = request["checkout"]
    common = git(checkout, "rev-parse", "--absolute-git-dir").decode().strip()
    if (workspace.resolve() != workspace or (workspace / ".git").is_symlink()
            or revision(str(workspace)) != request["base"]
            or git(workspace, "rev-parse", "--git-common-dir").decode().strip() != common
            or git(workspace, "symbolic-ref", "HEAD").decode().strip() != "refs/heads/" + report["branch"]
            or git(workspace, "write-tree") != git(checkout, "rev-parse", request["base"] + "^{tree}")):
        raise ValueError("worktree, branch or index changed")


def commit(workspace, request, report):
    names = report["changes"]
    if not names or not set(names) <= set(request["files"]):
        raise ValueError("unauthorized delivery")
    git(workspace, "add", "-f", "--", *names)
    staged = git(workspace, "diff", "--cached", "--no-renames", "--name-only", "-z").decode().split("\0")[:-1]
    if sorted(staged) != names or digest(manifest(workspace)) != report["candidate"]:
        raise ValueError("staged changes differ from verified candidate")
    git(workspace, "commit", "--no-gpg-sign", "-m", report["issue"] + " " + request["task"])
    report.update(commit=revision(str(workspace)), delivery="committed")


def manifest(directory, excluded=()):
    files = {}

    def visit(root):
        if not stat.S_ISDIR(root.lstat().st_mode):
            raise ValueError("invalid workspace directory")
        for path in root.iterdir():
            if root == directory and path.name in excluded and stat.S_ISDIR(path.lstat().st_mode):
                continue
            if root == directory and path.name == ".git" and stat.S_ISREG(path.lstat().st_mode):
                continue
            name = tree_path(path.relative_to(directory).as_posix())
            if client_resource(name):
                raise ValueError(f"client resource outside scope: {name}")
            info = path.lstat()
            if stat.S_ISDIR(info.st_mode):
                visit(path)
            elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and not info.st_mode & 0o7000:
                files[name] = (info.st_mode, hashlib.sha256(path.read_bytes()).hexdigest())
            else:
                raise ValueError(f"unsafe candidate entry {name}")
    visit(directory)
    return files


def verify(run, workspace, project, reported, scope, report, boundary, excluded=()):
    before = {k: tuple(v) for k, v in json.loads((run / "base.json").read_bytes()).items()}
    after = manifest(workspace, excluded)
    changes = sorted(key for key in before.keys() | after.keys() if before.get(key) != after.get(key))
    if report["checks"] and (digest(after) != report["candidate"] or changes != report["changes"]):
        raise ValueError("candidate changed")
    report.update(changes=changes, candidate=digest(after), checks=[])
    if not changes or not set(changes) <= set(scope) or changes != sorted(reported):
        raise ValueError("actual changes outside scope or differ from handoff")
    for name, *argv in project.checks:
        with tempfile.TemporaryDirectory(dir=run) as temp:
            scratch = Path(temp)
            copy = scratch / "candidate"
            shutil.copytree(workspace, copy, symlinks=True,
                            ignore=lambda directory, _: (".git", *excluded) if Path(directory) == workspace else ())
            if manifest(copy) != after:
                raise ValueError("check input differs from candidate")
            with (run / f"check-{report['check_attempt']}-{name}.log").open("xb") as output:
                item = dict(name=name, log=output.name, exit_code=None)
                report["checks"].append(item)
                print(f"Check {name}  Log {output.name}", file=sys.stderr, flush=True)
                try:
                    env = check_environment(scratch)
                    command = [*prefix(*boundary, scratch, "check", argv[0]), *argv]
                    item["exit_code"] = run_check(command, copy, env, output)
                except (OSError, ValueError, subprocess.SubprocessError) as error:
                    output.write(str(error).encode())
                    raise
                if item["exit_code"]:
                    raise ValueError(f"check failed: {name}")


def check_environment(scratch):
    home = scratch / "home"
    tmp = scratch / "tmp"
    cache = home / ".npm"
    tmp.mkdir()
    cache.mkdir(parents=True)
    seed = os.environ.get("FACTORY_NPM_CACHE")
    if seed:
        source = Path(seed) / "_cacache"
        if not source.is_absolute() or source.resolve(strict=True) != source:
            raise ValueError("expected canonical absolute npm cache")
        shutil.copytree(source, cache / "_cacache", symlinks=True)
    return dict(PATH=os.environ["PATH"], HOME=str(home), TMPDIR=str(tmp), TMP=str(tmp),
                TEMP=str(tmp), npm_config_cache=str(cache), npm_config_offline="true")


def run_check(command, copy, env, output):
    # Node inspects stdout at startup. Keep the hidden evidence descriptor in Factory.
    deadline = time.monotonic() + 900
    with subprocess.Popen(command, cwd=copy, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(child.stdout, selectors.EVENT_READ)
                while time.monotonic() < deadline:
                    if not selector.select(deadline - time.monotonic()):
                        break
                    data = child.stdout.read1(65536)
                    if not data:
                        return child.wait(timeout=max(0, deadline - time.monotonic()))
                    output.write(data)
                    output.flush()
                raise subprocess.TimeoutExpired(command, 900)
        finally:
            if child.poll() is None:
                child.kill()
