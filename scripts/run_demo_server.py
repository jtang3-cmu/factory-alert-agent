"""Run the test station directly from a source checkout."""

import os
import runpy
import sys
from pathlib import Path

if __name__ == "__main__":
    repository = Path(__file__).resolve().parents[1]
    source_root = repository / "src"
    sys.path.insert(0, str(source_root))
    try:
        runpy.run_module("factory_agent.demo_server", run_name="__main__")
    except ModuleNotFoundError as error:
        windows_candidates = (
            repository / ".venv" / "python.exe",
            repository / ".venv" / "Scripts" / "python.exe",
        )
        environment_python = (
            next((candidate for candidate in windows_candidates if candidate.is_file()), None)
            if sys.platform == "win32"
            else repository / ".venv" / "bin" / "python"
        )
        if environment_python is None:
            raise SystemExit(
                f"Missing dependency {error.name!r}. Run `make setup`, then retry this command."
            ) from error
        if environment_python.is_file() and environment_python.resolve() != Path(sys.executable):
            print(f"Project dependencies are missing; retrying with {environment_python}")
            os.execv(
                str(environment_python),
                [str(environment_python), str(Path(__file__).resolve()), *sys.argv[1:]],
            )
        raise SystemExit(
            f"Missing dependency {error.name!r}. Run `make setup`, then retry this command."
        ) from error
