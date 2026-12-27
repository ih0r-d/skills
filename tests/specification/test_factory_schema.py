"""Exercise the offline v1 schema boundary separately from effective policy."""

from contextlib import chdir
from dataclasses import fields
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from toolkit.factory import Factory, Policy, Project, Providers, Team, load_factory, schema
from toolkit.factory.policy import CAPABILITIES, OPERATIONS

EXAMPLES = ROOT / "docs/examples/factory"
DIGEST = "e3eafeaf43ae12cd1bab7500a1322dc98ebeeaaff3efd36fa0d11c11ea0a5d1d"


class SchemaTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        schema._validators.cache_clear()
        self.addCleanup(schema._validators.cache_clear)

    def test_draft_and_model_agreement(self):
        for path in schema._ROOT.glob("*.json"):
            data = json.loads(path.read_text())
            self.assertEqual(data["$schema"], Draft202012Validator.META_SCHEMA["$id"])
            Draft202012Validator.check_schema(data)
        for model in Factory, Team, Project:
            doc = schema._validators()[model.__name__].schema
            keys = {field.name for field in fields(model)}
            self.assertEqual(keys, set(doc["properties"]))
            self.assertEqual(keys - {"delivery", "accounting", "execution", "client", "verifier", "checkout", "checks", "isolation", "model", "reasoning_effort"}, set(doc["required"]))
            self.assertEqual(model.__name__, doc["properties"]["kind"]["const"])
            self.assertEqual(schema.VERSION, doc["properties"]["schema_version"]["const"])
        providers = schema._validators()["Factory"].schema["properties"]["providers"]
        self.assertEqual(set(providers["properties"]), {field.name for field in fields(Providers)})
        defs = doc["$defs"]
        policy = defs["policy"]["properties"]
        self.assertEqual(set(policy), {field.name for field in fields(Policy)})
        self.assertEqual(set(policy["capabilities"]["items"]["enum"]), CAPABILITIES)
        self.assertEqual(set(defs["operations"]["items"]["enum"]), OPERATIONS)

    def test_examples_and_hints_offline(self):
        with chdir(self.root), patch("socket.socket", side_effect=AssertionError):
            for path in EXAMPLES.rglob("*.yaml"):
                raw = path.read_text()
                hint = raw.splitlines()[0].split("$schema=")[1]
                data = yaml.safe_load(raw)
                kind = data["kind"]
                self.assertEqual((path.parent / hint).resolve(), schema._ROOT / schema._FILES[kind])
                schema.validate(data, kind)
            self.assertEqual(load_factory("factory.yaml", trusted_root=EXAMPLES).digest, DIGEST)

    def test_hints_never_select_resources(self):
        shutil.copytree(EXAMPLES, self.root, dirs_exist_ok=True)
        path = self.root / "factory.yaml"
        content = path.read_text().split("\n", 1)[1]
        with patch("socket.socket", side_effect=AssertionError):
            path.write_text("# yaml-language-server: $schema=https://example.invalid/other\n" + content)
            self.assertEqual(load_factory("factory.yaml", trusted_root=self.root).digest, DIGEST)
            path.write_text("$schema: ../other.json\n" + content)
            with self.assertRaisesRegex(ValueError, "additionalProperties"):
                load_factory("factory.yaml", trusted_root=self.root)
            with self.assertRaisesRegex(ValueError, "unknown schema resource"):
                schema._resource("../factory.json")

    def test_invalid_resources(self):
        shutil.copytree(schema._ROOT, self.root, dirs_exist_ok=True)
        with patch.object(schema, "_ROOT", self.root), patch("socket.socket", side_effect=AssertionError):
            path = self.root / "team.json"
            raw = path.read_text()
            for original, replacement in (
                ("common.json#/$defs/paths", "https://example.invalid/schema"),
                ("common.json#/$defs/paths", "../common.json#/$defs/paths"),
                ("common.json#/$defs/paths", "common.json#/$defs/missing"),
                ("team.json", "unknown.json"),
                ('"object"', '"invalid"'),
            ):
                path.write_text(raw.replace(original, replacement))
                with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                    schema._validators()
            path.write_text(raw)
            common = self.root / "common.json"
            common.write_text(common.read_text().replace("#/$defs/identifier", "#/$defs/missing"))
            with self.assertRaisesRegex(ValueError, "unsupported schema reference"):
                schema._validators()

    def test_decoded_constraints(self):
        base = yaml.safe_load((EXAMPLES / "maintenance/alpha.yaml").read_text())
        for key in base:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, f"missing {key}"):
                schema.validate({k: v for k, v in base.items() if k != key}, "Project")
        for changes in [
            {"kind": "Team"}, {"schema_version": True}, {"schema_version": 2},
            {"id": "id\n"}, {"id": 1}, {"extra": "value"}, {"policy": []},
            {"policy": {"max_tokens": True}}, {"policy": {"max_tokens": 2**63}},
            {"policy": {"max_attempts": -1}}, {"policy": {"verification": ["a", "a"]}},
            {"policy": {"scope": ["a/../b"]}}, {"policy": {"scope": ["a\n"]}},
            {"policy": {"capabilities": ["unknown"]}}, {"policy": {"operations": ["unknown"]}},
        ]:
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "Project"):
                schema.validate(base | changes, "Project")

    def test_semantic_boundary_and_redaction(self):
        shutil.copytree(EXAMPLES, self.root, dirs_exist_ok=True)
        path = self.root / "maintenance/alpha.yaml"
        base = yaml.safe_load(path.read_text())
        for change, issue in [({"ci": "forge"}, "untrusted ci"),
                              ({"policy": {"max_attempts": 3}}, "expanded")]:
            schema.validate(base | change, "Project")
            path.write_text(yaml.safe_dump(base | change))
            with self.assertRaisesRegex(ValueError, issue):
                load_factory("factory.yaml", trusted_root=self.root)
        secret = "sensitive" * 500
        path.write_text(yaml.safe_dump(base | {"policy": {"operations": [secret]}}))
        for _ in range(2):
            with self.assertRaises(ValueError) as caught:
                load_factory("factory.yaml", trusted_root=self.root)
            self.assertEqual(str(caught.exception), f"invalid configuration {path}: "
                             "Project $.policy.operations[0] (enum): "
                             "expected enum ['dependency-update', 'lockfile-refresh', 'engineering']")
