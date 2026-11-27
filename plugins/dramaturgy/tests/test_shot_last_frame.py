"""How the picture a shot ends on is made: an edit of its first frame, the first frame of the shot
after it, or a picture drawn from the plates.
"""

from __future__ import annotations

import pytest
from dramakit.package import Package, Shot
from dramakit.shot_last_frame import LastFrameForm, last_frame_form
from export_docs import Json, adding
from face_view_docs import combined
from fixtures_package import MakePackage
from frame_docs import FRAME_ASSET, LAST_FRAME_ASSET, ON_FRAME
from last_frame_docs import (
    ENDS_ON_AN_EDIT,
    ENDS_ON_PLATES,
    ENDS_ON_THE_NEXT_FRAME,
)


def form_of(make_package: MakePackage, edits: Json, shot_id: str = "s02") -> LastFrameForm | None:
    package: Package = make_package(edits)
    shot: Shot | None = package.shot(shot_id)
    assert shot is not None
    return last_frame_form(package, shot)


class TestTheThreeForms:
    def test_a_last_frame_that_starts_from_the_first_frame_of_the_shot_is_an_edit(
        self, make_package: MakePackage
    ) -> None:
        assert form_of(make_package, ENDS_ON_AN_EDIT) is LastFrameForm.EDIT

    def test_the_first_frame_of_the_shot_after_is_the_next_shot(
        self, make_package: MakePackage
    ) -> None:
        assert form_of(make_package, ENDS_ON_THE_NEXT_FRAME) is LastFrameForm.NEXT_SHOT

    def test_a_last_frame_that_starts_from_plates_is_drawn_from_the_plates(
        self, make_package: MakePackage
    ) -> None:
        assert form_of(make_package, ENDS_ON_PLATES) is LastFrameForm.PLATES

    def test_the_words_are_those_of_the_plan_contract(self) -> None:
        assert [form.value for form in LastFrameForm] == ["edit", "next_shot", "plates"]


class TestWhereTheEditIsTold:
    def test_a_last_frame_that_starts_from_nothing_is_drawn_from_the_plates(
        self, make_package: MakePackage
    ) -> None:
        bare = {**LAST_FRAME_ASSET, "depends_on": []}
        edits = combined(ON_FRAME, adding("assets", bare), {"shots[1].last_frame": "frame-2"})

        assert form_of(make_package, edits) is LastFrameForm.PLATES

    def test_the_first_frame_must_come_first_among_the_pictures_it_starts_from(
        self, make_package: MakePackage
    ) -> None:
        behind = {**LAST_FRAME_ASSET, "depends_on": ["fisherman-ref", "frame-1"]}
        edits = combined(ON_FRAME, adding("assets", behind), {"shots[1].last_frame": "frame-2"})

        assert form_of(make_package, edits) is LastFrameForm.PLATES

    def test_the_first_frame_of_another_shot_is_no_edit_of_this_one(
        self, make_package: MakePackage
    ) -> None:
        other = {"assets": lambda old: [*old, {**FRAME_ASSET, "id": "frame-9"}]}
        edits = combined(
            ENDS_ON_AN_EDIT,
            other,
            {"assets[3].depends_on": ["frame-9"]},
        )

        assert form_of(make_package, edits) is LastFrameForm.PLATES

    def test_a_shot_with_no_first_frame_has_nothing_to_edit(
        self, make_package: MakePackage
    ) -> None:
        edits = combined(ENDS_ON_AN_EDIT, {"shots[1].first_frame": None})

        assert form_of(make_package, edits) is LastFrameForm.PLATES

    @pytest.mark.parametrize("kind", ["Last Frame", " last   frame"])
    def test_the_kind_is_found_whatever_the_case_and_spacing(
        self, make_package: MakePackage, kind: str
    ) -> None:
        edits = combined(ENDS_ON_AN_EDIT, {"assets[3].kind": kind})

        assert form_of(make_package, edits) is LastFrameForm.EDIT


class TestWhatHasNoForm:
    def test_a_shot_that_ends_on_no_picture_has_none(self, make_package: MakePackage) -> None:
        assert form_of(make_package, ON_FRAME) is None

    def test_a_name_that_is_no_asset_has_none(self, make_package: MakePackage) -> None:
        assert form_of(make_package, {"shots[1].last_frame": "frame-9"}) is None

    def test_an_asset_of_another_kind_has_none(self, make_package: MakePackage) -> None:
        assert form_of(make_package, {"shots[1].last_frame": "fisherman-ref"}) is None

    def test_the_own_first_frame_of_the_shot_is_no_next_shot(
        self, make_package: MakePackage
    ) -> None:
        assert form_of(make_package, {**ON_FRAME, "shots[1].last_frame": "frame-1"}) is None

    def test_a_first_frame_that_no_other_shot_opens_on_has_none(
        self, make_package: MakePackage
    ) -> None:
        stray = {"assets": lambda old: [*old, {**FRAME_ASSET, "id": "frame-3"}]}
        edits = combined(ON_FRAME, stray, {"shots[1].last_frame": "frame-3"})

        assert form_of(make_package, edits) is None

    def test_any_shot_may_open_on_the_frame_since_the_check_tells_which(
        self, make_package: MakePackage
    ) -> None:
        # Whether it is the next shot in play order is the check's to tell, not the export's.
        earlier = {
            "assets": lambda old: [*old, {**FRAME_ASSET, "id": "frame-3"}],
            "shots[0].first_frame": "frame-3",
            "shots[1].last_frame": "frame-3",
        }

        assert form_of(make_package, combined(ON_FRAME, earlier)) is LastFrameForm.NEXT_SHOT
