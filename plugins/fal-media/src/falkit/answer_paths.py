"""Places in a fal answer that hold a link to something other than a file the job made."""

from __future__ import annotations

import re

# fal's MCP server sets a resized preview of each image beside the result: shown, never output.
PREVIEW_KEYS = frozenset({"previews", "preview_url"})
_INDEX = re.compile(r"\[\d+\]")


def is_preview_path(path: str) -> bool:
    """Whether a link was found under a preview key, such as `previews[0].preview_url`."""
    if not isinstance(path, str):
        raise ValueError(f"path must be a text, got {type(path).__name__}")
    return any(_INDEX.sub("", part) in PREVIEW_KEYS for part in path.split("."))
