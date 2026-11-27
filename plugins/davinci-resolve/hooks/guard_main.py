"""Starts the guard from the plugin's own files; `python3 -I` keeps PYTHONPATH and the user site
off the path, so a stray json.py there cannot replace a stdlib module inside the guard."""

import sys
from pathlib import Path

MINIMUM_PYTHON = (3, 11)
SRC = Path(__file__).resolve().parents[1] / "src"


def run() -> int:
    if sys.version_info < MINIMUM_PYTHON:
        found = ".".join(str(part) for part in sys.version_info[:3])
        sys.stderr.write(f"DaVinci Resolve guard: needs Python 3.11 or newer, found {found}\n")
        return 2
    sys.path.insert(0, str(SRC))
    # Claude Code lets a call through on exit 1, so every fault here must end in 2 with a reason.
    try:
        from dvrkit.guard_hook import main
    except Exception as error:
        sys.stderr.write(
            f"DaVinci Resolve guard: cannot load the plugin code in {SRC}: "
            f"{type(error).__name__}: {error}\n"
        )
        return 2
    try:
        return main()
    except Exception as error:
        sys.stderr.write(
            f"DaVinci Resolve guard failed ({type(error).__name__}: {error}); the call is blocked\n"
        )
        return 2


if __name__ == "__main__":
    sys.exit(run())
