"""A take that opens on the end of the take before it (first_frame_source take_end): the frame is
cut from that take at the out point of its window, as an `@frame:` input it waits for.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from catalog_edits import with_generator
from dramakit.catalog import Catalog
from export_docs import Json, MakeSubject, plan_of, problems_at, request
from frame_docs import LAST_FRAME_ASSET

IMAGE_TO_VIDEO = "bytedance/seedance-2.5/image-to-video"
# Shot s04 of harbour-morning cuts from s03 inside scene sc2 and opens where s03 ended.
S04_ON_S03: Json = {"shots[3].first_frame_source": "take_end"}
# s03 opens scene sc2, cut from s02 rather than continuing it, and opens on the end of a take.
S03_ON_A_TAKE: Json = {
    "shots[2].transition": "cut",
    "shots[2].continuity_from": None,
    "shots[2].first_frame_source": "take_end",
}
# s01 asks for an 8 s take and plays its first 4 s; s02 plays the rest of that take.
TWO_WINDOWS: Json = {
    "shots[0].take_s": 8,
    "shots[1].take_from": "s01",
    "shots[1].in_s": 4,
    "shots[1].out_s": 8,
}


@pytest.fixture
def without_frame_field(shipped_catalog: Catalog) -> Catalog:
    """The shipped data with a generator whose request has no first frame field."""
    generator = next(
        each for each in shipped_catalog.profiles.generators if each.name == "seedance-2.5"
    )
    return with_generator(
        shipped_catalog, request=replace(generator.request, first_frame=None, last_frame=None)
    )


def take(make_subject: MakeSubject, edits: Json, shot_id: str = "s04") -> Json:
    return request(plan_of(make_subject, edits), shot_id)


class TestTheFrameATakeOpensOn:
    def test_the_take_opens_on_the_out_point_of_the_take_before_it_in_its_scene(
        self, make_subject: MakeSubject
    ) -> None:
        found = take(make_subject, S04_ON_S03)

        assert (found["endpoint"], found["input"]["image_url"], found["depends_on"]) == (
            IMAGE_TO_VIDEO,
            "@frame:s03:4",
            ["s03"],
        )

    def test_the_frame_stands_in_for_every_plate_and_the_prompt_tells_only_the_motion(
        self, make_subject: MakeSubject
    ) -> None:
        found = take(make_subject, S04_ON_S03)

        assert "image_urls" not in found["input"]
        assert found["context"]["on_frame"] is True
        assert "Setting:" not in found["input"]["prompt"]

    def test_continuity_from_names_the_take_to_open_on(self, make_subject: MakeSubject) -> None:
        found = take(make_subject, {**S04_ON_S03, "shots[3].continuity_from": "s01"})

        assert (found["input"]["image_url"], found["depends_on"]) == ("@frame:s01:5", ["s01"])

    def test_a_reuse_gives_the_frame_of_the_take_it_plays_at_the_end_of_its_window(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **TWO_WINDOWS,
            "shots[2].transition": "cut",
            "shots[2].continuity_from": "s02",
            "shots[2].first_frame_source": "take_end",
        }

        found = take(make_subject, edits, "s03")

        assert (found["input"]["image_url"], found["depends_on"]) == ("@frame:s01:8", ["s01"])

    def test_an_asset_named_in_first_frame_wins(self, make_subject: MakeSubject) -> None:
        edits = {
            **S04_ON_S03,
            "assets": lambda old: [*old, {**LAST_FRAME_ASSET, "kind": "first frame"}],
            "shots[3].first_frame": "frame-2",
        }

        assert take(make_subject, edits)["input"]["image_url"] == "@ref:frame-2"

    def test_a_take_on_the_end_of_a_take_may_end_on_a_last_frame(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **S04_ON_S03,
            "assets": lambda old: [*old, {**LAST_FRAME_ASSET, "depends_on": ["harbour-plate"]}],
            "shots[3].last_frame": "frame-2",
        }

        found = take(make_subject, edits)

        assert (found["input"]["image_url"], found["input"]["end_image_url"]) == (
            "@frame:s03:4",
            "@ref:frame-2",
        )
        assert found["depends_on"] == ["s03", "frame-2"]


class TestATakeEndThatCannotBeHad:
    def test_the_first_shot_of_a_scene_has_no_take_before_it(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, S03_ON_A_TAKE)

        assert problems_at(plan, "shots[2]") == [
            "shots[2].first_frame_source: no generated shot plays before it in scene 'sc2', "
            "and continuity_from names none"
        ]

    def test_a_shot_that_plays_later_has_no_take_made_yet(self, make_subject: MakeSubject) -> None:
        plan = plan_of(make_subject, {**S03_ON_A_TAKE, "shots[2].continuity_from": "s04"})

        assert problems_at(plan, "shots[2]") == [
            "shots[2].continuity_from: s04 has no take made before this shot to open on"
        ]

    def test_a_title_shot_has_no_take(self, make_subject: MakeSubject) -> None:
        plan = plan_of(make_subject, {**S04_ON_S03, "shots[2].origin": "title"})

        assert problems_at(plan, "shots[3]") == [
            "shots[3].first_frame_source: no generated shot plays before it in scene 'sc2', "
            "and continuity_from names none"
        ]

    def test_a_generator_with_no_first_frame_field_is_a_problem_at_the_field(
        self, make_subject: MakeSubject, without_frame_field: Catalog
    ) -> None:
        plan = plan_of(make_subject, S04_ON_S03, catalog=without_frame_field)

        assert problems_at(plan, "shots[3]") == [
            "shots[3].first_frame_source: seedance-2.5 takes no first frame in a request"
        ]
