"""Offline Codex accounting with synthetic records only."""

from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from toolkit.evaluation import codex as eval_codex


def counts(n=1):
    return {"input_tokens": 10*n, "cached_input_tokens": 7*n, "output_tokens": 3*n,
            "reasoning_output_tokens": n, "total_tokens": 13*n}


def response(turn="root", thread=None, response_id=None, **fields):
    return {"type": "token_usage_record", "payload": {
        "root_turn_id": "root", "turn_id": turn, "thread_id": thread or turn,
        "response_id": response_id or turn, "usage": counts(), **fields,
    }}


def call(name="exec", kind="custom_tool_call"):
    return {"type": "response_item", "payload": {"type": kind, "name": name, "call_id": name}}


def rollout(turn="root", start=0, end=20, calls=()):
    def boundary(kind, second):
        return {"type": "event_msg", "timestamp": f"2026-01-01T00:00:{second:02d}.123Z",
                "payload": {"type": kind, "root_turn_id": "root", "turn_id": turn}}

    return [boundary("task_started", start), *calls, response(turn), boundary("task_complete", end)]


class CodexTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def read(self, *groups):
        paths = []
        for index, group in enumerate(groups):
            path = self.root / f"{index}.jsonl"
            path.write_text("\n".join(map(json.dumps, group)), encoding="utf-8")
            paths.append(path)
        return eval_codex.import_evidence(paths)

    def test_snapshot_deduplicates_and_excludes_prior_thread_history(self):
        first = response(turn_token_usage=counts(), thread_token_usage=counts(8))
        second = response(response_id="second", turn_token_usage=counts(2), thread_token_usage=counts(9))
        child = response("child", thread_token_usage=counts())
        resume = response("resume", "child", thread_token_usage=counts(2), turn_token_usage=counts())
        result = self.read([child, resume], [first, second], [first, second])
        self.assertEqual(2, result["evidence"]["duplicate_responses"])
        self.assertEqual(2, result["evidence"]["threads"])
        metrics = result["metrics"]
        self.assertEqual(4, metrics["responses"]["value"])
        self.assertEqual({"input": 40, "cached_input": 28, "uncached_input": 12, "output": 12,
                          "reasoning": 4, "total": 52, "status": "derived", "source": "token_usage_record.usage"},
                         metrics["tokens"])
        for field in ("duration_ms", "child_overlap_ms", "tool_calls"):
            self.assertIsNone(metrics[field]["value"])
            self.assertEqual("unavailable", metrics[field]["status"])

    def test_missing_subsets_are_unknown_even_if_other_records_report_them(self):
        result = self.read([response(), response(response_id="next", usage={"input_tokens": 2, "output_tokens": 0})])
        self.assertEqual(15, result["metrics"]["tokens"]["total"])
        self.assertEqual(["cached_input", "uncached_input", "reasoning"], result["evidence"]["missing_token_fields"])
        for field in result["evidence"]["missing_token_fields"]:
            self.assertIsNone(result["metrics"]["tokens"][field])

    def test_parallel_root_and_calls_are_counted_once(self):
        lead = rollout(calls=[call("spawn_agent", "function_call"), call(), call(), call(kind="custom_tool_call_output")])
        a = rollout("a", 1, 12, [call()])
        b = rollout("b", 5, 15)
        metrics = self.read(a, lead, b, lead)["metrics"]
        self.assertEqual(20000, metrics["duration_ms"]["value"])
        self.assertEqual(7000, metrics["child_overlap_ms"]["value"])
        self.assertEqual(3, metrics["tool_calls"]["value"])
        self.assertEqual(39, metrics["tokens"]["total"])

    def test_overlap_counts_wall_time_once_and_distinguishes_zero(self):
        a, b, c = rollout("a", 1, 10), rollout("b", 4, 11), rollout("c", 8, 12)
        self.assertEqual(7000, self.read(rollout(), a, b, c)["metrics"]["child_overlap_ms"]["value"])
        metrics = self.read(rollout(), a, rollout("b", 10, 11))["metrics"]
        self.assertEqual(0, metrics["child_overlap_ms"]["value"])
        self.assertEqual(0, metrics["tool_calls"]["value"])
        self.assertIsNone(self.read(rollout())["metrics"]["child_overlap_ms"]["value"])

    def test_rejects_unusable_or_inconsistent_usage(self):
        for key, value in (("input_tokens", None), ("output_tokens", False), ("cached_input_tokens", 11),
                           ("reasoning_output_tokens", 4), ("input_tokens", -1), ("total_tokens", 17)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.read([response(usage={**counts(), key: value})])
        for bad in (response(usage=counts(0)), response(response_id=" "), response(turn_token_usage=counts(2))):
            with self.assertRaises(ValueError):
                self.read([bad])

    def test_counter_disagreement(self):
        with self.assertRaisesRegex(ValueError, "thread usage"):
            self.read([response(thread_token_usage=counts()), response(response_id="next", thread_token_usage=counts(3))])
        events = rollout()
        events[1]["payload"]["thread_token_usage"] = counts(6)
        info = {"last_token_usage": counts(), "total_token_usage": counts(6)}
        events.insert(-1, {"type": "event_msg", "payload": {"type": "token_count", "info": info}})
        self.assertEqual(13, self.read(events)["metrics"]["tokens"]["total"])
        for key in info:
            changed = deepcopy(events)
            changed[-2]["payload"]["info"][key] = counts(2)
            with self.assertRaisesRegex(ValueError, "token_count"):
                self.read(changed)

    def test_conflicts_and_incomplete_association(self):
        other = response("other", root_turn_id="other")
        for groups in (([response(), other],), ([response("child")],),
                       ([response(), response(usage=counts(2))],),
                       ([response(), response(thread="other", response_id="next")],),
                       (rollout(), [response("child")]), (rollout(calls=[call("spawn_agent")]),),
                       (rollout(calls=[call(), call(kind="function_call")]),)):
            with self.subTest(groups=groups), self.assertRaises(ValueError):
                self.read(*groups)

    def test_rejects_broken_boundaries_and_gaps(self):
        wrong = rollout()
        wrong[-1]["payload"]["turn_id"] = "child"
        gap = rollout()
        gap[0]["ordinal"], gap[-1]["ordinal"] = 1, 3
        for group in (wrong, gap, rollout()[:-1], rollout(start=18, end=15),
                      rollout(calls=[call(kind="function_call_output")])):
            with self.assertRaises(ValueError):
                self.read(group)
        with self.assertRaisesRegex(ValueError, "outside root"):
            self.read(rollout(), rollout("child", 10, 25))

    def test_rejects_unsupported_formats_and_malformed_json(self):
        for group in ([], [{"type": "turn.completed", "usage": counts()}], [None],
                      rollout(calls=[call(kind="unknown_call")])):
            with self.assertRaises(ValueError):
                self.read(group)
        path = self.root / "bad"
        path.write_text("{", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "line 1"):
            eval_codex.import_evidence([path])

    def test_cli_emits_only_summary(self):
        self.read([response(response_id="private-id")])
        with redirect_stdout(StringIO()) as output:
            eval_codex.main([str(self.root / "0.jsonl")])
        self.assertNotIn("private-id", output.getvalue())
        self.assertEqual(13, json.loads(output.getvalue())["metrics"]["tokens"]["total"])
