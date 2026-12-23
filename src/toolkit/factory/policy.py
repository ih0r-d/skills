"""Resolve v1 restrictions into immutable, canonical policy values."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, fields
import re

from toolkit.teams import claude, codex
from toolkit.teams.contracts import record, text_set

OPERATIONS = {"dependency-update", "lockfile-refresh"}
CAPABILITIES = claude.CAPABILITIES | codex.CAPABILITIES
Names = tuple[str, ...]


def local_path(value: str) -> str:
    if (not isinstance(value, str) or len(value) > 256
            or any(part in {"", ".", ".."} or not re.fullmatch(r"[A-Za-z0-9_.-]+", part)
                   for part in value.split("/"))):
        raise ValueError("expected a literal relative path")
    return value


def names(value, field: str, *, paths=False) -> Names:
    items = text_set(value, field)
    if paths:
        return tuple(sorted(local_path(item) for item in items))
    if any(not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,127}", item) for item in items):
        raise ValueError(f"invalid identifier in {field}")
    return tuple(sorted(items))


def _covered(path: str, roots: Sequence[str]) -> bool:
    return any(path == root or path.startswith(root + "/") for root in roots)


def _minimal(paths: set[str]) -> Names:
    roots = []
    for path in sorted(paths):
        if not _covered(path, roots):
            roots.append(path)
    return tuple(roots)


def _require_type(expected, *values):
    if any(type(value) is not expected for value in values):
        raise TypeError(f"expected immutable {expected.__name__} values")


def _require_tuple(item_type, *collections):
    for items in collections:
        _require_type(tuple, items)
        _require_type(item_type, *items)


@dataclass(frozen=True, slots=True)
class Policy:
    operations: Names
    capabilities: Names
    scope: Names
    denied_operations: Names
    denied_scope: Names
    max_tokens: int
    max_attempts: int
    verification: Names
    evidence: Names
    ci_checks: Names

    def __post_init__(self):
        _require_type(int, self.max_tokens, self.max_attempts)
        _require_tuple(str, self.operations, self.capabilities, self.scope, self.denied_operations,
                       self.denied_scope, self.verification, self.evidence, self.ci_checks)

    def permits_path(self, path: str) -> bool:
        """Lexical policy membership only. No filesystem or authorization check."""
        return _covered(local_path(path), self.scope) and not _covered(path, self.denied_scope)


def resolve(data: dict, parent: Policy | None = None) -> Policy:
    record(data, "policy")
    if unknown := data.keys() - {field.name for field in fields(Policy)}:
        raise ValueError(f"unknown policy fields {sorted(unknown)}")

    def entries(key):
        return names(data.get(key, []), key, paths=key.endswith("scope"))

    def accumulate(key):
        inherited = getattr(parent, key) if parent else ()
        return tuple(sorted(set(inherited).union(entries(key))))

    def restrict(key, known):
        inherited = getattr(parent, key) if parent else ()
        if key not in data:
            return inherited
        requested = entries(key)
        if set(requested).difference(inherited if parent else known):
            raise ValueError(f"unknown or expanded {key}")
        return requested

    def ceiling(key):
        limit = getattr(parent, key) if parent else 2**63 - 1
        value = data.get(key, limit if parent else None)
        if type(value) is not int or not 0 <= value <= limit:
            raise ValueError(f"invalid or expanded {key}")
        return value

    denied = accumulate("denied_operations")
    if set(denied) - OPERATIONS:
        raise ValueError("unknown denied operation")
    operations = restrict("operations", OPERATIONS)
    scope = parent.scope if parent else ()
    if "scope" in data:
        requested = entries("scope")
        if parent and any(not parent.permits_path(path) for path in requested):
            raise ValueError("expanded scope")
        scope = _minimal(set(requested))
    excluded = _minimal(set(accumulate("denied_scope")))
    verification = accumulate("verification")
    evidence = accumulate("evidence")
    if "independent-verification" not in verification or not evidence:
        raise ValueError("independent verification and evidence required")
    return Policy(
        operations=tuple(item for item in operations if item not in denied),
        capabilities=restrict("capabilities", CAPABILITIES),
        scope=tuple(path for path in scope if not _covered(path, excluded)),
        denied_operations=denied, denied_scope=excluded,
        max_tokens=ceiling("max_tokens"), max_attempts=ceiling("max_attempts"),
        verification=verification, evidence=evidence, ci_checks=accumulate("ci_checks"),
    )
