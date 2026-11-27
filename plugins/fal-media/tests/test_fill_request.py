"""The request that fills a gap, made from the request of the shot it follows."""

from __future__ import annotations

import pytest
from fal_plan_docs import CLIP, Json, plan_of, request, shipped_models, shipped_schemas
from falkit.fill_request import (
    UNTOUCHED,
    FillSpec,
    asked_seconds,
    fill_endpoint,
    fill_input,
    fill_prompt,
    fill_request,
    frame_marker,
    new_fill_id,
    require_action,
)
from falkit.ledger_cli_write import Refusal
from falkit.plan_model import PREMISES, Step

I2V = "bytedance/seedance-2.5/image-to-video"
REFERENCE = "bytedance/seedance-2.5/reference-to-video"
SPEC = FillSpec("continue", "clip", 2.2, 1.8, "The vendor hands over the bag.")
SHOT: Json = {
    "id": "clip",
    "input": {
        "prompt": "A vendor calls out.",
        "duration": "4",
        "resolution": "720p",
        "aspect_ratio": "9:16",
        "generate_audio": True,
        "image_urls": ["@ref:plate"],
    },
    "expect": {"duration_s": 4, "width": 720, "height": 1280, "fps": 24, "has_audio": True},
    "links": {"shot_id": "g01"},
    "key": "opening",
    "premise": [PREMISES[0]],
    "est_usd": 2.0,
    "out": "media/takes/clip",
    "context": {"size": "wide", "prompt_literals": ["No text on screen."]},
    "shows": {"people": [], "motion": {"action": "calls out"}},
}
# What the document of the request may hold that the reader of a step is not given here.
OLD_SHOT: Json = {
    "joins": [{"id": "cut"}],
    "fixes": "plate",
    "redraws": "other",
    "repairs": {"kind": "extend", "of": "other"},
}


def step_of(**changes: object) -> Step:
    return plan_of(request(**(SHOT | changes)), film_folder=".").steps[0]


class TestTheFrame:
    @pytest.mark.parametrize(
        ("at", "marker"),
        [
            (2.2, "@frame:clip:2.2"),
            (0, "@frame:clip:0"),
            (2.0004, "@frame:clip:2"),
            (10.5, "@frame:clip:10.5"),
        ],
    )
    def test_the_second_is_written_to_three_decimals_without_trailing_zeros(
        self, at: float, marker: str
    ) -> None:
        assert frame_marker("clip", at) == marker


class TestTheEndpoint:
    def test_a_request_that_sends_a_start_frame_keeps_its_endpoint(self) -> None:
        step = step_of(endpoint=I2V, input={"image_url": "@ref:plate", "duration": "4"})

        assert fill_endpoint(step, shipped_models()) == I2V

    @pytest.mark.parametrize("endpoint", [CLIP, REFERENCE])
    def test_one_that_sends_none_goes_to_the_image_to_video_endpoint(self, endpoint: str) -> None:
        assert fill_endpoint(step_of(endpoint=endpoint), shipped_models()) == I2V

    def test_an_endpoint_with_no_such_sibling_is_refused_with_the_reason(self) -> None:
        with pytest.raises(Refusal, match="has no image-to-video endpoint this tool knows"):
            fill_endpoint(step_of(endpoint="vendor/odd/text-to-video"), shipped_models())


RECORD = (
    "For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is "
    "fully referenced.\n\n"
    "integrated_multimodal_description: A vendor stands at a stall. She calls out. The camera "
    "holds a static shot.\n\n"
    "overall_soundscape: A market hum and a scale clinking.\n\n"
    "non_diegetic_music: N/A"
)


class TestTheWordsOfAFill:
    def test_a_prose_master_gives_the_action_what_stays_and_the_literals(self) -> None:
        assert fill_prompt(step_of(), SPEC) == (
            f"The vendor hands over the bag. {UNTOUCHED} No text on screen."
        )

    def test_what_stays_is_named_and_nothing_is_kept_exactly(self) -> None:
        # Research (H3 image-to-video): name what stays untouched, as attributes.
        assert "exactly" not in UNTOUCHED
        assert "faces, hair and clothes" in UNTOUCHED

    def test_a_master_in_the_record_format_keeps_its_first_line_and_sound_fields(self) -> None:
        master = step_of(input={**step_of().input, "prompt": RECORD})

        found = fill_prompt(master, SPEC)

        assert found == (
            "For the target video, at 0.00 seconds into the target video, <Picture 1> (from "
            "[Shot 1]) is fully referenced.\n\n"
            "integrated_multimodal_description: The vendor hands over the bag. "
            f"{UNTOUCHED} No text on screen.\n\n"
            "overall_soundscape: A market hum and a scale clinking.\n\n"
            "non_diegetic_music: N/A"
        )

    def test_a_record_with_the_description_last_ends_with_it(self) -> None:
        only = RECORD.split("\n\noverall_soundscape:")[0]
        master = step_of(input={**step_of().input, "prompt": only})

        assert fill_prompt(master, SPEC).endswith(f"{UNTOUCHED} No text on screen.")


