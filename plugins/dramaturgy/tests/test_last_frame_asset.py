"""A last frame is a picture of a moment like a first frame: no plate of a subject, drawn composed,
kept in the frames folder, and used by the shot that ends on it.
"""

from __future__ import annotations

import pytest
from dramakit.package_assets import asset_subjects
from dramakit.page_shots import refs_of
from dramakit.reference_media import reference_sources
from dramakit.vocab_face_source import face_sources
from dramakit.vocab_states import passing_states
from export_docs import EMPTY_PLACE, EVEN_LIGHT, Json, MakeSubject, plan_of, request
from face_source_docs import FACE_SOURCE
from face_view_docs import combined
from frame_docs import LAST_FRAME_ASSET, ON_BOTH_FRAMES, ON_FRAME, WITH_FRAME
from issue_docs import one, paths

# A last frame that names a subject, which no frame should: the checks must not count it as a plate.
FISHERMAN_FRAME: Json = {**LAST_FRAME_ASSET, "subject_id": "fisherman"}
HARBOUR_FRAME: Json = {**LAST_FRAME_ASSET, "subject_id": "harbour"}


def with_last_frame(record: Json, *, ends_on_it: bool = True) -> Json:
    """Shot s02 opens on the first frame and, unless told otherwise, ends on the given record."""
    edits = combined(ON_FRAME, {"assets": lambda old: [*old, {**record}]})
    return {**edits, "shots[1].last_frame": record["id"]} if ends_on_it else edits


class TestALastFrameIsNoPlate:
    def test_it_is_no_reference_of_the_shots_that_show_the_subject_it_names(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, with_last_frame(FISHERMAN_FRAME))

        assert request(plan, "s03")["input"]["image_urls"] == [
            "@ref:harbour-plate",
            "@ref:fisherman-ref",
        ]

    def test_it_does_not_make_the_shot_send_the_plate_of_its_subject(
        self, make_subject: MakeSubject
    ) -> None:
        only_the_frame = {
            "assets": lambda old: [old[0], {**FISHERMAN_FRAME, "depends_on": []}],
        }
        subject = make_subject(only_the_frame)
        shot = subject.package.shot("s02")
        assert shot is not None

        assert reference_sources(subject.package, shot, subject.generator) == [
            "the plate of harbour"
        ]

    def test_it_is_no_face_reference_of_the_character(self, make_subject: MakeSubject) -> None:
        frames_only = {
            "assets": lambda old: [
                old[0],
                old[1] | {"subject_id": None},
                *old[2:],
                {**FISHERMAN_FRAME},
            ]
        }
        subject = make_subject(combined(FACE_SOURCE, frames_only))

        assert face_sources(subject.package) == []

    def test_its_brief_holds_the_moment_and_is_not_read_for_states(
        self, make_subject: MakeSubject
    ) -> None:
        brief = "The fisherman on the same pier, holding a wet rope: male, late 50s."
        edits = with_last_frame({**LAST_FRAME_ASSET, "brief": brief})

        assert passing_states(make_subject(edits)) == []


class TestHowALastFrameIsDrawn:
    def test_it_is_not_lit_like_a_plate_even_when_it_names_a_subject(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = request(plan_of(make_subject, with_last_frame(FISHERMAN_FRAME)), "frame-2")[
            "input"
        ]["prompt"]

        assert EVEN_LIGHT not in prompt

    def test_it_is_not_held_empty_when_it_names_a_place(self, make_subject: MakeSubject) -> None:
        prompt = request(plan_of(make_subject, with_last_frame(HARBOUR_FRAME)), "frame-2")["input"][
            "prompt"
        ]

        assert EMPTY_PLACE not in prompt

    def test_it_goes_to_the_frames_folder_beside_the_first_frame(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, ON_BOTH_FRAMES)

        folders = {each: request(plan, each)["out"] for each in ("frame-1", "frame-2")}
        assert folders == {"frame-1": "media/frames", "frame-2": "media/frames"}
        assert request(plan, "fisherman-ref")["out"] == "media/plates"


class TestAGeneratedLastFrameReachesAShot:
    def test_a_last_frame_that_a_shot_ends_on_needs_no_subject(
        self, make_subject: MakeSubject
    ) -> None:
        assert asset_subjects(make_subject(ON_BOTH_FRAMES)) == []

    def test_a_last_frame_that_no_shot_ends_on_is_paid_for_and_never_used(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(
            asset_subjects(make_subject(with_last_frame(LAST_FRAME_ASSET, ends_on_it=False)))
        )

        assert (issue.path, issue.message, issue.quote, issue.suggested_fix) == (
            "assets[3]",
            "The last frame 'frame-2' is to be generated and no shot ends on it, so its picture "
            "is paid for and never used.",
            "assets[3] has kind 'last frame' and no shots[].last_frame names 'frame-2'",
            "Name the frame in last_frame of the shot it closes, or take the asset out.",
        )

    def test_a_frame_that_a_shot_ends_on_is_used_even_when_none_opens_on_it(
        self, make_subject: MakeSubject
    ) -> None:
        # The first frame of the shot that follows may close the shot before it.
        edits = {**WITH_FRAME, "shots[0].last_frame": "frame-1"}

        assert asset_subjects(make_subject(edits)) == []

    @pytest.mark.parametrize("kind", ["Last Frame", " last   frame"])
    def test_the_kind_is_found_whatever_the_case_and_spacing(
        self, make_subject: MakeSubject, kind: str
    ) -> None:
        edits = with_last_frame({**LAST_FRAME_ASSET, "kind": kind}, ends_on_it=False)

        assert paths(asset_subjects(make_subject(edits))) == ["assets[3]"]


class TestTheReviewPageListsTheFrames:
    def test_a_shot_is_made_from_the_picture_it_ends_on(self, make_subject: MakeSubject) -> None:
        package = make_subject(ON_BOTH_FRAMES).package
        shot = package.shot("s02")
        assert shot is not None

        assert refs_of(package, shot) == ("harbour-plate", "fisherman-ref", "frame-1", "frame-2")

    def test_a_shot_that_ends_on_a_frame_of_a_subject_it_shows_lists_it_once(
        self, make_subject: MakeSubject
    ) -> None:
        package = make_subject(with_last_frame(FISHERMAN_FRAME)).package
        shot = package.shot("s02")
        assert shot is not None

        assert refs_of(package, shot).count("frame-2") == 1
