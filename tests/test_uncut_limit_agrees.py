"""The three plugins that act on the suite's limit on uncut picture hold one number."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "plugins"


def read(plugin: str, name: str) -> dict[str, object]:
    document = json.loads((ROOT / plugin / "data" / name).read_text(encoding="utf-8"))
    assert isinstance(document, dict)
    return document


def test_dramaturgy_conform_and_cut_ins_read_the_same_limit() -> None:
    families = read("dramaturgy", "families.json")
    parameters = families["parameters"]
    assert isinstance(parameters, dict)
    family_row = parameters["max_uncut_s"]
    conform = read("davinci-resolve", "pacing.json")
    cutins = read("fal-media", "cutin_limits.json")
    limits = cutins["limits"]
    assert isinstance(limits, dict)

    assert (
        family_row["default"],
        conform["max_uncut_s"],
        limits["max_uncut_s"]["value"],
    ) == (4, 4, 4)
    assert "by_family" not in family_row
