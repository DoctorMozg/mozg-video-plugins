"""Small fixes to the words of the prompts the audit found: plain ground, silence, one canvas,
printed text and grammar.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from dramakit.catalog import Catalog
from export_docs import Json, MakeSubject, adding, plan_of, request
from frame_docs import ON_FRAME

GROUND = "On a seamless, flat, empty grey backdrop."
NO_TEXT = "Its surfaces are plain, blank and unlabelled unless this brief names a printed mark."
LIGHTHOUSE_STYLE: Json = {"brief.style_line": "Hand-painted gouache, a lighthouse on a cliff."}


def prompt_of(make_subject: MakeSubject, edits: Json, request_id: str, **more: object) -> str:
    sent = request(plan_of(make_subject, edits, **more), request_id)  # type: ignore[arg-type]
    return str(sent["input"]["prompt"])


class TestPlainGround:
    def test_a_character_plate_says_the_ground_is_flat_and_empty(
        self, make_subject: MakeSubject
    ) -> None:
        assert GROUND in prompt_of(make_subject, LIGHTHOUSE_STYLE, "fisherman-ref")

    def test_a_place_plate_does_not(self, make_subject: MakeSubject) -> None:
        assert GROUND not in prompt_of(make_subject, LIGHTHOUSE_STYLE, "harbour-plate")

    def test_a_first_frame_does_not(self, make_subject: MakeSubject) -> None:
        assert GROUND not in prompt_of(make_subject, {**ON_FRAME, **LIGHTHOUSE_STYLE}, "frame-1")

    def test_a_family_with_no_word_table_still_keeps_the_scenery_of_the_style_out(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        bare = replace(shipped_catalog, families=replace(shipped_catalog.families, style=None))

        prompt = prompt_of(make_subject, LIGHTHOUSE_STYLE, "fisherman-ref", catalog=bare)

        assert GROUND in prompt
        assert "the picture holds no place." in prompt


class TestSilence:
    def test_an_ambience_take_asks_for_no_speech(self, make_subject: MakeSubject) -> None:
        prompt = prompt_of(make_subject, {}, "s01")

        assert (
            "Audio: the natural ambience of the setting, no music; "
            "nobody speaks and every mouth stays closed." in prompt
        )

    def test_a_take_of_an_event_sound_asks_for_no_speech(self, make_subject: MakeSubject) -> None:
        edits = {"shots[1].audio_content": "sync_sfx"}

        prompt = prompt_of(make_subject, edits, "s02")

        assert (
            "in sync with the picture, no music; "
            "nobody speaks and every mouth stays closed." in prompt
        )

    def test_a_lip_sync_take_does_not(self, make_subject: MakeSubject) -> None:
        from export_docs import LIP_SYNC

        prompt = prompt_of(make_subject, LIP_SYNC, "s02")

        assert "nobody speaks" not in prompt


class TestOneCanvas:
    def test_a_reference_plate_of_a_portrait_film_is_drawn_landscape(
        self, make_subject: MakeSubject
    ) -> None:
        sent = request(plan_of(make_subject, {}), "fisherman-ref")

        assert sent["input"]["aspect_ratio"] == "16:9"

    def test_a_place_plate_too(self, make_subject: MakeSubject) -> None:
        assert (
            request(plan_of(make_subject, {}), "harbour-plate")["input"]["aspect_ratio"] == "16:9"
        )

    def test_a_first_frame_keeps_the_aspect_of_the_film(self, make_subject: MakeSubject) -> None:
        sent = request(plan_of(make_subject, ON_FRAME), "frame-1")

        assert sent["input"]["aspect_ratio"] == "9:16"

    def test_a_first_frame_that_starts_from_pictures_asks_for_one_canvas(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, ON_FRAME, "frame-1")

        assert "One single picture on one canvas" in prompt

    def test_a_landscape_film_asks_for_no_such_thing(self, make_subject: MakeSubject) -> None:
        edits = {**ON_FRAME, "brief.aspect_ratio": "16:9"}

        sent = request(plan_of(make_subject, edits), "frame-1")

        assert sent["input"]["aspect_ratio"] == "16:9"
        assert "One single picture" not in sent["input"]["prompt"]


class TestPrintedText:
    def test_a_plate_that_keeps_what_its_picture_shows_asks_for_no_readable_text(
        self, make_subject: MakeSubject
    ) -> None:
        assert NO_TEXT in prompt_of(make_subject, {}, "fisherman-ref")

    def test_a_first_frame_composed_from_pictures_asks_the_same(
        self, make_subject: MakeSubject
    ) -> None:
        assert NO_TEXT in prompt_of(make_subject, ON_FRAME, "frame-1")


class TestGrammar:
    def test_a_prop_named_with_a_possessive_has_no_article(self, make_subject: MakeSubject) -> None:
        edits = {
            **adding(
                "props", {"id": "card", "name": "his card", "size_cm": 9, "size_axis": "width"}
            ),
            "shots[2].props": ["card"],
        }

        prompt = prompt_of(make_subject, edits, "s03")

        assert "His card is about 9 cm wide" in prompt
        assert "The his" not in prompt
        assert "the his" not in prompt

    @pytest.mark.parametrize(
        ("name", "reads"),
        [("The dancers", "the dancers' knee"), ("Mara", "Mara's knee")],
    )
    def test_a_plural_name_takes_an_apostrophe_alone(
        self, make_subject: MakeSubject, name: str, reads: str
    ) -> None:
        edits = {
            **adding("props", {"id": "tag", "name": "Tag", "size_cm": 40, "size_axis": "height"}),
            "characters[0].name": name,
            "characters[0].height_cm": 160,
            "shots[2].props": ["tag"],
        }

        assert reads in prompt_of(make_subject, edits, "s03")
