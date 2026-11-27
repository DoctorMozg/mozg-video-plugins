"""The still and the take of a cut-in: what they ask, how they hang together and what they cost."""

from __future__ import annotations

from fal_plan_docs import (
    ABSENT,
    CLIP,
    FROM_IMAGES,
    parsed,
    plan,
    plan_of,
    request,
    shipped_estimator,
    shipped_schemas,
)
from falkit.cutin_propose import Moment
from falkit.cutin_requests import Cutin, build_cutin, from_picture, shot_of
from falkit.plan_model import Step

ESTIMATOR = shipped_estimator()
SCHEMAS = shipped_schemas()
IMPACT = Moment("action", 1.4, 1.9, "an impact")
PROP = Moment("prop", 1.7, 2.2, "the line names it", "Scissors")
REACTION = Moment("reaction", 1.3, 1.8, "the clerk hears the line", "The clerk")


def master_of(**changes: object) -> Step:
    body = {"id": "m1", "links": {"shot_id": "s02"}, "out": "media/takes/s02", **changes}
    return plan_of(request(**body), film_folder=".").steps[0]


def cutin_of(moment: Moment = IMPACT, **changes: object) -> Cutin:
    master = master_of(**changes)
    return Cutin("s02-cut1", master, shot_of(master), moment, 2)


class TestTheStill:
    def test_it_edits_a_frame_of_the_masters_take_at_the_moment(self) -> None:
        built = build_cutin(cutin_of(), ESTIMATOR, SCHEMAS)

        assert built is not None
        assert built.still["id"] == "s02-cut1-still"
        assert built.still["kind"] == "image"
        assert built.still["input"]["image_urls"] == ["@frame:m1:1.90"]  # type: ignore[index]
        assert built.still["depends_on"] == ["m1"]

    def test_a_prop_moment_asks_for_the_prop_and_an_action_moment_for_the_hands(self) -> None:
        action = build_cutin(cutin_of(IMPACT), ESTIMATOR, SCHEMAS)
        prop = build_cutin(cutin_of(PROP), ESTIMATOR, SCHEMAS)

        assert action is not None
        assert prop is not None
        assert "hands" in action.still["input"]["prompt"]  # type: ignore[index]
        assert "Scissors" in prop.still["input"]["prompt"]  # type: ignore[index]

    def test_a_reaction_moment_asks_for_the_listener_with_a_closed_mouth(self) -> None:
        built = build_cutin(cutin_of(REACTION), ESTIMATOR, SCHEMAS)

        assert built is not None
        still, take = built.still["input"]["prompt"], built.take["input"]["prompt"]  # type: ignore[index]
        assert "The clerk" in still
        assert "listening" in still
        assert "The clerk" in take
        assert "mouth stays closed" in take
        assert built.take["input"]["generate_audio"] is False  # type: ignore[index]
        assert built.take["insert"]["at_s"] == 1.3  # type: ignore[index]

    def test_it_goes_to_the_film_folder_like_the_master(self) -> None:
        built = build_cutin(cutin_of(), ESTIMATOR, SCHEMAS)
        loose = build_cutin(cutin_of(out=ABSENT), ESTIMATOR, SCHEMAS)

        assert built is not None
        assert loose is not None
        assert built.still["out"] == "media/frames"
        assert "out" not in loose.still


class TestTheTake:
    def test_it_opens_on_the_still_and_is_an_insert_over_the_masters_shot(self) -> None:
        built = build_cutin(cutin_of(), ESTIMATOR, SCHEMAS)

        assert built is not None
        take = built.take
        assert take["id"] == "s02-cut1"
        assert take["endpoint"] == "bytedance/seedance-2.5/image-to-video"
        assert take["input"]["image_url"] == "@ref:s02-cut1-still"  # type: ignore[index]
        assert take["depends_on"] == ["s02-cut1-still"]
        assert take["links"] == {"shot_id": "s02-cut1"}
        assert take["insert"] == {"over": "s02", "at_s": 1.4, "seconds": 2}
        assert take["out"] == "media/takes/s02-cut1"

    def test_it_asks_the_least_length_the_endpoint_offers_that_holds_the_insert(self) -> None:
        built = build_cutin(cutin_of(), ESTIMATOR, SCHEMAS)

        assert built is not None
        # Seedance makes clips of 4 s and more, and writes the length as text.
        assert built.take["input"]["duration"] == "4"  # type: ignore[index]
        assert built.take["expect"] == {"duration_s": 4.0}

    def test_it_carries_the_other_fields_of_the_master_that_the_endpoint_has(self) -> None:
        built = build_cutin(
            cutin_of(input={"duration": "8", "codec": "H265", "draft": True}), ESTIMATOR, SCHEMAS
        )

        assert built is not None
        assert built.take["input"]["codec"] == "H265"  # type: ignore[index]
        assert built.take["input"]["draft"] is True  # type: ignore[index]

    def test_it_leaves_out_a_value_the_endpoint_does_not_offer_and_a_field_it_does_not_have(
        self,
    ) -> None:
        built = build_cutin(
            cutin_of(input={"duration": "8", "bitrate_mode": "ultra", "style": "grainy"}),
            ESTIMATOR,
            SCHEMAS,
        )

        assert built is not None
        assert "bitrate_mode" not in built.take["input"]  # type: ignore[operator]
        assert "style" not in built.take["input"]  # type: ignore[operator]

    def test_it_does_not_carry_what_pulls_the_take_off_the_picture_it_opens_on(self) -> None:
        built = build_cutin(
            cutin_of(
                input={
                    "duration": "8",
                    "image_urls": ["@ref:a"],
                    "end_image_url": "https://x/e.png",
                }
            ),
            ESTIMATOR,
            SCHEMAS,
        )

        assert built is not None
        assert set(built.take["input"]) == {"prompt", "image_url", "duration", "generate_audio"}  # type: ignore[call-overload]

    def test_the_two_requests_read_as_a_plan(self) -> None:
        built = build_cutin(cutin_of(), ESTIMATOR, SCHEMAS)
        assert built is not None
        master = request(id="m1", links={"shot_id": "s02"}, out="media/takes/s02")

        steps = parsed(
            plan(master, built.still, built.take, film_folder=".")
        ).steps  # raises if the plan breaks its contract

        assert [step.id for step in steps] == ["m1", "s02-cut1-still", "s02-cut1"]
        assert steps[2].insert is not None
        assert steps[2].insert.over == "s02"

    def test_a_masters_model_with_no_image_to_video_endpoint_offers_none(self) -> None:
        assert from_picture("fal-ai/elevenlabs/tts/eleven-v3", ESTIMATOR.models) is None
        assert from_picture(CLIP, ESTIMATOR.models) == "bytedance/seedance-2.5/image-to-video"
        assert from_picture(FROM_IMAGES, ESTIMATOR.models) == (
            "bytedance/seedance-2.5/image-to-video"
        )


class TestThePrice:
    def test_it_is_the_still_and_the_take_together(self) -> None:
        built = build_cutin(cutin_of(), ESTIMATOR, SCHEMAS)

        assert built is not None
        assert built.prices is not None
        still, take = built.prices
        assert built.expected_usd == still.expected_usd + take.expected_usd
        assert built.worst_case_usd == still.worst_case_usd + take.worst_case_usd
        assert built.expected_usd > 0
