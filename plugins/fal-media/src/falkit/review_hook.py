"""The PostToolUse hook that keeps the fal section of the review page current."""

from __future__ import annotations

import sys

from falkit.review_page_io import run_refresh_hook


def main() -> int:
    from falkit.review_page_cli import rebuild

    return run_refresh_hook("fal", rebuild, sys.stdin.buffer)
