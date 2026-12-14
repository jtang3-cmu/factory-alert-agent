"""Run the complete project pipeline in dependency order."""

import subprocess
import sys
from pathlib import Path


def main() -> int:
    """Run tests, generate data, and produce every pipeline artifact."""
    root = Path(__file__).resolve().parents[1]
    commands = [
        [sys.executable, "scripts/run_tests.py"],
        [sys.executable, "scripts/generate_data.py"],
        [sys.executable, "-m", "factory_agent.cli", "detect"],
        [sys.executable, "-m", "factory_agent.cli", "evaluate"],
        [sys.executable, "-m", "factory_agent.cli", "stream"],
        [sys.executable, "-m", "factory_agent.cli", "report"],
    ]
    for command in commands:
        subprocess.run(command, cwd=root, check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
