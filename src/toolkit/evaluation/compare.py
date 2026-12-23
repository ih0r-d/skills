"""Compare two conditions from private version-one results and optional Codex traces."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

from . import codex as eval_codex

CONDITIONS = ("no-skills", "baseline", "candidate")
VARIABLES = {"execution_mode", "prompt_sha256", "skill_revision", "toolkit_version"}
CHECKS = ("artifact_correctness", "process_compliance", "scope_compliance")
TOKENS = ("total", "input", "cached_input", "uncached_input", "output", "reasoning")
COUNTS = ("duration_ms", "responses", "tool_calls")


def required(record, key):
    value = record.get(key)
    if not isinstance(value, str) or not value.strip() or value.startswith("replace-with-"):
        raise ValueError(f"Missing or invalid {key}")
    return value


def identity(result, attempt):
    fields = {key: required(result, key) for key in ("comparison_id", "scenario_id")}
    for key in ("name", "version", "model", "reasoning_effort"):
        fields[f"client.{key}"] = required(result["client"], key)
    for key in ("initial_state_sha256", "fixture_revision", "permissions", "environment", "tools", "prompt_sha256"):
        fields[key] = required(result["conditions"], key)
    for key in ("common_task_sha256", "acceptance_requirements", "verification_requirements",
                "timing_boundary", "execution_mode"):
        fields[key] = required(attempt, key)
    for key in ("skill_revision", "toolkit_version"):
        fields[key] = required(result, key) if result.get(key) is not None else None
    for key in ("initial_state_sha256", "prompt_sha256", "common_task_sha256"):
        if not re.fullmatch("[0-9a-f]{64}", fields[key]):
            raise ValueError(f"Invalid {key}")
    if result.get("schema_version") != 1 or result["metrics"].get("scope") != "scenario-session":
        raise ValueError("Expected scenario-session result schema version 1")
    return fields


def number(record, key):
    status = record.get("status", "unavailable")
    if status == "unavailable":
        return None
    value = record.get(key)
    if status not in ("derived", "reported", "estimated") or (
        value is not None and (type(value) is not int or value < 0)
    ):
        raise ValueError(f"Invalid metric {key}")
    return value


def values(metrics):
    tokens = metrics.get("tokens", {})
    row = {key: number(tokens, key) for key in TOKENS}
    for key in COUNTS:
        row[key] = number(metrics.get(key, {}), "value")
    for parent, subset in (("input", "cached_input"), ("output", "reasoning")):
        if None not in (row[parent], row[subset]) and row[subset] > row[parent]:
            raise ValueError(f"Invalid {subset}")
    for key, left, right, sign in (("uncached_input", "input", "cached_input", -1), ("total", "input", "output", 1)):
        if None not in (row[left], row[right]):
            expected = row[left] + sign * row[right]
            if row[key] not in (None, expected):
                raise ValueError(f"Inconsistent {key}")
            row[key] = expected
    return row


def verdict(metrics, attempt):
    checks = {key: attempt.get(key) for key in CHECKS}
    if any(value is not None and type(value) is not bool for value in checks.values()):
        raise ValueError("Expected true, false or null for each compliance assessment")
    acceptance = metrics.get("acceptance", {})
    passed, total = (number(acceptance, key) for key in ("passed", "total"))
    if passed is not None and total is not None and passed > total:
        raise ValueError("Invalid acceptance counts")
    accepted = None if not total or passed is None or acceptance.get("status") == "estimated" else passed == total
    evidence = (accepted, *checks.values())
    success = False if False in evidence else None if None in evidence else True
    return dict(checks, passed=passed, criteria=total, accepted=accepted, verified_success=success)


def aggregate(rows):
    summary = {"attempts": len(rows), "verified_successes": sum(row["verified_success"] is True for row in rows)}
    for key in TOKENS + COUNTS:
        amounts = [row[key] for row in rows]
        summary[key] = None if None in amounts else sum(amounts)
    successes = summary["verified_successes"]
    total = summary["total"]
    summary["tokens_per_verified_success"] = total / successes if successes and total is not None else None
    return summary


def difference(left, right):
    delta = None if left is None or right is None else right - left
    percent = None if delta is None or not left else round(100 * delta / left, 4)
    return {"absolute": delta, "relative_percent": percent}


def compare(manifest, directory):
    vary = manifest["vary"]
    if not isinstance(vary, list) or not set(vary) <= VARIABLES or len(set(vary)) != len(vary):
        raise ValueError("Invalid experimental differences")
    identities, groups, ids, used = {}, {}, set(), set()
    criteria = set()

    def claim(name):
        path = (directory / name).resolve()
        if path in used:
            raise ValueError("Reused result or trace file")
        used.add(path)
        return path

    def imported(names):
        if not isinstance(names, list) or not names:
            raise ValueError("Expected a nonempty list of trace files")
        return values(eval_codex.import_evidence([claim(name) for name in names])["metrics"])

    for attempt in manifest["attempts"]:
        label = required(attempt, "id")
        if label in ids:
            raise ValueError("Duplicate attempt ID")
        ids.add(label)
        result = json.loads(claim(required(attempt, "result")).read_text(encoding="utf-8"))
        condition = result["comparison_condition"]
        if condition not in CONDITIONS:
            raise ValueError("Invalid comparison condition")
        fields = identity(result, attempt)
        if identities.setdefault(condition, fields) != fields:
            raise ValueError(f"Inconsistent requirements within {condition}")
        metrics = result["metrics"]
        row = values(metrics)
        if "rollouts" in attempt:
            observed = imported(attempt["rollouts"])
            for key, value in observed.items():
                if value is not None and row[key] not in (None, value):
                    raise ValueError(f"Result disagrees with imported {key}")
            row = observed
        assessment = verdict(metrics, attempt)
        if assessment["criteria"]:
            criteria.add(assessment["criteria"])
        groups.setdefault(condition, []).append(dict(row, id=label, **assessment))

    if len(groups) != 2:
        raise ValueError("Expected two conditions")
    if len(criteria) > 1:
        raise ValueError("Inconsistent acceptance criteria counts")
    left, right = [name for name in CONDITIONS if name in groups]
    first, second = identities[left], identities[right]
    changed = {key for key in first if first[key] != second[key]}
    if changed != set(vary):
        raise ValueError("Undeclared or absent differences: " + ", ".join(sorted(changed ^ set(vary))))
    if not changed:
        raise ValueError("Expected an explicit experimental difference")
    totals = {name: aggregate(groups[name]) for name in (left, right)}
    return {
        "comparison_id": first["comparison_id"], "scenario_id": first["scenario_id"],
        "common": {key: value for key, value in first.items() if key not in changed},
        "order": [left, right], "differences": {key: [first[key], second[key]] for key in sorted(changed)},
        "conditions": totals, "attempts": groups,
        "delta": {key: difference(value, totals[right][key]) for key, value in totals[left].items()},
        "evaluation_overhead": imported(manifest["overhead"]) if "overhead" in manifest else None,
    }


def markdown(report):
    def cell(value):
        if value is None:
            return "—"
        if isinstance(value, bool):
            return "pass" if value else "fail"
        if isinstance(value, float):
            return f"{value:.4f}".rstrip("0").rstrip(".")
        return str(value).replace("|", "\\|").replace("\n", " ")

    def line(items):
        return "| " + " | ".join(map(cell, items)) + " |"

    left, right = report["order"]
    totals = report["conditions"]
    lines = [f"# {cell(report['scenario_id'])} ({cell(report['comparison_id'])})", "",
             line(["Experimental difference", left, right]), "| --- | --- | --- |"]
    lines.extend(line([key, *pair]) for key, pair in report["differences"].items())
    lines += ["", "## All attempts", "", line(["Metric", left, right, "Change", "Change (%)"]),
              "| --- | ---: | ---: | ---: | ---: |"]
    for key, delta in report["delta"].items():
        lines.append(line([key, totals[left][key], totals[right][key], delta["absolute"], delta["relative_percent"]]))
    lines += ["", "## Verification", "", line(["Condition", "Attempt", "Acceptance", *CHECKS, "Verified"]),
              "| --- | --- | --- | --- | --- | --- | --- |"]
    for name in report["order"]:
        for row in report["attempts"][name]:
            lines.append(line([name, row["id"], row["accepted"], *(row[key] for key in CHECKS), row["verified_success"]]))
    overhead = report["evaluation_overhead"] or {}
    lines += ["", "## Evaluation overhead (excluded from delivery)", "", "| Metric | Value |", "| --- | ---: |"]
    lines.extend(line([key, overhead.get(key)]) for key in TOKENS + COUNTS)
    return "\n".join(lines + ["", "— means unavailable or undefined. Changes use the first condition as reference.", ""])


def main(argv=None):
    parser = argparse.ArgumentParser(prog="eval_compare.py", description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--format", choices=("json", "markdown"), default="json")
    args = parser.parse_args(argv)
    try:
        report = compare(json.loads(args.manifest.read_text(encoding="utf-8")), args.manifest.parent)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.error(f"Invalid comparison: {error}")
    if args.format == "markdown":
        print(markdown(report), end="")
    else:
        print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
