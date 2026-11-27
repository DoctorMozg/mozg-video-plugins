"""What a take is to do, from its first frame to its last, as the generation plan states it for
the motion judge: the shot's own words, the camera it asks for, and whether the camera holds still.
"""

from __future__ import annotations

import pytest
from catalog_edits import with_still_movements
from dramakit.catalog import Catalog
from dramakit.contract_schema import bundled_contract
from export_docs import NO_WORDS, Json, MakeSubject, plan_of, request, requests
from frame_docs import ON_BOTH_FRAMES, ON_FRAME

# Shot s01 pushes in and the other three hold the camera static.
S02_MOTION: Json = {
    "start_state": "the rope lies in a loose heap at his feet",
    "action": "A fisherman in a yellow oilskin coat coils a wet rope on the pier.",
    "end_state": "the rope is coiled and he turns toward the boat",
    "camera": {"size": "medium", "angle": "eye level", "movement": "static"},
    "static": True,
    "hold_required": True,
}
NO_CAMERA: Json = {"shots[1].camera": None}
NOTHING_TO_SAY: Json = {
    **NO_CAMERA,
    "shots[1].start_state": None,
    "shots[1].action": None,
    "shots[1].end_state": None,
}


def shown(make_subject: MakeSubject, request_id: str, edits: Json | None = None) -> Json:
    found = request(plan_of(make_subject, edits), request_id)["shows"]
    assert isinstance(found, dict)
    return found


def motion(make_subject: MakeSubject, request_id: str = "s02", edits: Json | None = None) -> Json:
    found = shown(make_subject, request_id, edits)["motion"]
    assert isinstance(found, dict)
    return found


class TestWhatATakeIsToDo:
    def test_a_take_states_how_it_opens_what_happens_and_how_it_ends(
        self, make_subject: MakeSubject
    ) -> None:
        assert motion(make_subject) == S02_MOTION

    @pytest.mark.parametrize("shot_id", ["s01", "s02", "s03", "s04"])
    def test_every_take_of_the_package_has_it(
        self, make_subject: MakeSubject, shot_id: str
    ) -> None:
        assert {"start_state", "action", "end_state", "camera"} <= set(
            motion(make_subject, shot_id)
        )

    def test_a_take_on_a_first_frame_has_it_too(self, make_subject: MakeSubject) -> None:
        assert motion(make_subject, edits=ON_FRAME) == S02_MOTION

    def test_the_words_are_the_shots_on_one_line(self, make_subject: MakeSubject) -> None:
        edits = {"shots[1].action": "  A fisherman\n  coils   a wet rope. "}

        assert motion(make_subject, edits=edits)["action"] == "A fisherman coils a wet rope."


