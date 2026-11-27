"""Starts a hook from the plugin's own files; a failure exits 2, or 0 for the advisory start."""

from __future__ import annotations

import sys
from pathlib import Path

# hooks.json runs this with `python3 -I`, so PYTHONPATH and the user site stay off the path.
MINIMUM_PYTHON = (3, 11)
EXIT_BLOCK = 2
SRC = Path(__file__).resolve().parents[1] / "src"
# Only a Pre hook can block; the others run after the tool or the session, and lose a record.
OUTCOMES = {
    "pre": "call blocked",
    "post": "call not recorded",
    "fail": "call not recorded",
    "end": "questions not freed",
    "start": "no brief of the fal run",
}
# A session start only informs: its failure exits 0, so the user sees no hook error for it.
ADVISORY = frozenset({"start"})


def run(argv: list[str]) -> int:
    outcome = OUTCOMES.get(argv[0], "call blocked") if argv else "call blocked"
    failed = 0 if argv and argv[0] in ADVISORY else EXIT_BLOCK
    if sys.version_info < MINIMUM_PYTHON:
        found = ".".join(str(part) for part in sys.version_info[:3])
        sys.stderr.write(f"fal-media guard: needs Python 3.11 or newer, found {found}; {outcome}\n")
        return failed
    sys.path.insert(0, str(SRC))
    try:
        from falkit.hook_main import main

        return int(main(argv))
    except Exception as error:
        # A call that was not checked must not run, whatever went wrong.
        sys.stderr.write(
            f"fal-media guard: cannot run falkit from {SRC} ({type(error).__name__}: {error}); "
            f"{outcome}\n"
        )
        return failed


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
