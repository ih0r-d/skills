"""Import one Codex root turn from local rollout JSONL or usage-only snapshots."""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timedelta
import json
from pathlib import Path

FIELDS = ("input_tokens", "output_tokens", "cached_input_tokens", "reasoning_output_tokens", "total_tokens")
CALLS = {"function_call", "custom_tool_call"}
METADATA = {"turn_context", "world_state", "inter_agent_communication_metadata"}


def identifier(record, key):
    value = record.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing or invalid {key}")
    return value


def counters(raw):
    if not isinstance(raw, dict):
        raise ValueError("Missing or invalid token counters")
    result = {}
    for key in FIELDS:
        value = raw.get(key)
        if value is None and key not in FIELDS[:2]:
            continue
        if type(value) is not int or value < 0:
            raise ValueError(f"Missing or invalid {key}")
        result[key] = value
    total = result["input_tokens"] + result["output_tokens"]
    if not total or result.setdefault("total_tokens", total) != total:
        raise ValueError("Empty usage or inconsistent total_tokens")
    for subset, parent in zip(FIELDS[2:4], FIELDS[:2]):
        if subset in result and result[subset] > result[parent]:
            raise ValueError(f"{subset} exceeds {parent}")
    return result


def events(path):
    with path.open(encoding="utf-8") as source:
        for number, line in enumerate(source, 1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except ValueError:
                raise ValueError(f"Malformed JSON on line {number}") from None
            if not isinstance(event, dict) or not isinstance(event.get("payload"), dict):
                raise ValueError(f"Unsupported event on line {number}")
            yield identifier(event, "type"), event["payload"], event


def instant(event):
    stamp = datetime.fromisoformat(identifier(event, "timestamp").replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("Timestamp requires a UTC offset")
    return stamp


def read_file(path, responses, calls, intervals):
    """A rollout covers exactly one turn. Usage snapshots may cover several threads."""
    boundaries = {}
    turns = set()
    observed = {}
    last = []
    ordinals = set()
    outputs = set()
    duplicates = 0
    rollout = False
    thread = None
    for kind, data, event in events(path):
        rollout |= kind != "token_usage_record"
        if "ordinal" in event:
            ordinal = event["ordinal"]
            if type(ordinal) is not int or ordinal < 0:
                raise ValueError("Invalid event ordinal")
            ordinals.add(ordinal)
        if kind == "token_usage_record":
            response = identifier(data, "response_id")
            turn = tuple(identifier(data, key) for key in ("root_turn_id", "thread_id", "turn_id"))
            turns.add(turn)
            usage = counters(data.get("usage"))
            row = (turn, usage, *(counters(data[key]) if key in data else None
                                  for key in ("turn_token_usage", "thread_token_usage")))
            if response in responses:
                if responses[response] != row:
                    raise ValueError("Conflicting response ID")
                duplicates += 1
            responses[response] = row
            observed[response] = usage, row[3]
        elif kind == "event_msg":
            label = identifier(data, "type")
            if label in ("task_started", "task_complete"):
                if label in boundaries:
                    raise ValueError("Multiple task boundaries in one rollout")
                boundaries[label] = (identifier(data, "root_turn_id"), identifier(data, "turn_id"), instant(event))
            elif label == "token_count":
                info = data.get("info")
                if not isinstance(info, dict):
                    raise ValueError("Missing token_count info")
                cumulative = counters(info["total_token_usage"]) if "total_token_usage" in info else None
                last.append((counters(info.get("last_token_usage")), cumulative))
            elif label not in {"thread_settings_applied", "item_completed", "item_started", "agent_message"}:
                raise ValueError("Unsupported rollout event message")
        elif kind == "response_item":
            label = identifier(data, "type")
            if label in CALLS:
                if "task_started" not in boundaries or "task_complete" in boundaries:
                    raise ValueError("Tool call outside task")
                key = (boundaries["task_started"][1], identifier(data, "call_id"))
                if calls.setdefault(key, data) != data:
                    raise ValueError("Conflicting tool call ID")
            elif label in {"function_call_output", "custom_tool_call_output"}:
                outputs.add(identifier(data, "call_id"))
            elif label not in {"message", "agent_message", "additional_tools", "reasoning"}:
                raise ValueError("Unsupported response item")
        elif kind == "session_meta":
            thread = identifier(data, "id")
        elif kind not in METADATA:
            raise ValueError("Unsupported evidence format")

    if not observed:
        raise ValueError("No response usage records")
    if rollout:
        if len(turns) != 1 or set(boundaries) != {"task_started", "task_complete"}:
            raise ValueError("Expected one complete task per rollout")
        root, owner, turn = turns.pop()
        start, end = boundaries["task_started"], boundaries["task_complete"]
        if start[:2] != (root, turn) or end[:2] != (root, turn) or thread not in (None, owner):
            raise ValueError("Inconsistent rollout identity")
        interval = start[2], end[2]
        if end[2] < start[2] or intervals.setdefault(turn, interval) != interval:
            raise ValueError("Invalid or conflicting task interval")
        if ordinals and max(ordinals) - min(ordinals) + 1 != len(ordinals):
            raise ValueError("Gap in rollout event ordinals")
        if any((turn, call) not in calls for call in outputs):
            raise ValueError("Missing model tool call for output")
        if last:
            if len(last) != len(observed):
                raise ValueError("Incomplete token_count sequence")
            for (usage, cumulative), (latest, total) in zip(observed.values(), last):
                if latest != usage or (total and cumulative and total != cumulative):
                    raise ValueError("token_count disagrees with responses")
    return duplicates, rollout


def reconcile(responses):
    """Check cumulative counters in capture order, allowing pre-existing thread history."""
    threads = {}
    turns = {}
    totals = Counter()
    available = set(FIELDS)
    for (_, thread, turn), usage, turn_count, thread_count in responses.values():
        totals.update(usage)
        available.intersection_update(usage)
        for key in usage:
            turn_key, thread_key = (turn, key), (thread, key)
            turns[turn_key] = turns.get(turn_key, 0) + usage[key]
            if turn_count and key in turn_count and turn_count[key] != turns[turn_key]:
                raise ValueError("Inconsistent cumulative turn usage")
            if thread_count and key in thread_count:
                previous = thread_count[key] - usage[key]
                if previous < 0 or threads.get(thread_key, previous) != previous:
                    raise ValueError("Inconsistent cumulative thread usage")
                threads[thread_key] = thread_count[key]
            elif thread_key in threads:
                threads[thread_key] += usage[key]
    cached = totals["cached_input_tokens"] if "cached_input_tokens" in available else None
    return {
        "input": totals["input_tokens"], "cached_input": cached,
        "uncached_input": totals["input_tokens"] - cached if cached is not None else None,
        "output": totals["output_tokens"],
        "reasoning": totals["reasoning_output_tokens"] if "reasoning_output_tokens" in available else None,
        "total": totals["total_tokens"], "status": "derived", "source": "token_usage_record.usage",
    }


def timing(root, intervals):
    start, end = intervals[root]
    edges = []
    for turn, (left, right) in intervals.items():
        if turn != root:
            if left < start or right > end:
                raise ValueError("Child outside root interval")
            edges.extend(((left, 1), (right, -1)))
    # Count wall time with at least two active children once, even for three-way overlap.
    active = 0
    previous = start
    overlap = timedelta()
    for stamp, delta in sorted(edges):
        if active >= 2:
            overlap += stamp - previous
        previous = stamp
        active += delta
    ms = timedelta(milliseconds=1)
    return (end - start) // ms, overlap // ms if len(edges) >= 4 else None


def metric(value, source):
    return {"value": value, "status": "derived" if value is not None else "unavailable", "source": source}


def import_evidence(paths):
    responses, calls, intervals = {}, {}, {}
    files = [read_file(path, responses, calls, intervals) for path in paths]
    if len({rollout for _, rollout in files}) > 1:
        raise ValueError("Cannot mix snapshots and rollouts")
    roots = {turn[0] for turn, *_ in responses.values()}
    if len(roots) != 1:
        raise ValueError("Expected exactly one root turn")
    root = roots.pop()
    owners = {}
    for (_, thread, turn), *_ in responses.values():
        if owners.setdefault(turn, thread) != thread:
            raise ValueError("Conflicting turn owner")
    if root not in owners:
        raise ValueError("Missing root responses")
    duration = overlap = None
    if intervals:
        if set(intervals) != set(owners) or len(set(owners.values())) != len(owners):
            raise ValueError("Expected one rollout per thread")
        if sum(call.get("name") == "spawn_agent" for call in calls.values()) > len(owners) - 1:
            raise ValueError("Missing child rollout for observed spawn")
        duration, overlap = timing(root, intervals)
    tokens = reconcile(responses)
    return {
        "metrics": {
            "tokens": tokens,
            "responses": metric(len(responses), "token_usage_record.response_id"),
            "tool_calls": metric(len(calls) if intervals else None, "response_item.call_id"),
            "duration_ms": metric(duration, "root task event timestamps"),
            "child_overlap_ms": metric(overlap, "child task event timestamps"),
        },
        "evidence": {
            "coverage": "bounded rollouts" if intervals else "usage snapshot only",
            "threads": len(set(owners.values())),
            "duplicate_responses": sum(count for count, _ in files),
            "missing_token_fields": [key for key, value in tokens.items() if value is None],
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", type=Path, nargs="+", help="JSONL files for the same root turn")
    args = parser.parse_args(argv)
    try:
        result = import_evidence(args.paths)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
