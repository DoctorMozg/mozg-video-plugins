"""The one way the report commands print a JSON document."""

from __future__ import annotations

import json
from collections.abc import Mapping


def to_json(document: Mapping[str, object]) -> str:
    # ASCII only: names and values from fal's answers must not steer a terminal.
    return json.dumps(document, indent=2, ensure_ascii=True) + "\n"
