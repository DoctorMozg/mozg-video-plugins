"""The prompt of a shot that opens on a first frame: the picture shows the setting, the people and
the style, so the prompt holds the motion and nothing else.
"""

from __future__ import annotations

import pytest
from catalog_edits import with_generator
from dramakit.catalog import Catalog
from dramakit.profile_values import VideoPart
from export_docs import LIP_SYNC, Json, MakeSubject, plan_of, request
from face_view_docs import combined
from frame_docs import ON_FRAME
from last_frame_docs import H3

STYLE = "Soft dawn light and low mist"
SETTING = "Setting:"
CAST = "The fisherman: male, late 50s"
LOOK_LINE = "The fisherman: male, short grey hair under a dark wool cap, calm and weathered."
STAGING = "is on the left of the frame"
ONE_TAKE = "One continuous shot, no cuts."
# Shot s03 has a prop and a location besides the fisherman; it opens on the same frame.
S03_ON_FRAME: Json = {
    "shots[2].first_frame": "frame-1",
    "shots[2].transition": "cut",
    "shots[2].continuity_from": None,
}


def prompt_of(make_subject: MakeSubject, edits: Json, shot: str = "s02") -> str:
    return str(request(plan_of(make_subject, edits), shot)["input"]["prompt"])


def words(prompt: str) -> int:
    return len(prompt.split())


class TestWhatTheShotIsToldOnAFrame:
    def test_the_prompt_holds_the_start_the_action_the_camera_the_sound_and_the_end_in_order(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, ON_FRAME)

        parts = [
            LOOK_LINE,
            "Starting state:",
            "coils a wet rope",
            "Camera:",
            "Audio:",
            "Ending state:",
        ]
        places = [prompt.index(part) for part in parts]
        assert places == sorted(places)
        assert prompt.startswith(LOOK_LINE)

    @pytest.mark.parametrize("left_out", [STYLE, SETTING, CAST, STAGING])
    def test_the_style_the_setting_the_full_cast_and_the_staging_are_left_to_the_picture(
        self, make_subject: MakeSubject, left_out: str
    ) -> None:
        assert left_out not in prompt_of(make_subject, ON_FRAME)

    def test_a_prop_is_left_out_as_well(self, make_subject: MakeSubject) -> None:
        prompt = prompt_of(make_subject, {**ON_FRAME, **S03_ON_FRAME}, "s03")

        assert "boat" not in prompt.split("Starting state:")[0]
        assert "comes only from" not in prompt

    def test_the_prompt_is_shorter_than_the_one_the_same_shot_has_on_no_frame(
        self, make_subject: MakeSubject
    ) -> None:
        on_frame = prompt_of(make_subject, ON_FRAME)
        on_no_frame = prompt_of(make_subject, {})

        assert words(on_frame) < words(on_no_frame)

    def test_the_sound_of_a_synced_shot_is_kept(self, make_subject: MakeSubject) -> None:
        prompt = prompt_of(make_subject, combined(ON_FRAME, LIP_SYNC, H3))

        assert "the supplied audio carries the voice of the fisherman" in prompt

    def test_h3_max_gets_the_same_short_prompt(self, make_subject: MakeSubject) -> None:
        prompt = prompt_of(make_subject, {**ON_FRAME, **H3})

        assert f"cinematic. {LOOK_LINE}" in prompt
        assert STYLE not in prompt


class TestWhatAnyOtherShotIsToldIsNotChanged:
    @pytest.mark.parametrize("shot", ["s01", "s04"])
    def test_a_shot_on_no_frame_keeps_its_full_prompt(
        self, make_subject: MakeSubject, shot: str
    ) -> None:
        with_frame = prompt_of(make_subject, ON_FRAME, shot)
        without = prompt_of(make_subject, {}, shot)

        assert with_frame == without
        assert STYLE in without


class TestTheListIsTheProfiles:
    def test_a_profile_that_asks_for_the_action_alone_gives_only_the_action(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = with_generator(shipped_catalog, prompt_parts_on_frame=(VideoPart.ACTION,))

        prompt = str(
            request(plan_of(make_subject, ON_FRAME, catalog=catalog), "s02")["input"]["prompt"]
        )

        assert prompt == "A fisherman in a yellow oilskin coat coils a wet rope on the pier."
