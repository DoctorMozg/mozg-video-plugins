"""The upload-listing contract: the text a film is uploaded with, for each target it was cut for."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

CONTRACT_DIR = Path(__file__).resolve().parents[1] / "contracts" / "upload-listing"
Doc = dict[str, Any]


@pytest.fixture(scope="module")
def schema() -> Doc:
    loaded: Doc = json.loads((CONTRACT_DIR / "schema.json").read_text(encoding="utf-8"))
    return loaded


@pytest.fixture
def listing(schema: Doc) -> Doc:
    return {
        "contract_version": schema["properties"]["contract_version"]["const"],
        "listing_id": "demo-listing",
        "package_id": "demo",
        "language": "en",
        "targets": {
            "youtube_video": {
                "titles": ["A quiet morning at the harbour"],
                "description": "A fisherman leaves a harbour.\n\n00:00 The pier\n00:30 The boat",
                "chapters": [{"at_s": 0, "title": "The pier"}, {"at_s": 30, "title": "The boat"}],
                "hashtags": ["#harbour", "#morning", "#shortfilm"],
                "tags": ["harbour", "short film"],
                "default_language": "en",
                "ai_use": True,
            },
            "youtube_short": {
                "title": "A quiet morning at the harbour",
                "description": "Full film on the channel.",
                "hashtags": ["#harbour", "#morning", "#shortfilm"],
                "related_video": "A quiet morning at the harbour",
                "ai_use": True,
            },
            "instagram_reel": {
                "caption": "Mist, rope, a blue boat.",
                "hashtags": ["#harbour"],
                "ai_info": True,
            },
            "tiktok": {
                "caption": "Mist, rope, a blue boat.",
                "hashtags": ["#harbour", "#morning", "#shortfilm"],
                "is_aigc": True,
            },
        },
        "sources": [{"claim": "A fisherman leaves the harbour.", "refs": ["b2", "f2"]}],
        "keywords": [{"term": "harbour", "origin": "user"}],
        "rejected": [
            {
                "target": "youtube_video",
                "field": "titles",
                "text": "You will not believe this harbour",
                "reason": "promises more than the script holds",
            }
        ],
    }


def problems(schema: Doc, document: Doc) -> list[str]:
    errors = Draft202012Validator(schema).iter_errors(document)
    return sorted(
        f"{'/'.join(map(str, e.absolute_path)) or '<root>'}:{e.validator}" for e in errors
    )


def edited(listing: Doc, path: str, value: object) -> Doc:
    """A copy of the listing with the member at a slash path set; None removes it."""
    found = copy.deepcopy(listing)
    *steps, last = path.split("/")
    node: Any = found
    for step in steps:
        node = node[int(step)] if isinstance(node, list) else node[step]
    if value is None:
        del node[last]
    elif isinstance(node, list):
        node[int(last)] = value
    else:
        node[last] = value
    return found


class TestShape:
    def test_a_whole_listing_fits(self, schema: Doc, listing: Doc) -> None:
        assert problems(schema, listing) == []

    def test_a_listing_for_one_target_fits(self, schema: Doc, listing: Doc) -> None:
        only_tiktok = {**listing, "targets": {"tiktok": listing["targets"]["tiktok"]}}

        assert problems(schema, only_tiktok) == []

    def test_a_listing_without_a_target_is_refused(self, schema: Doc, listing: Doc) -> None:
        assert problems(schema, {**listing, "targets": {}}) == ["targets:minProperties"]

    def test_the_version_is_pinned(self, schema: Doc, listing: Doc) -> None:
        assert problems(schema, edited(listing, "contract_version", "9.9.9")) == [
            "contract_version:const"
        ]

    @pytest.mark.parametrize("member", ["listing_id", "package_id", "language", "targets"])
    def test_the_members_every_listing_needs(self, schema: Doc, listing: Doc, member: str) -> None:
        assert problems(schema, edited(listing, member, None)) == ["<root>:required"]

    def test_an_unknown_target_is_refused(self, schema: Doc, listing: Doc) -> None:
        wrong = edited(listing, "targets/vimeo", {"caption": "x"})

        assert problems(schema, wrong) == ["targets:additionalProperties"]

    def test_the_language_is_a_short_code(self, schema: Doc, listing: Doc) -> None:
        assert problems(schema, edited(listing, "language", "Russian")) == ["language:pattern"]


class TestYoutube:
    def test_titles_are_a_list_of_text(self, schema: Doc, listing: Doc) -> None:
        three = edited(listing, "targets/youtube_video/titles", ["a", "b", "c"])
        wrong = edited(listing, "targets/youtube_video/titles", "a")

        assert problems(schema, three) == []
        assert problems(schema, wrong) == ["targets/youtube_video/titles:type"]

    def test_a_video_has_a_title(self, schema: Doc, listing: Doc) -> None:
        assert problems(schema, edited(listing, "targets/youtube_video/titles", [])) == [
            "targets/youtube_video/titles:minItems"
        ]

    def test_a_chapter_starts_at_zero_or_later(self, schema: Doc, listing: Doc) -> None:
        wrong = edited(listing, "targets/youtube_video/chapters/1/at_s", -1)

        assert problems(schema, wrong) == ["targets/youtube_video/chapters/1/at_s:minimum"]

    def test_a_short_carries_no_chapters(self, schema: Doc, listing: Doc) -> None:
        wrong = edited(listing, "targets/youtube_short/chapters", [{"at_s": 0, "title": "x"}])

        assert problems(schema, wrong) == ["targets/youtube_short:additionalProperties"]

    def test_a_short_without_a_long_video_has_no_related_video(
        self, schema: Doc, listing: Doc
    ) -> None:
        assert problems(schema, edited(listing, "targets/youtube_short/related_video", None)) == []

    @pytest.mark.parametrize("target", ["youtube_video", "youtube_short"])
    def test_the_ai_toggle_is_a_flag_and_is_always_stated(
        self, schema: Doc, listing: Doc, target: str
    ) -> None:
        assert problems(schema, edited(listing, f"targets/{target}/ai_use", "yes")) == [
            f"targets/{target}/ai_use:type"
        ]
        assert problems(schema, edited(listing, f"targets/{target}/ai_use", None)) == [
            f"targets/{target}:required"
        ]


class TestReelsAndTiktok:
    @pytest.mark.parametrize(
        ("target", "toggle"), [("instagram_reel", "ai_info"), ("tiktok", "is_aigc")]
    )
    def test_the_toggle_is_a_flag_and_is_always_stated(
        self, schema: Doc, listing: Doc, target: str, toggle: str
    ) -> None:
        assert problems(schema, edited(listing, f"targets/{target}/{toggle}", 1)) == [
            f"targets/{target}/{toggle}:type"
        ]
        assert problems(schema, edited(listing, f"targets/{target}/{toggle}", None)) == [
            f"targets/{target}:required"
        ]

    def test_a_caption_is_not_empty(self, schema: Doc, listing: Doc) -> None:
        assert problems(schema, edited(listing, "targets/tiktok/caption", "")) == [
            "targets/tiktok/caption:minLength"
        ]


class TestProvenance:
    def test_a_claim_names_at_least_one_source(self, schema: Doc, listing: Doc) -> None:
        assert problems(schema, edited(listing, "sources/0/refs", [])) == [
            "sources/0/refs:minItems"
        ]

    def test_a_keyword_says_where_it_came_from(self, schema: Doc, listing: Doc) -> None:
        assert problems(schema, edited(listing, "keywords/0/origin", "autocomplete")) == [
            "keywords/0/origin:enum"
        ]

    def test_a_rejected_text_says_why(self, schema: Doc, listing: Doc) -> None:
        assert problems(schema, edited(listing, "rejected/0/reason", None)) == [
            "rejected/0:required"
        ]


class TestSeriesAndCategories:
    def test_a_series_with_and_without_a_count_fits(self, schema: Doc, listing: Doc) -> None:
        named = {**listing, "series": {"title": "Harbour Days", "episode": 7}}
        counted = {**listing, "series": {"title": "Harbour Days", "episode": 7, "episodes": 10}}

        assert problems(schema, named) == []
        assert problems(schema, counted) == []

    @pytest.mark.parametrize(("member", "value"), [("episode", 0), ("episodes", 0), ("title", "")])
    def test_a_series_member_out_of_range_is_refused(
        self, schema: Doc, listing: Doc, member: str, value: object
    ) -> None:
        series = {"title": "Harbour Days", "episode": 7, "episodes": 10, member: value}

        assert len(problems(schema, {**listing, "series": series})) == 1

    def test_a_series_needs_a_title_and_an_episode(self, schema: Doc, listing: Doc) -> None:
        assert problems(schema, {**listing, "series": {"episode": 7}}) == ["series:required"]

    def test_a_short_may_carry_tags(self, schema: Doc, listing: Doc) -> None:
        tagged = edited(listing, "targets/youtube_short/tags", ["harbour", "morning"])
        wrong = edited(listing, "targets/youtube_short/tags", "harbour")

        assert problems(schema, tagged) == []
        assert problems(schema, wrong) == ["targets/youtube_short/tags:type"]

    @pytest.mark.parametrize("target", ["youtube_video", "youtube_short"])
    def test_a_category_id_is_a_number_of_up_to_three_figures(
        self, schema: Doc, listing: Doc, target: str
    ) -> None:
        place = f"targets/{target}/category_id"

        assert problems(schema, edited(listing, place, "22")) == []
        assert problems(schema, edited(listing, place, "Music")) == [f"{place}:pattern"]
        assert problems(schema, edited(listing, place, "1234")) == [f"{place}:pattern"]
