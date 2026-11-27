"""Series bibles for the series tests: the five contract examples, edited and written out."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest
from document_edits import Json, edited
from dramakit.series_loader import bible_of
from dramakit.series_model import Bible
from dramakit.series_write import bible_text
from fixtures_package import CONTRACTS_DIR

EXAMPLES = ("fiction", "flashback", "footage", "music", "shared-cast")
EXAMPLES_DIR = CONTRACTS_DIR / "series-bible" / "examples"

# Where a series keeps its bible, from the series folder.
BIBLE_FILE = Path("series") / "bible.json"

MakeBible = Callable[..., Json]
WriteSeries = Callable[..., Path]


def example_bible(name: str) -> Json:
    """The decoded example; every call reads it afresh, so a test may change it."""
    found: Json = json.loads((EXAMPLES_DIR / f"{name}.json").read_text(encoding="utf-8"))
    return found


def typed(document: Json) -> Bible:
    return bible_of(document, "the test bible")


@pytest.fixture
def make_bible() -> MakeBible:
    """An example bible (fiction unless `base` names another), edited by paths such as
    `{"cast[0].states[1].parent": "gone"}`.
    """

    def make(edits: Mapping[str, object] | None = None, *, base: str = "fiction") -> Json:
        return edited(example_bible(base), edits or {})

    return make


@pytest.fixture
def write_series(tmp_path: Path) -> WriteSeries:
    """Writes a bible into `series/bible.json` of a new series folder and gives the bible's path."""

    def write(document: Json, *, folder: str = "the-series") -> Path:
        path = tmp_path / folder / BIBLE_FILE
        path.parent.mkdir(parents=True)
        path.write_text(bible_text(document), encoding="utf-8")
        return path

    return write
