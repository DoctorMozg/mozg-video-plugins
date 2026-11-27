"""The PostToolUse hook that keeps the resolve section of the review page current."""

from __future__ import annotations

import sys

from dvrkit.review_page_io import run_refresh_hook


def main() -> int:
    from dvrkit.review_page_cli import rebuild

    return run_refresh_hook("resolve", rebuild, sys.stdin.buffer)
