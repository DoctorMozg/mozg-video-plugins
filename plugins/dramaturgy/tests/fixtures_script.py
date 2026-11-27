"""Fixtures for Fountain elements and scripts, and the text that mixes their borders."""

from __future__ import annotations

import random
from collections.abc import Callable

import pytest
from dramakit.fountain import Element, Kind, Script

# Lines on the borders between Fountain elements, mixed at random to look for crashes.
ODD_LINES = [
    "INT. HALL - DAY",
    "EXT. PIER #2#",
    ".KITCHEN",
    "MARA",
    "MARA (V.O.)",
    "JOE ^",
    "@mara",
    "(beat)",
    "Hello there.",
    "  ",
    "",
    "",
    "\t",
    "~la la",
    "~",
    "# Act one",
    "= a synopsis",
    "===",
    "CUT TO:",
    "> THE END <",
    "> FADE OUT.",
    "!MARA",
    "[[a note]]",
    "/* a boneyard */",
    "[[open",
    "/* open",
    "Title: x",
    "Mara waits.",
    "   indented",
    "WHAT?",
]


@pytest.fixture
def make_element() -> Callable[..., Element]:
    def make(**changes: object) -> Element:
        fields: dict[str, object] = {"kind": Kind.ACTION, "text": "Mist lies on flat water."}
        return Element(**{**fields, **changes})  # type: ignore[arg-type]

    return make


@pytest.fixture
def make_script(make_element: Callable[..., Element]) -> Callable[..., Script]:
    def make(**changes: object) -> Script:
        fields: dict[str, object] = {"elements": (make_element(),)}
        return Script(**{**fields, **changes})  # type: ignore[arg-type]

    return make


@pytest.fixture
def odd_text() -> Callable[[int], str]:
    def build(seed: int) -> str:
        rng = random.Random(seed)
        return "\n".join(rng.choice(ODD_LINES) for _ in range(rng.randint(0, 25)))

    return build
