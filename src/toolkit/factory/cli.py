"""Validate, run and inspect local Factory assignments."""

import argparse
import json
from pathlib import Path
import shlex
import sys

import yaml

from .completion import SCRIPTS, candidates
from .configuration import load_factory
from .local import ERRORS, load_run, prerequisites, resolve, resume, status, submit
from .storage import check_state
from .workspace import revision, safe_path, tree_entries


def register(root, args):
    """Bootstrap a new protected configuration without rewriting existing policy."""
    checkout = str(args.checkout.resolve(strict=True))
    revision(checkout)
    if root.is_relative_to(checkout):
        raise ValueError("keep configuration outside the project")
    check = shlex.split(args.check)
    if not check or not Path(check[0]).is_absolute():
        raise ValueError("use an absolute check executable")
    policy = dict(operations=["engineering"], capabilities=["fresh-session", "structured-response",
                  "workspace-write", "read-only", "sandbox", "shell", "json-schema"],
                  scope=[safe_path(name) for name in args.scope], max_tokens=args.tokens,
                  max_attempts=2 if args.verifier else 1, verification=["independent-verification"],
                  evidence=["revision-report"], ci_checks=["acceptance"])
    factory = dict(kind="Factory", id="local-factory", isolation=args.isolation, teams=["team.yaml"], policy=policy,
                   providers=dict(scm=["git"], ci=["local"], dependency=["none"]))
    team = dict(kind="Team", id=args.team, projects=["project.yaml"], policy={}, client=args.client,
                roles=["lead", "implementer"])
    for key in ("model", "reasoning_effort"):
        if getattr(args, key):
            team[key] = getattr(args, key)
            policy["capabilities"].append(key)
    if args.verifier:
        team["verifier"] = args.verifier
        team["roles"].append("verifier")
    project = dict(kind="Project", id=args.project, repository=args.project, checkout=checkout,
                   scm="git", ci="local", dependency="none", execution=args.mode,
                   delivery=args.delivery, accounting=args.accounting,
                   checks={"acceptance": check}, policy={})
    root.mkdir(mode=0o700)
    check_state(root, Path(checkout))
    for item in (factory, team, project):
        with (root / (item["kind"].lower() + ".yaml")).open("x") as stream:
            yaml.safe_dump(dict(schema_version=1, **item), stream, sort_keys=False)


def parser():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--json", action="store_true", help="emit JSON even in a terminal")
    cli.add_argument("--root", type=Path, default=Path.home() / ".factory", help="private configuration and runs")
    commands = cli.add_subparsers(dest="command", required=True)
    commands.add_parser("validate")
    commands.add_parser("completion", help="print shell setup").add_argument("shell", choices=SCRIPTS)
    new = commands.add_parser("register", help="create a new Factory with its first Team and Project")
    run = commands.add_parser("run", allow_abbrev=False, help="preview a manual task or authorize automatic execution")
    for command in new, run:
        command.add_argument("team")
        command.add_argument("project")
    new.add_argument("checkout", type=Path)
    new.add_argument("--model")
    new.add_argument("--reasoning-effort", choices=["low", "medium", "high", "xhigh"])
    new.add_argument("--client", choices=["codex", "claude"], required=True)
    new.add_argument("--verifier", choices=["codex", "claude"])
    new.add_argument("--mode", choices=["manual", "automatic"], default="manual")
    new.add_argument("--isolation", choices=["system", "sandbox-exec", "bubblewrap"], default="system")
    new.add_argument("--scope", action="append", required=True)
    new.add_argument("--delivery", choices=["inspect", "commit"], default="inspect")
    new.add_argument("--accounting", choices=["total", "uncached"], default="total")
    new.add_argument("--tokens", type=int, required=True)
    new.add_argument("--check", required=True, help="trusted absolute check command, split without a shell")
    run.add_argument("task")
    run.add_argument("--file", action="append", dest="files")
    run.add_argument("--preview", action="store_true", help="prepare without authorizing execution")
    for name in ("status", "results", "resume"):
        command = commands.add_parser(name, allow_abbrev=False)
        command.add_argument("team")
        command.add_argument("project")
        command.add_argument("issue")
        if name == "resume":
            command.add_argument("action", nargs="?", choices=["implement", "check", "review", "confirm", "deliver"],
                                 help="check retries acceptance without model calls or additional tokens")
            command.add_argument("--add-tokens", type=int, default=0)
    return cli


