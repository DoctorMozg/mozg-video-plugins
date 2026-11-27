"""A package with nothing in it, for the checks whose subject may be missing from a package."""

from __future__ import annotations

# Every list of records a check may judge; with these empty only the brief and the script remain.
RECORD_LISTS = (
    "script.beats",
    "characters",
    "locations",
    "props",
    "assets",
    "footage",
    "scenes",
    "shots",
    "narration",
    "audio_cues",
    "overlays",
    "tail.findings",
)

BARE: dict[str, object] = {path: [] for path in RECORD_LISTS}

# Nobody speaks in it and it holds no camera word: as little script as a package can have.
SILENT_SCRIPT = "Title: Bare\n\nINT. ROOM - DAY\n\nA door.\n"
