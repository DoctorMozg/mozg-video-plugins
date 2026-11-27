"""The PostToolUse hook that keeps the drama section of the review page current."""

from __future__ import annotations

import sys

from dramakit.review_page_io import run_refresh_hook


def main() -> int:
    from dramakit.review_page_cli import rebuild

    return run_refresh_hook("drama", rebuild, sys.stdin.buffer)