def dispatch(args):
    root = args.root.absolute()
    if args.command == "register":
        register(root, args)
    if args.command in ("status", "results", "resume"):
        args.id = resolve(root, args.team, args.project, args.issue)
    if args.command == "status":
        return status(root, args.id)
    if args.command == "results":
        _, _, request, report = load_run(root, args.id)
        return dict(report, request=request)
    print("Validating configuration", file=sys.stderr)
    factory = load_factory("factory.yaml", trusted_root=root)
    if args.command in ("register", "validate"):
        projects = {team.id: [p.id for p in team.projects] for team in factory.teams}
        for team in factory.teams:
            for project in team.projects:
                if project.checkout:
                    check_state(root, Path(project.checkout))
                    if args.command == "validate":
                        tree_entries(project.checkout, revision(project.checkout))
                        prerequisites(root, factory, team, project)
        return dict(status="valid", factory=factory.digest, teams=projects)
    if args.command == "resume":
        return resume(root, factory, args.id, args.action, args.add_tokens)
    identity = submit(root, factory, args.team, args.project, args.task, args.files)
    _, _, request, report = load_run(root, identity)
    print(f"{request['team']} / {request['project']} · {request['client']} implementer · "
          f"{', '.join(request['skills'])} · {request['budget']} tokens\n"
          f"Scope {', '.join(request['files'])}\nIssue {report['issue']} · {report['branch']} · {report['worktree']}", file=sys.stderr)
    if report.get("next") == "implement" and not args.preview:
        if request["mode"] == "manual":
            if args.json or not (sys.stdin.isatty() and sys.stdout.isatty()):
                return dict(report, request=request)
            print(f"Task {request['task']!r} at {request['base']}\nApprove implementation and checks? [y/N] ",
                  file=sys.stderr, end="", flush=True)
            if sys.stdin.readline().strip().lower() not in ("yes", "y"):
                return dict(report, request=request)
        print(f"Run {report['issue']}", file=sys.stderr, flush=True)
        report = resume(root, factory, identity, "implement")
    return dict(report, request=request)


def main():
    cli = parser()
    if sys.argv[1:2] == ["__complete"]:
        for value in sorted(set(candidates(cli, sys.argv[2:]))):
            print(value)
        return 0
    args = cli.parse_args()
    if args.command == "completion":
        print(SCRIPTS[args.shell])
        return 0
    try:
        result = dispatch(args)
    except ERRORS as error:
        if args.json:
            print(json.dumps(dict(status="blocked", reason=str(error))))
        elif sys.stderr.isatty():
            print(f"Blocked: {error}", file=sys.stderr)
        else:
            print(json.dumps(dict(status="blocked", reason=str(error))), file=sys.stderr)
        return 2
    if args.json or not sys.stdout.isatty():
        print(json.dumps(result, indent=2))
    else:
        print(result["status"].upper(), result.get("issue", ""))
        for key in ("teams", "logs", "branch", "worktree", "implementation_status", "verification", "delivery",
                    "commit", "check_attempt", "reason", "changes", "duration_seconds", "accounting", "budget_status",
                    "tokens_used", "allowance", "remaining"):
            if key in result:
                print(key.replace("_", " ").capitalize(), result[key])
        for item in result.get("checks", []):
            print("Check", item["name"], "exit", item["exit_code"], "log", item["log"])
        for agent in result.get("agents", []):
            print(agent["client"], "session", agent["session"], "usage", agent["usage"])
            print("Evidence", agent["evidence"])
        if result.get("next"):
            print("Next", shlex.join(["factory", "--root", str(args.root), "resume", args.team, args.project, result["issue"], result["next"]]))
    return int(args.command in ("run", "resume") and (result["status"] in ("failed", "interrupted")
               or result.get("reason", "").startswith("token budget")))
