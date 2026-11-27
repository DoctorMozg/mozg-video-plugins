"""The editing cuts that a shot names in its own words, which SHT-018 and the video prompt read."""

from __future__ import annotations

import re

# Editing cuts named in words, the way the vendor guide of seedance-2.5 asks for them, and a cut
# placed on a second of the shot ("Cut at 4 s", "cut at 0:04").
_CUT = re.compile(
    r"\b(?:cuts?|cutting)\s+(?:to|between|away\s+to|back\s+to)\b"
    r"|\b(?:smash|match|jump|cross)[ -]cuts?\b|\bcross-?cutting\b|\bintercut(?:s|ting)?\b"
    r"|\b(?:cuts?|cutting)\s+at\s+(?:\d+(?:[.,]\d+)?\s*(?:s|secs?|seconds?)\b|\d{1,2}:\d{2}\b)",
    re.IGNORECASE,
)


def first_cut(*texts: str | None) -> str | None:
    """The first cut that any of the texts names, as it is written; none when no text names one."""
    for text in texts:
        found = None if text is None else _CUT.search(text)
        if found is not None:
            return found.group(0)
    return None
