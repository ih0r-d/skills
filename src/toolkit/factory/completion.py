"""Shells filter the current word. Factory sees only completed arguments."""

import argparse
from pathlib import Path

from .configuration import load_factory
from .local import ERRORS, issues

SCRIPTS = {
    "bash": r'''_factory() {
    local word
    COMPREPLY=()
    while IFS= read -r word; do
        [[ "$word" == "${COMP_WORDS[COMP_CWORD]}"* ]] && COMPREPLY+=("$word")
    done < <(command factory __complete "${COMP_WORDS[@]:1:COMP_CWORD-1}")
}
complete -F _factory factory''',
    "zsh": r'''_factory() {
    local -a matches
    matches=("${(@f)$(command factory __complete "${(@)words[2,CURRENT-1]}")}")
    compadd -- "${matches[@]}"
}
compdef _factory factory''',
    "fish": r'''function __factory_candidates
    set -l words (commandline -opc)
    command factory __complete $words[2..-1]
end
complete -c factory -f -a '(__factory_candidates)' ''',
}


def candidates(parser, words):
    root = parser.get_default("root")
    command = None
    args = []
    pending = None
    # argparse has no partial parsing API. Reuse its options, arity and choices.
    subcommands = next(a.choices for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    for word in words:
        if pending:
            if pending.dest == "root":
                root = Path(word)
            pending = None
        elif word.startswith("-"):
            name, sep, value = word.partition("=")
            action = parser._option_string_actions.get(name)
            if not action:
                return
            if sep and action.dest == "root":
                root = Path(value)
            elif not sep and action.nargs != 0:
                pending = action
        elif command is None:
            if word not in subcommands:
                return
            command, parser = word, subcommands[word]
        else:
            args.append(word)
    if pending:
        yield from pending.choices or ()
        return
    yield from parser._option_string_actions
    if command is None:
        yield from subcommands
        return
    positions = [a for a in parser._actions if not a.option_strings]
    if len(args) >= len(positions):
        return
    field = positions[len(args)]
    root = root.absolute()
    try:
        if command != "register" and field.dest in ("team", "project"):
            for team in load_factory("factory.yaml", trusted_root=root).teams:
                projects = [p.id for p in team.projects if p.checkout]
                if not args and projects:
                    yield team.id
                elif args and args[0] == team.id:
                    yield from projects
        elif field.dest in ("issue", "action") and not root.is_symlink():
            for report in issues(root, *args[:2]):
                if command == "resume" and (not report["next"] or (root / report["id"] / "pending").exists()):
                    continue
                if field.dest == "issue":
                    yield report["issue"]
                elif report["issue"] == args[2] and report["next"] in field.choices:
                    yield report["next"]
        else:
            yield from field.choices or ()
    except ERRORS:
        return
