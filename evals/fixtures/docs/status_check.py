"""Expose status CLI readiness as an exit code for job automation."""

import subprocess
import sys
from pathlib import Path


def main() -> int:
    cli = Path(__file__).with_name("cli.py")
    result = subprocess.run([sys.executable, str(cli)], capture_output=True, text=True, check=False)
    return 0 if result.returncode == 0 and result.stdout.strip() in {"ok", "ready"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
