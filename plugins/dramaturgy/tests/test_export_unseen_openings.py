"""A take, a first frame and a view drawn from a plan camera name the openings their light comes
through that the camera does not see, so that those are not drawn behind the subject.
"""

from __future__ import annotations

from export_docs import Json, MakeSubject, adding, plan_of, request
from frame_docs import FRAME_ASSET

# Behind the camera pier-west, which stands at (11, 8) and looks east.
SHED_WINDOW: Json = {
    "id": "shed-window",
    "kind": "window",
    "x_m": 4,
    "y_m": 8,
    "width_m": 1.2,
    "depth_m": 0.2,
    "height_m": 1,
}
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
LIT_THROUGH_THE_WINDOW: Json = {
    **adding("locations[0].floor_plan.pieces", SHED_WINDOW),
    "locations[0].lighting": "dawn light through the shed window",
}
UNSEEN = (
    "The shed window is out of view, behind or beside the camera: its light falls into the "
    "picture, but it does not appear in it."
)


def prompt_of(make_subject: MakeSubject, edits: Json, request_id: str) -> str:
    return str(request(plan_of(make_subject, edits), request_id)["input"]["prompt"])


class TestATake:
    def test_a_take_staged_from_the_view_names_the_window_after_its_setting(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **LIT_THROUGH_THE_WINDOW,
            **adding("assets", VIEW),
            "shots[1].place_view": "harbour-pier-view",
        }

        prompt = prompt_of(make_subject, edits, "s02")

        setting_ends = prompt.index("The setting comes only from")
        assert UNSEEN in prompt[:setting_ends]

    def test_a_take_staged_from_no_view_says_nothing_of_it(self, make_subject: MakeSubject) -> None:
        assert UNSEEN not in prompt_of(make_subject, LIT_THROUGH_THE_WINDOW, "s02")


class TestAPicture:
    def test_the_view_drawn_from_the_camera_names_the_window(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**LIT_THROUGH_THE_WINDOW, **adding("assets", VIEW)}

        assert UNSEEN in prompt_of(make_subject, edits, "harbour-pier-view")

    def test_the_first_frame_of_a_shot_staged_from_the_view_names_the_window(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **LIT_THROUGH_THE_WINDOW,
            "assets": lambda old: [*old, VIEW, FRAME_ASSET],
            "shots[1].first_frame": "frame-1",
            "shots[1].place_view": "harbour-pier-view",
        }

        assert UNSEEN in prompt_of(make_subject, edits, "frame-1")
