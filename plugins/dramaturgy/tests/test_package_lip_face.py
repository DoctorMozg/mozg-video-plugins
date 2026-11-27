"""SHT-096: a lip-synced shot drawn from a plan camera holds its speaker's head large enough."""

from __future__ import annotations

import pytest
from dramakit.findings import FixKind
from dramakit.floor_plan import PieceKind, PlanCamera, PlanPiece, PlanPoint
from dramakit.package_lip_face import HEAD_M, head_share, lip_face_size
from export_docs import Json, adding
from issue_docs import one, skipped
from package_docs import MakeSubject

VIEW: Json = {
    "id": "harbour-pier-view",
    "kind": "location view",
    "subject_id": "harbour",
    "brief": "The pier from its west end.",
    "depends_on": ["harbour-plate"],
    "source": "generate",
    "place_view": {
        "side": "a",
        "size": "medium",
        "angle": "eye",
        "faces": "the pier",
        "plan_camera": "pier-west",
    },
}
LINE: Json = {
    "id": "line_s02",
    "shot_id": "s02",
    "scene_id": "sc1",
    "speaker_ref": "fisherman",
    "text": "Tide's turning.",
    "delivery_mode": "lip_sync",
    "est_duration_s": 1.5,
}
# s02 speaks from the pier-west camera, about 4.6 m from the fisherman, at 35 mm on 9:16.
SPOKEN_FROM_PIER_WEST: Json = {
    "assets": lambda old: [*old, VIEW],
    "narration": lambda old: [*old, LINE],
    "shots[1].audio_content": "speech_lipsync",
    "shots[1].speech_ref": "line_s02",
    "shots[1].place_view": "harbour-pier-view",
}
LENS = "locations[0].floor_plan.cameras[0].lens_mm"


class TestTheHead:
    def test_a_wide_lens_from_four_and_a_half_metres_holds_the_head_too_small(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(lip_face_size(make_subject(SPOKEN_FROM_PIER_WEST)))

        assert (issue.path, issue.fix_kind) == ("shots[1].place_view", FixKind.CREATIVE)
        assert issue.message == (
            "Shot 's02' is lip-synced from the plan camera 'pier-west', where the head of The "
            "fisherman fills about 5% of the frame height, under the 10% a talking mouth needs "
            "to stay readable."
        )

    def test_a_long_lens_from_the_same_place_holds_it_large_enough(
        self, make_subject: MakeSubject
    ) -> None:
        assert lip_face_size(make_subject({**SPOKEN_FROM_PIER_WEST, LENS: 85})) == []

    def test_a_speaker_with_no_person_piece_is_not_read(self, make_subject: MakeSubject) -> None:
        edits = {**SPOKEN_FROM_PIER_WEST, "locations[0].floor_plan.pieces[3].of": None}

        assert lip_face_size(make_subject(edits)) == []

    def test_no_lip_sync_shot_over_a_view_is_skipped(self, make_subject: MakeSubject) -> None:
        subject = make_subject(adding("assets", VIEW))

        assert skipped(lambda: lip_face_size(subject)) == (
            "no generated lip-sync shot is staged from a view of its place"
        )


class TestTheShare:
    CAMERA = PlanCamera(
        id="c",
        at=PlanPoint(x_m=0, y_m=0, z_m=1.6),
        looks_at=PlanPoint(x_m=0, y_m=10, z_m=1.6),
        lens_mm=35,
    )

    def person(self, y_m: float) -> PlanPiece:
        # The head's centre sits at the camera's height.
        return PlanPiece(
            id="p",
            kind=PieceKind.PERSON,
            x_m=0,
            y_m=y_m,
            width_m=0.5,
            depth_m=0.3,
            height_m=1.6 + HEAD_M / 2,
        )

    def test_the_head_fills_its_size_over_the_height_the_frame_spans_at_its_distance(
        self,
    ) -> None:
        # A 90 degree field spans twice the distance: 2 m at 1 m.
        assert head_share(self.CAMERA, self.person(1.0), 90.0) == pytest.approx(HEAD_M / 2)

    def test_a_head_behind_the_lens_fills_nothing(self) -> None:
        assert head_share(self.CAMERA, self.person(-2.0), 60.0) == 0.0

    def test_a_camera_with_no_direction_is_refused(self) -> None:
        still = PlanCamera(id="c", at=self.CAMERA.at, looks_at=self.CAMERA.at, lens_mm=35)

        with pytest.raises(ValueError, match="looks at the point it stands on"):
            head_share(still, self.person(1.0), 60.0)
