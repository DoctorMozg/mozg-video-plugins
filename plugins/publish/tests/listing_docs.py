"""Fixtures for the upload listing: the example, a whole listing with a long video, typed reads."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path

import pytest
from document_edits import Json, edited
from fixtures_package import SuiteExample
from pubkit.listing_loader import listing_of, read_listing
from pubkit.listing_model import Listing

MakeListingDocument = Callable[..., Json]
MakeListing = Callable[..., Listing]
WriteListing = Callable[..., Path]

LONG_VIDEO: Json = {
    "titles": ["A fisherman leaves a misty harbour: the full film"],
    "description": (
        "A fisherman coils his rope on the pier, steps into a small blue boat and leaves "
        "the harbour through the mist.\n\n00:00 The pier at dawn\n00:12 The boat leaves\n"
        "00:24 Open water\n\n#harbour #morning #shortfilm"
    ),
    "chapters": [
        {"at_s": 0, "title": "The pier at dawn"},
        {"at_s": 12, "title": "The boat leaves"},
        {"at_s": 24, "title": "Open water"},
    ],
    "hashtags": ["#harbour", "#morning", "#shortfilm"],
    "tags": ["harbour", "short film"],
    "default_language": "en",
    "ai_use": True,
}


@pytest.fixture
def make_listing_document(suite_example: SuiteExample) -> MakeListingDocument:
    """The harbour listing, or with `whole=True` also a YouTube video; edits are paths such as
    `{"targets.tiktok.caption": "x"}`.
    """

    def make(edits: Mapping[str, object] | None = None, *, whole: bool = False) -> Json:
        document = suite_example("upload-listing", "harbour-morning")
        if whole:
            document["targets"] = {"youtube_video": LONG_VIDEO, **document["targets"]}
            document["targets"]["youtube_short"]["related_video"] = LONG_VIDEO["titles"][0]
        return edited(document, edits or {})

    return make


@pytest.fixture
def make_listing(make_listing_document: MakeListingDocument) -> MakeListing:
    def make(edits: Mapping[str, object] | None = None, *, whole: bool = False) -> Listing:
        return listing_of(make_listing_document(edits, whole=whole), "the test listing")

    return make


@pytest.fixture
def write_listing(make_listing_document: MakeListingDocument, tmp_path: Path) -> WriteListing:
    import json

    def write(edits: Mapping[str, object] | None = None, *, whole: bool = False) -> Path:
        path = tmp_path / "listing.json"
        path.write_text(
            json.dumps(make_listing_document(edits, whole=whole), ensure_ascii=False),
            encoding="utf-8",
        )
        return path

    return write


def read_back(path: Path) -> Listing:
    return read_listing(path)