class TestTheCamera:
    def test_the_note_of_the_camera_is_a_direction_and_not_carried(
        self, make_subject: MakeSubject
    ) -> None:
        pushing_in = motion(make_subject, "s01")

        assert pushing_in["camera"] == {
            "size": "wide",
            "angle": "eye level",
            "movement": "push in",
        }

    def test_a_camera_that_names_only_a_size_carries_only_it(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[1].camera.angle": None, "shots[1].camera.movement": None}

        assert motion(make_subject, edits=edits)["camera"] == {"size": "medium"}

    @pytest.mark.parametrize("blank", NO_WORDS)
    def test_a_word_of_the_camera_that_says_nothing_is_left_out(
        self, make_subject: MakeSubject, blank: str | None
    ) -> None:
        edits = {"shots[1].camera.angle": blank}

        assert "angle" not in motion(make_subject, edits=edits)["camera"]

    def test_a_shot_with_no_camera_names_none(self, make_subject: MakeSubject) -> None:
        found = motion(make_subject, edits=NO_CAMERA)

        assert "camera" not in found
        assert found["action"] == S02_MOTION["action"]


class TestWhetherTheCameraHolds:
    @pytest.mark.parametrize("spelling", ["static", "Static", "STATIC", "  static  "])
    def test_a_still_movement_makes_the_take_static_however_it_is_spelled(
        self, make_subject: MakeSubject, spelling: str
    ) -> None:
        found = motion(make_subject, edits={"shots[1].camera.movement": spelling})

        assert found["static"] is True
        assert found["camera"]["movement"] == spelling.strip()

    @pytest.mark.parametrize("movement", ["push in", "pull out", "orbit", "handheld"])
    def test_a_moving_camera_does_not_make_it_static(
        self, make_subject: MakeSubject, movement: str
    ) -> None:
        found = motion(make_subject, edits={"shots[1].camera.movement": movement})

        assert "static" not in found

    @pytest.mark.parametrize("blank", NO_WORDS)
    def test_a_camera_with_no_movement_is_not_called_static(
        self, make_subject: MakeSubject, blank: str | None
    ) -> None:
        found = motion(make_subject, edits={"shots[1].camera.movement": blank})

        assert "static" not in found

    def test_a_shot_with_no_camera_is_not_called_static(self, make_subject: MakeSubject) -> None:
        assert "static" not in motion(make_subject, edits=NO_CAMERA)

    def test_the_vocabulary_decides_and_not_the_word_static(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        pans_hold = with_still_movements(shipped_catalog, "pan")
        edits = {"shots[0].camera.movement": "pan"}
        export = plan_of(make_subject, edits, catalog=pans_hold)

        statics = {
            each["id"]: "static" in each["shows"]["motion"]
            for each in requests(export)
            if each["kind"] == "video"
        }

        assert statics == {"s01": True, "s02": False, "s03": False, "s04": False}


class TestWhatTheShotLeavesOut:
    @pytest.mark.parametrize("field", ["start_state", "action", "end_state"])
    @pytest.mark.parametrize("blank", NO_WORDS)
    def test_a_part_the_shot_does_not_say_is_left_out_and_the_rest_stays(
        self, make_subject: MakeSubject, field: str, blank: str | None
    ) -> None:
        found = motion(make_subject, edits={f"shots[1].{field}": blank})

        assert found == {key: value for key, value in S02_MOTION.items() if key != field}

    def test_a_shot_with_a_still_camera_and_no_words_still_says_so(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            "shots[1].start_state": None,
            "shots[1].action": None,
            "shots[1].end_state": None,
        }

        assert motion(make_subject, edits=edits) == {
            "camera": S02_MOTION["camera"],
            "static": True,
            "hold_required": True,
        }

    def test_a_shot_with_nothing_to_say_gets_no_motion_and_keeps_the_rest(
        self, make_subject: MakeSubject
    ) -> None:
        found = shown(make_subject, "s02", NOTHING_TO_SAY)

        assert "motion" not in found
        assert found["place"]["name"] == "Fishing harbour"


class TestWhichRequestsSayIt:
    def test_only_a_video_request_does(self, make_subject: MakeSubject) -> None:
        found = requests(plan_of(make_subject, ON_BOTH_FRAMES))

        assert {(each["kind"], "motion" in each["shows"]) for each in found if "shows" in each} == {
            ("image", False),
            ("video", True),
        }

    @pytest.mark.parametrize("request_id", ["harbour-plate", "fisherman-ref", "frame-1", "frame-2"])
    def test_a_plate_and_a_frame_do_not(self, make_subject: MakeSubject, request_id: str) -> None:
        assert "motion" not in shown(make_subject, request_id, ON_BOTH_FRAMES)

    @pytest.mark.parametrize("request_id", ["narration_s01", "cue_bed"])
    def test_speech_and_music_carry_no_shows_at_all(
        self, make_subject: MakeSubject, request_id: str
    ) -> None:
        assert "shows" not in request(plan_of(make_subject), request_id)


class TestTheContract:
    @pytest.mark.parametrize(
        "edits",
        [
            pytest.param({}, id="the example"),
            pytest.param(ON_BOTH_FRAMES, id="takes on frames"),
            pytest.param(NO_CAMERA, id="a shot with no camera"),
            pytest.param(NOTHING_TO_SAY, id="a shot with nothing to say"),
            pytest.param({"shots[1].camera.movement": " Static "}, id="a padded still word"),
            pytest.param({"shots[1].action": "  \n "}, id="an action of whitespace"),
        ],
    )
    def test_the_plan_with_it_fits_the_contract(
        self, make_subject: MakeSubject, edits: Json
    ) -> None:
        export = plan_of(make_subject, edits)

        assert export.ok
        assert bundled_contract("generation-plan").validate(export.document) == []
