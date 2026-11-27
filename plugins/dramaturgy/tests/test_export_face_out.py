"""A shot that stages a face out of frame opens on a first frame the exporter adds, drawn without
the face, so its take is image-to-video and no sheet of the figure reaches it.
"""

from __future__ import annotations

import pytest
from export_docs import LIP_SYNC, Json, MakeSubject, ids, plan_of, request
from face_view_docs import combined
from frame_docs import ON_FRAME
from insert_docs import insert_of, with_inserts

FACE_OUT: Json = {"shots[1].staging.subjects[0].face": "out_of_frame"}
START: Json = {"shots[1].start_state": "The fisherman's boots on the wet planks of the pier."}
ROUTED: Json = combined(FACE_OUT, START)
FRAME_ID = "s02-face-out-frame"
SHEET = "@ref:fisherman-ref"


class TestRoutedToAFirstFrame:
    def test_the_take_goes_to_image_to_video_on_the_added_frame(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, ROUTED)

        take = request(plan, "s02")
        assert take["endpoint"].endswith("image-to-video")
        assert FRAME_ID in take["depends_on"]
        assert "image_urls" not in take["input"]

    def test_the_frame_is_drawn_before_the_take_from_the_start_state_and_without_the_face(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, ROUTED)

        order = ids(plan)
        frame = request(plan, FRAME_ID)
        assert order.index(FRAME_ID) < order.index("s02")
        assert "boots on the wet planks" in frame["input"]["prompt"]
        assert SHEET not in frame["input"].get("image_urls", [])

    def test_the_route_is_told_in_the_notes(self, make_subject: MakeSubject) -> None:
        plan = plan_of(make_subject, ROUTED)

        assert any(FRAME_ID in note.line for note in plan.notes)

    def test_the_prompt_of_the_take_says_nothing_of_the_face(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = str(request(plan_of(make_subject, ROUTED), "s02")["input"]["prompt"])

        assert "weathered" not in prompt
        assert "grey hair" not in prompt

    def test_an_insert_that_shows_a_part_of_the_body_is_routed_the_same_way(
        self, make_subject: MakeSubject
    ) -> None:
        edits = with_inserts(
            insert_of(
                "s02",
                1,
                planned_s=4,
                characters=["fisherman"],
                staging={
                    "camera_side": "a",
                    "subjects": [{"id": "fisherman", "screen": "left", "facing": "camera"}],
                },
                premise=["body_part_closeup"],
                start_state="The fisherman's fingers on the rope.",
            )
        )

        plan = plan_of(make_subject, edits)

        assert request(plan, "i1")["endpoint"].endswith("image-to-video")
        assert "weathered" not in str(request(plan, "i1")["input"]["prompt"])


class TestLeftOnReferences:
    def test_a_shot_with_no_start_state_keeps_its_request_and_is_told_why(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, combined(FACE_OUT, {"shots[1].start_state": None}))

        assert FRAME_ID not in ids(plan)
        assert not request(plan, "s02")["endpoint"].endswith("image-to-video")
        assert any("no start_state" in note.line for note in plan.notes)

    def test_a_shot_that_already_opens_on_a_frame_is_left_alone(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, combined(ON_FRAME, ROUTED))

        assert FRAME_ID not in ids(plan)
        assert "frame-1" in request(plan, "s02")["depends_on"]

    def test_a_shot_that_speaks_to_the_camera_is_not_routed(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, combined(ROUTED, LIP_SYNC))

        assert FRAME_ID not in ids(plan)
        assert not request(plan, "s02")["endpoint"].endswith("image-to-video")

    @pytest.mark.parametrize("face", ["hidden", None])
    def test_a_face_that_is_hidden_or_seen_keeps_its_request(
        self, make_subject: MakeSubject, face: str | None
    ) -> None:
        plan = plan_of(make_subject, {"shots[1].staging.subjects[0].face": face})

        assert FRAME_ID not in ids(plan)
