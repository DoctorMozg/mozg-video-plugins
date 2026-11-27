"""A first frame starts from at most four pictures: the exporter gives up the ones that add least,
in a fixed order, and keeps the identity master, the place, the first sheet of each person and the
props in the picture. Over budget, two real first frames sent five and six.
"""

from __future__ import annotations

from export_docs import Json, MakeSubject, adding, plan_of, request
from face_view_docs import combined, face_view, turned
from frame_docs import FRAME_ASSET

PLATE = "@ref:harbour-plate"
SHEET = "@ref:fisherman-ref"
SECOND = "@ref:fisherman-ref-2"
THIRD = "@ref:fisherman-ref-3"
FACE = "@file:media/plates/fisherman-ref-three_quarter_right.png"
TAG = "@ref:tag-ref"
OAR = "@ref:oar-ref"
NET = "@ref:net-ref"


def sheet(name: str, kind: str = "character reference") -> Json:
    return {"id": name, "kind": kind, "subject_id": "fisherman", "source": "generate", "brief": "x"}


def prop_sheet(prop: str) -> Json:
    return {
        "id": f"{prop}-ref",
        "kind": "prop reference",
        "subject_id": prop,
        "source": "generate",
        "brief": "x",
    }


PROPS = adding(
    "props",
    {"id": "tag", "name": "Tag", "size_cm": 40, "size_axis": "height"},
    {"id": "oar", "name": "Oar", "size_cm": 200, "size_axis": "length"},
    {"id": "net", "name": "Net", "size_cm": 100, "size_axis": "length"},
)


def frame_with(
    make_subject: MakeSubject, depends_on: list[str], *edits: Json, facing: str = "right"
) -> tuple[Json, list[tuple[str, str]]]:
    frame = {**FRAME_ASSET, "depends_on": depends_on}
    plan = plan_of(
        make_subject,
        combined(
            adding(
                "assets",
                sheet("fisherman-ref-2"),
                sheet("fisherman-ref-3"),
                face_view("three_quarter_right"),
            ),
            adding("assets", prop_sheet("tag"), prop_sheet("oar"), prop_sheet("net"), frame),
            PROPS,
            {"shots[1].first_frame": "frame-1", "shots[1].props": ["tag"]},
            turned(facing, shot=1),
            *edits,
        ),
    )
    return request(plan, "frame-1"), [(each.path, each.reason) for each in plan.left_out]


class TestAFirstFrameOverItsPictures:
    def test_a_frame_within_four_pictures_keeps_them_all(self, make_subject: MakeSubject) -> None:
        sent, left_out = frame_with(make_subject, ["harbour-plate", "fisherman-ref", "tag-ref"])

        assert sent["input"]["image_urls"] == [PLATE, SHEET, TAG, FACE]
        assert left_out == []

    def test_the_face_view_goes_first_where_the_master_fixes_the_face(
        self, make_subject: MakeSubject
    ) -> None:
        master = {"assets[1].kind": "identity master"}
        sent, left_out = frame_with(
            make_subject, ["harbour-plate", "fisherman-ref", "fisherman-ref-2", "tag-ref"], master
        )

        assert sent["input"]["image_urls"] == [PLATE, SHEET, SECOND, TAG]
        assert [reason for _, reason in left_out] == [
            "not sent with frame-1: a first frame starts from 4 pictures at most, and the "
            "identity master of the person is sent and fixes the face"
        ]

    def test_with_no_master_an_extra_angle_goes_the_latest_first(
        self, make_subject: MakeSubject
    ) -> None:
        sent, left_out = frame_with(
            make_subject, ["harbour-plate", "fisherman-ref", "fisherman-ref-2", "tag-ref"]
        )

        assert sent["input"]["image_urls"] == [PLATE, SHEET, SECOND, TAG]
        assert "another picture of the person" in left_out[0][1]

    def test_extra_angles_go_before_a_prop_that_is_not_in_the_picture(
        self, make_subject: MakeSubject
    ) -> None:
        sent, _ = frame_with(
            make_subject,
            ["harbour-plate", "fisherman-ref", "fisherman-ref-2", "oar-ref", "fisherman-ref-3"],
            facing="away",
        )

        assert sent["input"]["image_urls"] == [PLATE, SHEET, SECOND, OAR]

    def test_the_latest_prop_that_is_not_in_the_picture_goes_when_nothing_else_can(
        self, make_subject: MakeSubject
    ) -> None:
        sent, left_out = frame_with(
            make_subject,
            ["harbour-plate", "fisherman-ref", "tag-ref", "oar-ref", "net-ref"],
            facing="away",
        )

        assert sent["input"]["image_urls"] == [PLATE, SHEET, TAG, OAR]
        assert "the prop is not in the picture" in left_out[0][1]

    def test_a_prop_in_the_picture_is_kept_over_an_extra_angle(
        self, make_subject: MakeSubject
    ) -> None:
        sent, _ = frame_with(
            make_subject,
            ["harbour-plate", "fisherman-ref", "fisherman-ref-2", "tag-ref", "oar-ref"],
            {"shots[1].props": ["tag", "oar"]},
            facing="away",
        )

        assert sent["input"]["image_urls"] == [PLATE, SHEET, TAG, OAR]

    def test_what_cannot_be_given_up_is_kept_over_the_budget(
        self, make_subject: MakeSubject
    ) -> None:
        sent, left_out = frame_with(
            make_subject,
            ["harbour-plate", "fisherman-ref", "tag-ref", "oar-ref", "net-ref"],
            {"shots[1].props": ["tag", "oar", "net"], "assets[1].kind": "identity master"},
        )

        assert sent["input"]["image_urls"] == [PLATE, SHEET, TAG, OAR, NET]
        assert [path for path, _ in left_out] == ["assets[4]"]
