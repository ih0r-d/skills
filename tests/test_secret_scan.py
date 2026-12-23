"""Exercise the offline Git-history secret scan with synthetic data."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

SCANNER = Path(__file__).resolve().parents[1] / "scripts/scan_secrets.sh"
GITLEAKS = shutil.which("gitleaks")


class SecretScanTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.repo = root / "repository"
        self.repo.mkdir()
        self.bin = root / "bin"
        self.bin.mkdir()
        self.env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                    "GIT_AUTHOR_NAME": "Scan Fixture", "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
                    "GIT_COMMITTER_NAME": "Scan Fixture", "GIT_COMMITTER_EMAIL": "fixture@example.invalid"}
        self.git("init", "-q")
        (self.repo / "README.md").write_text("Clean fixture\n")
        self.clean = self.commit()

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, env=self.env, text=True).strip()

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "test: scan fixture")
        return self.git("rev-parse", "HEAD")

    def scan(self, *args, fake=False):
        env = {**self.env, "GITLEAKS_CONFIG": "/ambient/config", "GITLEAKS_CONFIG_TOML": "invalid"}
        if fake:
            env["PATH"] = str(self.bin) + os.pathsep + env["PATH"]
        return subprocess.run(["bash", str(SCANNER), *args], cwd=self.repo, env=env,
                              capture_output=True, text=True, timeout=30)

    def test_scan_forces_builtin_rules_redaction_and_explicit_history(self) -> None:
        stub = self.bin / "gitleaks"
        stub.write_text('''#!/usr/bin/env bash
if [[ "$1" = version ]]; then
  printf '8.30.0\\n'
  exit 0
fi
[[ -z "${GITLEAKS_CONFIG:-}" ]] || exit 99
printf '%s\\n' "$GITLEAKS_CONFIG_TOML" "$@"
exit 3
''')
        stub.chmod(0o755)
        result = self.scan(self.clean, fake=True)
        self.assertEqual(3, result.returncode, result.stderr)
        self.assertIn("[extend]\nuseDefault = true", result.stdout)
        self.assertIn("--redact=100", result.stdout)
        self.assertIn("--ignore-gitleaks-allow", result.stdout)
        self.assertIn("--gitleaks-ignore-path=/dev/null", result.stdout)
        self.assertIn(f"--log-opts=--diff-merges=first-parent {self.clean} --", result.stdout)
        failed = self.scan("--not-a-revision", fake=True)
        self.assertNotEqual(0, failed.returncode)
        self.assertNotIn("--redact", failed.stdout)

    @unittest.skipUnless(GITLEAKS, "Gitleaks integration tool is unavailable")
    def test_historical_synthetic_leak_fails_with_redacted_output(self) -> None:
        if subprocess.check_output([GITLEAKS, "version"], text=True).strip() != "8.30.0":
            self.skipTest("Gitleaks integration requires 8.30.0")
        secret = "ghp_" + "A0aB1bC2cD3dE4eF5fG6gH7hI8iJ9jK0kL1l"
        fixture = self.repo / "credential.txt"
        fixture.write_text(f"token={secret} # gitleaks:allow\n")
        self.commit()
        fixture.unlink()
        self.commit()
        self.assertEqual(0, self.scan(self.clean).returncode)
        result = self.scan()
        self.assertEqual(3, result.returncode, "Synthetic token must fail the history scan")
        self.assertNotIn(secret, result.stdout + result.stderr)
