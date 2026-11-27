"""What a plan says a take is to do: `shows.motion`, read as strictly as the rest of `shows`."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest
from fal_contract_docs import as_object, contract_schema
from fal_plan_docs import Json, clip_from, parsed, plan, plate, problems_in, request
from falkit.plan_loader import parse_plan
from falkit.plan_motion import CAMERA_FIELDS, MOTION_FIELDS, ShownCamera, ShownMotion
from falkit.plan_shows import RequestShows
from falkit.shows_reading import ShowsError

WHERE = "requests[0]/shows/motion"
FULL: Json = {
    "start_state": "The keeper stands at the lamp, hand on the rail.",
    "action": "She turns the wheel and the beam swings to the sea.",
    "end_state": "The beam holds on the horizon.",
    "camera": {"size": "medium", "angle": "eye level", "movement": "locked off"},
    "static": True,
}


def schema_properties(*path: str) -> dict[str, object]:
    """The `properties` of `shows/motion`, or of `shows/motion/camera` when asked."""
    definitions = as_object(contract_schema("generation-plan")["$defs"], "$defs")
    request_schema = as_object(definitions["request"], "request")
    shows = as_object(as_object(request_schema["properties"], "properties")["shows"], "shows")
    node = as_object(as_object(shows["properties"], "shows")["motion"], "motion")
    for name in path:
        node = as_object(as_object(node["properties"], "motion")[name], name)
    return as_object(node["properties"], "motion")


class TestReadingMotion:
    def test_every_key_comes_from_its_own_value(self) -> None:
        assert ShownMotion.read(FULL, WHERE) == ShownMotion(
            start_state="The keeper stands at the lamp, hand on the rail.",
            action="She turns the wheel and the beam swings to the sea.",
            end_state="The beam holds on the horizon.",
            camera=ShownCamera("medium", "eye level", "locked off"),
            static=True,
        )

    def test_the_reader_knows_the_keys_of_the_shipped_schema(self) -> None:
        assert tuple(schema_properties()) == MOTION_FIELDS
        assert tuple(schema_properties("camera")) == CAMERA_FIELDS

    def test_what_was_read_is_written_back_as_it_came(self) -> None:
        assert ShownMotion.read(FULL, WHERE).as_dict() == FULL

    def test_an_empty_object_says_nothing(self) -> None:
        assert ShownMotion.read({}, WHERE) == ShownMotion()
        assert ShownMotion().as_dict() == {}

    def test_an_empty_camera_is_a_camera_that_says_nothing(self) -> None:
        found = ShownMotion.read({"camera": {}}, WHERE)

        assert found.camera == ShownCamera()
        assert found.as_dict() == {"camera": {}}

    @pytest.mark.parametrize("key", MOTION_FIELDS)
    def test_a_key_left_out_is_none(self, key: str) -> None:
        raw = {name: value for name, value in FULL.items() if name != key}

        assert getattr(ShownMotion.read(raw, WHERE), key) is None

    def test_a_flag_of_false_is_read_as_false_and_not_as_absent(self) -> None:
        found = ShownMotion.read({"static": False}, WHERE)

        assert found.static is False
        assert found.as_dict() == {"static": False}

    def test_a_hold_that_is_not_required_is_read_and_written_back(self) -> None:
        found = ShownMotion.read({"static": True, "hold_required": False}, WHERE)

        assert found.hold_required is False
        assert found.as_dict() == {"static": True, "hold_required": False}

    def test_a_read_motion_cannot_be_changed(self) -> None:
        found = ShownMotion.read(FULL, WHERE)

        with pytest.raises(FrozenInstanceError):
            found.action = "x"  # type: ignore[misc]

    def test_the_shows_of_a_request_hold_it_in_the_order_of_the_contract(self) -> None:
        raw: Json = {"place": {"name": "Lamp room"}, "motion": FULL, "people": []}

        found = RequestShows.read(raw, "requests[0]/shows")

        assert found.motion == ShownMotion.read(FULL, WHERE)
        assert list(found.as_dict()) == ["people", "place", "motion"]


class TestRefusingMotion:
    @pytest.mark.parametrize(
        ("raw", "problem"),
        [
            pytest.param([], f"{WHERE} must be an object, got []", id="a list"),
            pytest.param(None, f"{WHERE} must be an object, got null", id="null"),
            pytest.param(
                {"mood": "tense"},
                f"{WHERE} has fields the contract does not know: mood",
                id="an unknown key",
            ),
            pytest.param(
                {"action": ""},
                f"{WHERE}/action must be a non-empty text, got ''",
                id="an empty action",
            ),
            pytest.param(
                {"end_state": "   "},
                f"{WHERE}/end_state must be a non-empty text, got ' '",
                id="a blank end state",
            ),
            pytest.param(
                {"start_state": 3},
                f"{WHERE}/start_state must be a non-empty text, got 3",
                id="a number for a state",
            ),
            pytest.param(
                {"static": "yes"},
                f"{WHERE}/static must be true or false, got 'yes'",
                id="text for the flag",
            ),
            pytest.param(
                {"static": 1},
                f"{WHERE}/static must be true or false, got 1",
                id="a number for the flag",
            ),
            pytest.param(
                {"static": None},
                f"{WHERE}/static must be true or false, got null",
                id="null for the flag",
            ),
            pytest.param(
                {"camera": "wide"},
                f"{WHERE}/camera must be an object, got 'wide'",
                id="text for the camera",
            ),
            pytest.param(
                {"camera": {"lens": "35mm"}},
                f"{WHERE}/camera has fields the contract does not know: lens",
                id="an unknown camera word",
            ),
            pytest.param(
                {"camera": {"size": ""}},
                f"{WHERE}/camera/size must be a non-empty text, got ''",
                id="an empty camera word",
            ),
        ],
    )
    def test_a_malformed_motion_is_named_with_its_place(self, raw: object, problem: str) -> None:
        with pytest.raises(ShowsError) as caught:
            ShownMotion.read(raw, WHERE)

        assert str(caught.value) == problem

    def test_the_dataclass_refuses_a_value_the_reader_would_refuse(self) -> None:
        with pytest.raises(ShowsError, match=r"^action must be a non-empty text"):
            ShownMotion(action=" ")
        with pytest.raises(ShowsError, match=r"^static must be true or false"):
            ShownMotion(static="yes")  # type: ignore[arg-type]
        with pytest.raises(ShowsError, match=r"^size must be a non-empty text"):
            ShownCamera(size="")


class TestMotionInAPlan:
    def test_a_take_carries_it_whatever_the_version_of_the_plan(self) -> None:
        for version in ("0.1.0", "0.4.0", "0.5.0"):
            found = parsed(plan(request(shows={"motion": FULL}), contract_version=version))

            shows = found.steps[0].shows
            assert shows is not None
            assert shows.motion == ShownMotion.read(FULL, WHERE)

    def test_a_malformed_motion_stops_the_plan_with_its_place(self) -> None:
        result = parse_plan(plan(request(shows={"motion": {"static": "yes"}})))

        assert result.plan is None
        assert result.problems == (f"{WHERE}/static must be true or false, got 'yes'",)

    def test_a_motion_on_a_take_is_in_order(self) -> None:
        found = parsed(plan(clip_from(shows={"motion": FULL})))

        assert problems_in(found) == ()

    def test_a_motion_on_a_picture_is_named_because_a_still_has_no_motion(self) -> None:
        found = parsed(plan(plate(shows={"motion": FULL})))

        assert problems_in(found) == (
            "plate: shows.motion is set, but the request makes image; only a video has motion",
        )

    def test_a_picture_that_shows_people_and_no_motion_is_not_named(self) -> None:
        found = parsed(plan(plate(shows={"people": []})))

        assert problems_in(found) == ()
