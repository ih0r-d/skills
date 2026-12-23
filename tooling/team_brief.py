"""Compatibility entry point for toolkit.teams.brief."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from toolkit.teams.brief import main


if __name__ == "__main__":
    main()
