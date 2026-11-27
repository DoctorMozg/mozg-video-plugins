"""The table of contents a generated reference file over 100 lines opens with."""

from __future__ import annotations

from collections.abc import Sequence

# Twin of the block in tools/lint_skills.py, which dvrkit may not import; a change goes into both.
TOC_START = "<!-- toc:start -->"
TOC_END = "<!-- toc:end -->"
TOC_TITLE = "## Contents"
MAX_LINES_WITHOUT_TOC = 100


def with_contents(lines: Sequence[str]) -> list[str]:
    """The lines, which hold no block yet, with a table of contents before the first '## ' heading
    once they run over 100; the skill lint counts a file the same way, without its block."""
    headings = [index for index, line in enumerate(lines) if line.startswith("## ")]
    if len(lines) <= MAX_LINES_WITHOUT_TOC or not headings:
        return list(lines)
    first = headings[0]
    items = [f"- {lines[index][3:].strip()}" for index in headings]
    block = [TOC_START, "", TOC_TITLE, "", *items, "", TOC_END]
    spacer = [""] if first and lines[first - 1].strip() else []
    return [*lines[:first], *spacer, *block, "", *lines[first:]]
