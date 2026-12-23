"""Exercise Factory v1 using disposable copies of the fictional hierarchy."""

from dataclasses import FrozenInstanceError, replace
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from toolkit.factory import Providers, load_factory


class FactoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "trusted"
        shutil.copytree(ROOT / "docs/examples/factory", self.root)
        self.factory = self.root / "factory.yaml"
        self.team = self.root / "maintenance/team.yaml"
        self.alpha = self.team.with_name("alpha.yaml")
        self.beta = self.team.with_name("beta.yaml")

    def load(self):
        return load_factory("factory.yaml", trusted_root=self.root)

    def modify(self, path, **changes):
        data = yaml.safe_load(path.read_text())
        data.update(changes)
        path.write_text(yaml.safe_dump(data))

    def reject(self, path, variants, diagnostic=".*"):
        original = path.read_bytes()
        for changes in variants:
            with self.subTest(changes=changes):
                self.modify(path, **changes)
                try:
                    with self.assertRaisesRegex(ValueError, diagnostic):
                        self.load()
                finally:
                    path.write_bytes(original)
        self.load()

    def test_example(self):
        factory = self.load()
        team, = factory.teams
        alpha, beta = team.projects
        self.assertEqual((factory.id, team.id, alpha.id, beta.id), ("sample", "maintenance", "alpha", "beta"))
        self.assertEqual((alpha.scm, alpha.ci, alpha.dependency), ("forge", "runner", "updater"))
        self.assertEqual(team.policy.max_tokens, 50000)
        self.assertEqual((alpha.policy.max_tokens, beta.policy.max_tokens), (12000, 24000))
        self.assertEqual(alpha.policy.max_attempts, 2)
        self.assertEqual(alpha.policy.operations, ("dependency-update",))
        self.assertEqual(alpha.policy.capabilities, ("read-only", "workspace-write"))
        self.assertEqual(alpha.policy.verification, ("dependency-review", "independent-verification"))
        self.assertEqual(alpha.policy.evidence, ("change-report", "revision-report"))
        self.assertEqual(alpha.policy.ci_checks, ("build", "unit"))
        self.assertEqual(beta.policy.ci_checks, ("build", "integration"))

    def test_yaml_constraints(self):
        raw = self.factory.read_text()
        for suffix, diagnostic in (
            ("[", "while parsing"), ("id: again", "Duplicate key"), ("policy: {}", "Duplicate key"),
            ("other: text", "expected fields"), ("---\n{}", "single document"),
            ("<<: {}", "merge keys forbidden"), ("x: &a [*a]", "anchors, aliases"),
            ("x: *unknown", "anchors, aliases"),
        ):
            with self.subTest(suffix=suffix):
                self.factory.write_text(raw + suffix)
                with self.assertRaisesRegex(ValueError, diagnostic):
                    self.load()
                self.factory.write_text(raw)
        self.load()
        for value in ("!!str sample", "!custom sample", "&id sample"):
            with self.subTest(value=value):
                self.factory.write_text(raw.replace("id: sample", "id: " + value))
                with self.assertRaisesRegex(ValueError, "anchors, aliases"):
                    self.load()
                self.factory.write_text(raw)
        self.load()
        for value in ("true", "123", "null"):
            with self.subTest(value=value):
                self.factory.write_text(raw.replace("id: sample", "id: " + value))
                with self.assertRaisesRegex(ValueError, "YAML string|nonempty text"):
                    self.load()
                self.factory.write_text(raw)
        self.factory.write_text(raw.replace("id: sample", "id: on"))
        self.assertEqual(self.load().id, "on")
        self.factory.write_text(raw.replace("max_tokens:", "max_tokens: 1\n  max_tokens:"))
        with self.assertRaisesRegex(ValueError, "Duplicate key"):
            self.load()

    def test_yaml_limits(self):
        raw = self.factory.read_text()
        for replacement, diagnostic in (
            ("[" * 30 + "]" * 30, "complexity limit"),
            ("[" + "a," * 2100 + "]", "complexity limit"),
            ("[] #" + "x" * 65536, "configuration too large"),
        ):
            with self.subTest(diagnostic=diagnostic):
                self.factory.write_text(raw.replace("[maintenance/team.yaml]", replacement))
                with self.assertRaisesRegex(ValueError, diagnostic):
                    self.load()
                self.factory.write_text(raw)
                self.load()

    def test_file_limit(self):
        refs = []
        for index in range(127):
            path = self.team.with_name(f"project-{index}.yaml")
            shutil.copyfile(self.alpha, path)
            self.modify(path, id=path.stem, repository=path.stem)
            refs.append(path.name)
        self.modify(self.team, projects=refs[:-1])
        self.assertEqual(len(self.load().teams[0].projects), 126)
        self.modify(self.team, projects=refs)
        with self.assertRaisesRegex(ValueError, "too many configuration files"):
            self.load()

    def test_ceiling_syntax_and_bounds(self):
        raw = self.factory.read_text()
        for key, original in (("max_tokens", 50000), ("max_attempts", 4)):
            def set_limit(value):
                self.factory.write_text(raw.replace(f"{key}: {original}", f"{key}: {value}"))

            set_limit(2**63 - 1)
            self.assertEqual(getattr(self.load().policy, key), 2**63 - 1)
            for value, diagnostic in (
                (2**63, "invalid or expanded"), ('"42"', "invalid or expanded"),
                ("042", "unsigned decimal"), ("+42", "unsigned decimal"),
                ("0x2a", "unsigned decimal"), ("4.2", "YAML string"),
            ):
                with self.subTest(key=key, value=value):
                    set_limit(value)
                    with self.assertRaisesRegex(ValueError, diagnostic):
                        self.load()
            self.factory.write_text(raw)
            self.load()

    def test_required_controls(self):
        base = yaml.safe_load(self.factory.read_text())["policy"]
        self.reject(self.factory, [{"policy": base | change} for change in (
            {"verification": ["review"]}, {"evidence": []}, {"max_tokens": None},
            {"operations": ["merge"]}, {"capabilities": ["invented"]})])
        self.modify(self.factory, policy=base | {"ci_checks": []})
        self.reject(self.alpha, [{"policy": {}}])

    def test_structure(self):
        for path in (self.factory, self.team, self.alpha):
            self.reject(path, [{"schema_version": version} for version in (2, True, "1", 1.0)]
                        + [{"kind": "Unknown"}, {"policy": None}, {"extra": []}, {"id": []}])
        self.reject(self.alpha, [{"policy": policy} for policy in (
            {"max_tokens": True}, {"max_attempts": -1}, {"operations": "dependency-update"},
            {"scope": ["../secret"]}, {"evidence": [1]}, {"ci_checks": ["a", "a"]},
            {"command": "run"}, {"capabilities": None}, {"operations": ["merge"]})])
        self.reject(self.team, [{"roles": ["invented"]}, {"projects": [1]}])
        self.reject(self.factory, [{"policy": {}}, {"providers": {"scm": []}}])

    def test_references_and_ownership(self):
        self.reject(self.team, [{"projects": ["team.yaml"]}], "cycle or ambiguous")
        self.reject(self.team, [{"projects": ["missing.yaml"]}], "missing or untrusted")
        self.reject(self.team, [{"projects": [ref]} for ref in (
            "../factory.yaml", "https://example.invalid/a", "/candidate.yaml",
            "$HOME/a", "file:a", "a\\b")], "literal relative path")
        self.reject(self.alpha, [{"id": "maintenance"}, {"id": "beta"},
                                 {"repository": "fictional-beta-001"}])
        other = self.team.with_name("other.yaml")
        shutil.copyfile(self.team, other)
        self.modify(other, id="other")
        self.modify(self.factory, teams=["maintenance/team.yaml", "maintenance/other.yaml"])
        with self.assertRaisesRegex(ValueError, "cycle or ambiguous"):
            self.load()

    def test_trust_boundary(self):
        candidate = self.root.parent / "candidate.yaml"
        self.alpha.rename(candidate)
        self.alpha.symlink_to(candidate)
        with self.assertRaisesRegex(ValueError, "symlink"):
            self.load()
        self.alpha.unlink()
        candidate.rename(self.alpha)
        self.load()
        for reference in (str(self.factory), "../candidate.yaml", "./factory.yaml"):
            with self.subTest(reference=reference), self.assertRaisesRegex(ValueError, "literal relative path"):
                load_factory(reference, trusted_root=self.root)
        self.load()
        with self.assertRaisesRegex(ValueError, "absolute trusted"):
            load_factory("factory.yaml", trusted_root=Path("."))
        with self.assertRaises(TypeError):
            load_factory("factory.yaml")

    def test_linked_files_and_directories(self):
        link = self.root.parent / "alias.yaml"
        link.hardlink_to(self.alpha)
        with self.assertRaisesRegex(ValueError, "cycle or ambiguous"):
            self.load()
        link.unlink()
        self.load()
        (self.root / "alias").symlink_to(self.team.parent, target_is_directory=True)
        self.reject(self.factory, [{"teams": ["alias/team.yaml"]}], "symlink forbidden")

    def test_no_expansion(self):
        self.reject(self.alpha, [{"policy": policy} for policy in (
            {"operations": ["lockfile-refresh"]}, {"capabilities": ["structured-response"]},
            {"scope": ["packages/private/sub"]}, {"scope": ["packages2"]},
            {"scope": ["packages", "packages/private"]},
            {"max_tokens": 50001}, {"max_attempts": 3}, {"providers": {}})])
        self.reject(self.alpha, [{"scm": "runner"}, {"dependency": "forge"}, {"ci": "unknown"}])

    def test_deny_precedence(self):
        self.modify(self.team, policy={"denied_operations": ["lockfile-refresh"],
                                       "denied_scope": ["packages/alpha/internal"]})
        self.modify(self.alpha, policy={"denied_operations": ["dependency-update"]})
        policy = self.load().teams[0].projects[0].policy
        self.assertEqual(policy.operations, ())
        self.assertTrue(policy.permits_path("packages/alpha/internal2"))
        self.assertFalse(policy.permits_path("packages/alpha/internal/a"))
        self.assertFalse(policy.permits_path("packages/private"))
        self.reject(self.alpha, [{"policy": {"operations": ["lockfile-refresh"]}}])

    def test_empty_and_omitted(self):
        self.modify(self.alpha, policy={"operations": [], "capabilities": [], "scope": [],
                                        "max_tokens": 0, "verification": [], "evidence": []})
        team = self.load().teams[0]
        policy = team.projects[0].policy
        self.assertEqual((policy.operations, policy.capabilities, policy.scope), ((), (), ()))
        self.assertEqual(policy.max_tokens, 0)
        self.assertEqual(policy.evidence, team.policy.evidence)
        self.assertEqual(policy.verification, team.policy.verification)
        self.modify(self.alpha, policy={})
        self.assertEqual(self.load().teams[0].projects[0].policy, team.policy)

    def test_immutable_models(self):
        factory = self.load()
        digest = factory.digest
        team, = factory.teams
        project = team.projects[0]
        policy = project.policy
        for model, key, mutable in (
            (factory, "teams", [team]), (factory.providers, "ci", ["runner"]),
            (team, "projects", [project]), (team, "roles", ([],)),
            (project, "policy", {}), (policy, "scope", ["packages"]),
        ):
            with self.subTest(key=key):
                with self.assertRaises(FrozenInstanceError):
                    setattr(model, key, mutable)
                with self.assertRaises(TypeError):
                    vars(model)
                with self.assertRaises(TypeError):
                    replace(model, **{key: mutable})
        with self.assertRaises(TypeError):
            Providers(["forge"], ("runner",), ("updater",))
        with self.assertRaises(TypeError):
            policy.scope[0] = "packages"
        self.assertEqual(replace(policy, max_tokens=1).max_tokens, 1)
        self.assertEqual(policy.max_tokens, 12000)
        self.assertEqual(factory.digest, digest)
        self.assertEqual(self.load().digest, digest)

    def test_digest_bindings_and_denials(self):
        registry = yaml.safe_load(self.factory.read_text())["providers"]
        self.modify(self.factory, providers={k: v + ["alternate"] for k, v in registry.items()})
        digest = self.load().digest
        original = self.alpha.read_bytes()
        for category in registry:
            self.modify(self.alpha, **{category: "alternate"})
            self.assertNotEqual(self.load().digest, digest)
            self.alpha.write_bytes(original)
        self.assertEqual(self.load().digest, digest)
        base = yaml.safe_load(self.factory.read_text())["policy"]
        self.modify(self.factory, policy=base | {"denied_scope": ["packages/alpha/internal"]})
        changed = self.load()
        self.assertFalse(changed.teams[0].projects[0].policy.permits_path("packages/alpha/internal"))
        self.assertNotEqual(changed.digest, digest)

    def test_digest(self):
        factory = self.load()
        self.assertRegex(factory.digest, r"^[0-9a-f]{64}$")
        self.modify(self.team, projects=["beta.yaml", "alpha.yaml"], roles=["verifier", "lead", "implementer"])
        self.modify(self.alpha, policy={"ci_checks": ["unit", "build"], "max_tokens": 12000,
                                        "scope": ["packages/alpha", "packages/alpha/sub"]})
        self.assertEqual(factory, self.load())
        self.assertEqual(factory.digest, self.load().digest)
        for path, old, new in ((self.factory, "50000", "49000"), (self.factory, "[forge]", "[forge, second]"),
                               (self.team, "change-report", "report"), (self.beta, "24000", "23000"),
                               (self.alpha, "fictional", "another"), (self.alpha, "unit", "lint")):
            original = path.read_text()
            path.write_text(original.replace(old, new))
            self.assertNotEqual(factory.digest, self.load().digest)
            path.write_text(original)

    def test_no_external_effects(self):
        def snapshot():
            return {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

        before = snapshot()
        with patch("subprocess.Popen", side_effect=AssertionError), patch("os.system", side_effect=AssertionError), \
                patch("socket.socket", side_effect=AssertionError):
            self.load()
        self.assertEqual(before, snapshot())