class TestTheInput:
    def test_it_holds_the_action_the_frame_the_duration_and_the_size(self) -> None:
        body = fill_input(step_of(), SPEC, 4, I2V, shipped_schemas())

        assert body == {
            "prompt": f"The vendor hands over the bag. {UNTOUCHED} No text on screen.",
            "image_url": "@frame:clip:2.2",
            "duration": "4",
            "resolution": "720p",
            "aspect_ratio": "auto",
            "generate_audio": False,
        }

    def test_the_old_references_are_gone(self) -> None:
        body = fill_input(step_of(), SPEC, 4, I2V, shipped_schemas())

        assert "image_urls" not in body

    def test_a_number_duration_stays_a_number(self) -> None:
        assert (
            fill_input(step_of(input={"duration": 5}), SPEC, 4, I2V, shipped_schemas())["duration"]
            == 4
        )

    def test_a_cutback_opens_on_the_frame_of_the_earlier_shot(self) -> None:
        spec = FillSpec("cutback", "g00", 1.5, 2, "A wide shot of the alley.")

        assert (
            fill_input(step_of(), spec, 4, I2V, shipped_schemas())["image_url"] == "@frame:g00:1.5"
        )


class TestTheSecondsAsked:
    def test_the_margin_is_added_and_the_sum_is_rounded_up_to_whole_seconds(self) -> None:
        spec = FillSpec("continue", "clip", 2.2, 5.2, "x")

        assert asked_seconds(step_of(), spec, I2V, shipped_schemas(), 1.0) == 7

    def test_a_sum_below_what_the_endpoint_takes_is_raised_to_it(self) -> None:
        assert asked_seconds(step_of(), SPEC, I2V, shipped_schemas(), 1.0) == 4

    def test_a_gap_past_what_the_endpoint_gives_is_refused(self) -> None:
        spec = FillSpec("continue", "clip", 2.2, 40, "x")

        with pytest.raises(Refusal, match="no duration of 40 s"):
            asked_seconds(step_of(), spec, I2V, shipped_schemas(), 1.0)


class TestTheRequest:
    def made(self, **changes: object) -> Json:
        document = request(**(SHOT | OLD_SHOT | changes))
        return fill_request(
            document, step_of(**changes), "clip-fill", I2V, SPEC, 4, shipped_schemas()
        )

    def test_it_is_a_fill_after_the_request_and_waits_for_the_take_it_opens_on(self) -> None:
        made = self.made()

        assert made["id"] == "clip-fill"
        assert made["links"] == {"shot_id": "clip-fill"}
        assert made["endpoint"] == I2V
        assert made["depends_on"] == ["clip"]
        assert made["fills"] == {"after": "clip", "kind": "continue", "seconds": 1.8}

    def test_it_expects_the_length_asked_and_plays_the_seconds_to_cover(self) -> None:
        expect = self.made()["expect"]

        assert expect == {
            "duration_s": 4,
            "window": {"in_s": 0, "out_s": 1.8},
            "width": 720,
            "height": 1280,
            "fps": 24,
            "has_audio": False,
        }

    def test_it_is_a_shot_of_its_own_and_keeps_the_people_but_not_the_motion(self) -> None:
        made = self.made()

        assert made["links"] == {"shot_id": "clip-fill"}
        assert made["shows"] == {"people": []}

    @pytest.mark.parametrize(
        "name", ["key", "joins", "premise", "context", "est_usd", "fixes", "redraws", "repairs"]
    )
    def test_it_drops_what_belongs_to_the_old_shot(self, name: str) -> None:
        assert name not in self.made()

    def test_it_gets_its_own_folder(self) -> None:
        assert self.made()["out"] == "media/takes/clip-fill"

    def test_a_folder_not_named_after_the_request_still_gives_one_beside_it(self) -> None:
        assert self.made(out="media/takes/shared")["out"] == "media/takes/clip-fill"

    def test_the_request_it_follows_is_not_touched(self) -> None:
        document = request(**(SHOT | OLD_SHOT))
        before = repr(document)

        fill_request(document, step_of(), "clip-fill", I2V, SPEC, 4, shipped_schemas())

        assert repr(document) == before


class TestTheNames:
    def test_a_fill_is_named_after_the_shot_it_follows(self) -> None:
        assert new_fill_id([step_of()], step_of()) == "g01-fill"

    def test_a_request_with_no_shot_link_names_it_after_itself(self) -> None:
        bare = step_of(links={})

        assert new_fill_id([bare], bare) == "clip-fill"

    def test_the_next_free_number_follows_when_the_name_is_a_request_id(self) -> None:
        steps = plan_of(
            request(**SHOT), request(id="g01-fill"), request(id="g01-fill-2"), film_folder="."
        ).steps

        assert new_fill_id(steps, steps[0]) == "g01-fill-3"

    def test_a_name_that_is_a_shot_of_another_request_is_taken_too(self) -> None:
        taken = request(id="other", links={"shot_id": "g01-fill"})
        steps = plan_of(request(**SHOT), taken, film_folder=".").steps

        assert new_fill_id(steps, steps[0]) == "g01-fill-2"

    @pytest.mark.parametrize("text", ["", "  "])
    def test_a_fill_needs_an_action(self, text: str) -> None:
        with pytest.raises(Refusal, match="needs the action"):
            require_action(text)

    def test_the_action_is_trimmed(self) -> None:
        assert require_action("  walks off  ") == "walks off"
