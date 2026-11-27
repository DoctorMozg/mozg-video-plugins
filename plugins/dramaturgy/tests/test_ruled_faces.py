"""A staged character whose face the package keeps out of the picture, by the frame or by shadow:
no framing, no light and no view is asked for that face, and the checks of the face leave it be.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import ClassVar

import pytest
from dramakit.export_opening import opening_of
from dramakit.face_views import face_views_in, preferred_views, shows_face
from dramakit.package import Package, StagedSubject
from dramakit.package_terms import Face, Facing, Screen, Turn
from export_docs import MARA, MakeSubject, adding, plan_of, request
from face_source_docs import FACE_SOURCE, NO_SOURCE, framed, lip_synced, on_frame_with
from face_view_docs import combined, face_view, turned, with_views
from frame_docs import ON_FRAME
from issue_docs import one, skipped
from vocab_docs import found

MakePackage = Callable[..., Package]

FACE = "shots[1].staging.subjects[0].face"
MARA_STAGED = {"id": "mara", "screen": "right", "facing": "left"}
BOTH_STAGED = {
    **adding("characters", MARA),
    "shots[1].staging.subjects": lambda old: [{**MARA_STAGED}, *old],
}
IDENTITY = "The fisherman: male, late 50s"
FRAMING = "Frame the picture"
LIGHT = "features read"


def staged(
    face: Face | None, facing: Facing = Facing.CAMERA, turn: Turn | None = None
) -> StagedSubject:
    return StagedSubject(id="fisherman", screen=Screen.LEFT, facing=facing, turn=turn, face=face)


def prompt_of(make_subject: MakeSubject, edits: dict[str, object]) -> str:
    prompt = request(plan_of(make_subject, edits), "frame-1")["input"]["prompt"]
    assert isinstance(prompt, str)
    return prompt


class TestWhetherTheFaceIsShown:
    @pytest.mark.parametrize("face", list(Face))
    @pytest.mark.parametrize("facing", [Facing.CAMERA, Facing.LEFT, Facing.RIGHT, Facing.AWAY])
    def test_a_face_the_package_rules_is_never_shown_whichever_way_it_is_turned(
        self, face: Face, facing: Facing
    ) -> None:
        assert shows_face(staged(face, facing)) is False

    def test_a_face_with_no_ruling_is_shown_as_before(self) -> None:
        assert shows_face(staged(None)) is True

    @pytest.mark.parametrize("face", list(Face))
    @pytest.mark.parametrize("facing", [Facing.CAMERA, Facing.RIGHT])
    def test_a_face_the_package_rules_has_no_view_to_fit(self, face: Face, facing: Facing) -> None:
        assert preferred_views(staged(face, facing)) == ()

    def test_a_ruling_leaves_the_turn_as_it_was(self) -> None:
        assert staged(Face.HIDDEN, Facing.RIGHT, Turn.PROFILE).turned is Turn.PROFILE


class TestThePeopleOfTheOpening:
    @pytest.mark.parametrize("face", [face.value for face in Face])
    def test_the_person_is_in_the_picture_with_their_anchors_and_no_face(
        self, make_package: MakePackage, face: str
    ) -> None:
        package = make_package({FACE: face})
        shot = package.shot("s02")
        assert shot is not None

        [person] = opening_of(package, shot).people

        assert (person.name, person.shows_face) == ("The fisherman", False)
        assert person.identity[0].startswith(IDENTITY)

    def test_the_faces_of_a_shot_are_those_that_are_not_ruled_out(
        self, make_package: MakePackage
    ) -> None:
        package = make_package({**BOTH_STAGED, FACE.replace("[0]", "[1]"): "hidden"})
        shot = package.shot("s02")
        assert shot is not None

        opening = opening_of(package, shot)

        assert [person.name for person in opening.people] == ["Mara", "The fisherman"]
        assert [person.name for person in opening.faces] == ["Mara"]


class TestTheFramePrompt:
    @pytest.mark.parametrize("face", [face.value for face in Face])
    def test_it_asks_for_no_framing_and_no_light_on_a_face_that_is_not_there(
        self, make_subject: MakeSubject, face: str
    ) -> None:
        prompt = prompt_of(make_subject, {**ON_FRAME, FACE: face})

        assert FRAMING not in prompt
        assert LIGHT not in prompt

    @pytest.mark.parametrize("face", [face.value for face in Face])
    def test_it_still_describes_the_person_and_the_brief(
        self, make_subject: MakeSubject, face: str
    ) -> None:
        prompt = prompt_of(make_subject, {**ON_FRAME, FACE: face})

        assert IDENTITY in prompt
        assert "The fisherman at the end of the pier" in prompt

    def test_a_face_that_is_not_ruled_is_framed_and_lit_as_before(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, ON_FRAME)

        assert "Frame the picture from the waist up, the whole face clearly seen." in prompt
        assert "fall on the fisherman's face so its features read" in prompt

    def test_one_face_ruled_out_among_two_leaves_the_framing_and_light_to_the_other(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**ON_FRAME, **BOTH_STAGED, FACE.replace("[0]", "[1]"): "out_of_frame"}

        prompt = prompt_of(make_subject, edits)

        assert "Frame the picture from the waist up, the whole face clearly seen." in prompt
        assert "fall on Mara's face so its features read" in prompt
        assert "fisherman's face" not in prompt
        assert "The fisherman: male" in prompt
        assert "Mara: female" in prompt

    def test_two_faces_ruled_out_leave_no_sentence_of_the_face_at_all(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **ON_FRAME,
            **BOTH_STAGED,
            FACE: "hidden",
            FACE.replace("[0]", "[1]"): "out_of_frame",
        }

        prompt = prompt_of(make_subject, edits)

        assert FRAMING not in prompt
        assert LIGHT not in prompt
        assert "Mara: female" in prompt

    def test_a_close_size_asks_for_no_framing_on_a_face_ruled_out(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**ON_FRAME, "shots[1].camera.size": "extreme close-up", FACE: "out_of_frame"}

        assert FRAMING not in prompt_of(make_subject, edits)


class TestTheViewsOfAFace:
    def views_of(self, make_package: MakePackage, edits: dict[str, object]) -> list[str]:
        package = make_package(edits)
        shot = package.shot("s02")
        assert shot is not None
        return list(face_views_in(package, shot))

    def test_a_face_ruled_out_is_sent_no_view_though_the_sheet_has_one(
        self, make_package: MakePackage
    ) -> None:
        views = combined(with_views("three_quarter_right"), turned("right"))

        assert self.views_of(make_package, views) == ["fisherman"]
        assert self.views_of(make_package, {**views, FACE: "hidden"}) == []

    def test_the_other_character_keeps_the_view_of_their_own(
        self, make_package: MakePackage
    ) -> None:
        edits = combined(
            with_views("three_quarter_right"),
            adding("assets", face_view("three_quarter_left", of="mara")),
            BOTH_STAGED,
            {FACE.replace("[0]", "[1]"): "out_of_frame"},
        )

        assert self.views_of(make_package, edits) == ["mara"]

    def test_the_shot_is_sent_no_face_view_reference(self, make_subject: MakeSubject) -> None:
        edits = combined(with_views("three_quarter_right"), turned("right"), {FACE: "hidden"})
        plan = plan_of(make_subject, edits)

        sent = request(plan, "s02")

        assert "face view" not in str(sent["input"])
        assert "fisherman-ref-three_quarter_right" not in str(sent)


class TestTheChecksOfAFaceSource:
    def test_a_character_whose_face_is_ruled_out_is_no_face_source(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(on_frame_with({FACE: "out_of_frame"}))

        assert skipped(lambda: found("vocab.face_source_turn", subject)) == NO_SOURCE

    def test_a_back_to_the_lens_is_not_blamed_on_a_face_that_is_ruled_out(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(on_frame_with(turned("away"), {FACE: "hidden"}))

        assert skipped(lambda: found("vocab.face_source_turn", subject)) == NO_SOURCE

    def test_the_same_character_with_the_back_to_the_lens_is_still_blamed_when_the_face_is_seen(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(on_frame_with(turned("away")))

        assert "turned away" in one(found("vocab.face_source_turn", subject)).message

    def test_a_wide_frame_is_not_blamed_on_a_face_that_is_ruled_out(
        self, make_subject: MakeSubject
    ) -> None:
        edits = on_frame_with({"shots[1].camera.size": "wide", FACE: "out_of_frame"})

        assert (
            skipped(lambda: found("vocab.face_source_distance", make_subject(edits))) == NO_SOURCE
        )

    def test_a_performer_whose_face_is_ruled_out_leaves_the_mouth_check_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        edits = on_frame_with(
            lip_synced(1), {"shots[1].start_state": "her mouth open", FACE: "hidden"}
        )

        assert skipped(lambda: found("vocab.face_source_mouth", make_subject(edits))) == NO_SOURCE

    def test_a_face_that_is_seen_is_still_a_source(self, make_subject: MakeSubject) -> None:
        subject = make_subject(FACE_SOURCE)

        assert found("vocab.face_source_distance", subject) == []


class TestThePerformanceVariety:
    EXTRA: ClassVar[dict[str, object]] = {
        "id": "mara",
        "screen": "right",
        "facing": "away",
        "face": "hidden",
    }

    def edits(self, *, ruled: bool) -> dict[str, object]:
        extra = {"shots[2].staging.subjects": lambda old: [*old, {**self.EXTRA}]}
        return combined(
            lip_synced(0, 1, 2, 3),
            framed(0, size="medium close-up", angle="eye level"),
            framed(1, size="medium close-up", angle="low angle"),
            framed(2, size="medium close-up", angle="high angle"),
            framed(3, size="wide", angle="low angle"),
            extra if ruled else {},
        )

    def test_a_hidden_face_beside_the_performer_does_not_make_a_framing_of_its_own(
        self, make_subject: MakeSubject
    ) -> None:
        [issue] = found("vocab.performance_variety", make_subject(self.edits(ruled=True)))

        assert "3 of the 4 shots" in issue.message

    def test_a_second_face_that_is_seen_does_make_one(self, make_subject: MakeSubject) -> None:
        edits = self.edits(ruled=True)
        edits["shots[2].staging.subjects"] = lambda old: [
            *old,
            {**self.EXTRA, "face": None},
        ]
        subject = make_subject(edits)

        assert found("vocab.performance_variety", subject) == []
