"""Episodes for the canon checks: the harbour example as an episode of the fiction series, whose
bible holds the harbour's fisherman and the harbour brief's style and format."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path

import pytest
from document_edits import Json, edited
from dramakit.package import SeriesLink
from dramakit.series_canon import CanonIndex
from dramakit.series_subject import CanonFacts
from dramakit.series_write import bible_text
from dramakit.subject import Subject
from fixtures_package import MakeSubject
from series_docs import example_bible, typed

MakeEpisode = Callable[..., Subject]

# The harbour's fisherman as the bible keeps him: alive from day 1, dead from day 2, order 1.
FISHERMAN: Json = {
    "id": "fisherman",
    "name": "The fisherman",
    "identity_anchors": {
        "sex": "male",
        "age_range": "late 50s",
        "hair": "short grey hair under a dark wool cap",
        "outfit": "yellow oilskin coat, dark trousers, rubber boots",
        "base_expression": "calm and weathered",
    },
    "height_cm": 178,
    "states": [{"id": "base", "from_story_time": {"day": 1}, "reason": "As designed."}],
    "status": [
        {"status": "active", "from_story_time": {"day": 1}},
        {
            "status": "dead",
            "from_story_time": {"day": 2, "order": 1},
            "episode": 2,
            "fact": "fisherman-dies",
        },
    ],
}
FISHERMAN_DIES: Json = {
    "id": "fisherman-dies",
    "subject": "The fisherman",
    "subject_id": "fisherman",
    "kind": "alive",
    "value": "The fisherman drowns in the storm.",
    "story_time": {"day": 2, "order": 1},
    "source": "episode",
    "episode": 2,
}
# The harbour brief's style and format, so that the brief keeps the bible's as written.
HARBOUR_SERIES: dict[str, object] = {
    "style": {
        "style_line": (
            "Soft dawn light and low mist, muted blues with one yellow accent, photographed like "
            "a calm documentary."
        ),
        "palette": "colour",
    },
    "format": {
        "runtime_band": {"min_s": 10, "max_s": 20},
        "family": "social",
        "structure_template": "one-act@1",
        "platform": "instagram_reels",
        "aspect_ratio": "9:16",
        "resolution": "720p",
    },
}


def harbour_bible(edits: Mapping[str, object] | None = None) -> Json:
    """The fiction bible with the fisherman, his death and the harbour's style and format, then
    `edits` by path."""
    joined = edited(
        example_bible("fiction"),
        {
            "cast": lambda cast: [*cast, FISHERMAN],
            "facts": lambda facts: [*facts, FISHERMAN_DIES],
            **HARBOUR_SERIES,
        },
    )
    return edited(joined, edits or {})


def moment(day: int, order: int = 0) -> Json:
    return {"day": day} if order == 0 else {"day": day, "order": order}


def canon_of(document: Json, link: SeriesLink) -> CanonFacts:
    sha = hashlib.sha256(bible_text(document).encode()).hexdigest()
    return CanonFacts(link, Path("series/bible.json"), sha, CanonIndex(typed(document)))


@pytest.fixture
def make_episode(make_subject: MakeSubject) -> MakeEpisode:
    """The harbour example (package `edits` by path) as episode 3 of the fiction series, from
    `start` to `end` (each a day and an order), its canon read from `harbour_bible(bible)`."""

    def make(
        edits: Mapping[str, object] | None = None,
        *,
        bible: Mapping[str, object] | None = None,
        start: tuple[int, int] = (3, 0),
        end: tuple[int, int] | None = None,
        script: str | None = None,
    ) -> Subject:
        document = harbour_bible(bible)
        sha = hashlib.sha256(bible_text(document).encode()).hexdigest()
        series = {
            "series_id": "last-ferry",
            "episode": 3,
            "bible": "../series/bible.json",
            "story_time": {"start": moment(*start), "end": moment(*(end or start))},
            "bible_sha": sha,
        }
        subject = make_subject({"brief.series": series, **(edits or {})}, script=script)
        link = subject.brief.series
        assert link is not None
        return replace(subject, canon=canon_of(document, link))

    return make
