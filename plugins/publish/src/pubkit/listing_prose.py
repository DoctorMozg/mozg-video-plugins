"""The sentences of a listing text, without the parts that are not the writer's own prose."""

from __future__ import annotations

import re

HASHTAG = re.compile(r"#\S+")
# A chapter line of a description: a time and then the title.
CHAPTER_LINE = re.compile(r"^\s*(?:\d{1,2}:)?\d{1,2}:\d{2}\s.*$", re.MULTILINE)


def prose_of(text: str) -> str:
    """The text without hashtags and chapter lines."""
    return CHAPTER_LINE.sub("", HASHTAG.sub("", text))
