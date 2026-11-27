"""Starts the review-page refresh from the plugin's own files; it never fails the tool call."""

from __future__ import annotations

import sys
from pathlib import Path

MINIMUM_PYTHON = (3, 11)
SRC = Path(__file__).resolve().parents[1] / "src"


def run() -> int:
    # Exit 0 whatever happens: a failed page refresh must not stop the work.
    if sys.version_info < MINIMUM_PYTHON:
        return 0
    sys.path.insert(0, str(SRC))
    try:
        from dramakit.review_hook import main

        return int(main())
    except Exception as error:
        sys.stderr.write(f"dramakit page refresh skipped ({type(error).__name__}: {error})\n")
        return 0


if __name__ == "__main__":
    sys.exit(run())
