"""The shape of a video request comes from the request row of the profile, not from the exporter."""

from __future__ import annotations

import copy
import re

import pytest
from dramakit.catalog import Catalog
from dramakit.profile_values import read_request_shape
from export_docs import LIP_SYNC, Json, MakeSubject, plan_of, request, with_profile
from profile_docs import H3_REQUEST, SEEDANCE_REQUEST

NAMED_IN_PROMPT = re.compile(r"\b(Image|Video|Audio) (\d+)\b")
SENT_AS = {
    "Image": "reference_image_urls",
    "Video": "reference_video_urls",
    "Audio": "reference_audio_urls",
}


def shaped(catalog: Catalog, **changes: object) -> Catalog:
    """The catalog whose generator writes requests as the H3 row does, with some members changed."""
    row = {**copy.deepcopy(H3_REQUEST), **changes}
    request = read_request_shape(row, "the row")
    return with_profile(catalog, "generators", request=request, target_audio_min_s=2)


def unsent(shot: Json) -> list[str]:
    """The references a prompt names by 'Image 1' that its request does not send."""
    sent = shot["input"]
    return [
        f"{kind} {number}"
        for kind, number in NAMED_IN_PROMPT.findall(sent["prompt"])
        if int(number) > len(sent.get(SENT_AS[kind], []))
    ]


@pytest.fixture
def h3_catalog(shipped_catalog: Catalog) -> Catalog:
    return shaped(shipped_catalog)


class TestRequestWrittenAsTheRowSays:
    def test_the_fields_come_in_the_order_the_request_is_written(
        self, make_subject: MakeSubject, h3_catalog: Catalog
    ) -> None:
        shot = request(plan_of(make_subject, catalog=h3_catalog), "s01")

        assert list(shot["input"]) == [
            "prompt",
            "prompt_expansion_mode",
            "reference_image_urls",
            "resolution",
            "duration",
            "aspect_ratio",
        ]

    def test_the_values_are_spelled_as_the_row_says(
        self, make_subject: MakeSubject, h3_catalog: Catalog
    ) -> None:
        sent = request(plan_of(make_subject, catalog=h3_catalog), "s01")["input"]

        assert sent["reference_image_urls"] == ["@ref:harbour-plate"]
        assert sent["prompt_expansion_mode"] == "disabled"
        assert sent["resolution"] == "720P"
        assert sent["duration"] == 6
        assert isinstance(sent["duration"], int)
        assert sent["aspect_ratio"] == "9:16"

    def test_no_audio_switch_is_sent_and_no_sound_is_expected_of_a_generator_without_one(
        self, make_subject: MakeSubject, h3_catalog: Catalog
    ) -> None:
        shot = request(plan_of(make_subject, catalog=h3_catalog), "s01")

        assert "generate_audio" not in shot["input"]
        assert shot["expect"] == {
            "duration_s": 6,
            "fps": 24,
            "window": {"in_s": 1, "out_s": 5},
        }

    def test_the_endpoint_follows_the_references_whatever_the_row_says(
        self, make_subject: MakeSubject, h3_catalog: Catalog
    ) -> None:
        export = plan_of(make_subject, {"assets": []}, catalog=h3_catalog)

        assert request(export, "s02")["endpoint"].endswith("/text-to-video")

    def test_a_shot_is_told_to_use_its_references_by_the_token_of_the_row(
        self, make_subject: MakeSubject, h3_catalog: Catalog
    ) -> None:
        shot = request(plan_of(make_subject, catalog=h3_catalog), "s02")
        prompt = shot["input"]["prompt"]

        assert "comes only from Image 2" in prompt
        assert "@Image" not in prompt
        assert unsent(shot) == []

    def test_the_end_of_the_clip_before_goes_in_the_video_list_of_the_row(
        self, make_subject: MakeSubject, h3_catalog: Catalog
    ) -> None:
        shot = request(plan_of(make_subject, catalog=h3_catalog), "s03")

        assert shot["input"]["reference_video_urls"] == ["@tail:s02:3"]
        assert "Continue after the final moment of Video 1" in shot["input"]["prompt"]
        assert unsent(shot) == []

    def test_a_voice_goes_in_the_audio_list_of_the_row_and_is_named_by_its_token(
        self, make_subject: MakeSubject, h3_catalog: Catalog
    ) -> None:
        shot = request(plan_of(make_subject, LIP_SYNC, catalog=h3_catalog), "s02")

        assert shot["input"]["reference_audio_urls"] == ["@ref:narration_s01"]
        assert "Audio 1 carries the voice of the fisherman" in shot["input"]["prompt"]
        assert "generate_audio" not in shot["input"]
        assert unsent(shot) == []

    def test_every_tier_of_the_plan_is_spelled_as_the_row_says(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        sent = request(plan_of(make_subject, catalog=shaped(shipped_catalog)), "s01")["input"]
        lower = request(
            plan_of(make_subject, catalog=shaped(shipped_catalog, tier="{short}p")), "s01"
        )["input"]

        assert (sent["resolution"], lower["resolution"]) == ("720P", "720p")


class TestAspectFieldOfAnEndpoint:
    def test_an_endpoint_without_the_field_is_sent_no_aspect_ratio(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        aspects = {
            "text_to_video": "aspect_ratio",
            "image_to_video": None,
            "reference_to_video": None,
        }
        catalog = shaped(shipped_catalog, aspects=aspects)

        with_references = request(plan_of(make_subject, catalog=catalog), "s01")
        without = request(plan_of(make_subject, {"assets": []}, catalog=catalog), "s02")

        assert "aspect_ratio" not in with_references["input"]
        assert without["input"]["aspect_ratio"] == "9:16"

    def test_the_field_of_a_text_endpoint_may_be_missing_while_the_other_has_it(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        aspects = {
            "text_to_video": None,
            "image_to_video": None,
            "reference_to_video": "aspect_ratio",
        }
        catalog = shaped(shipped_catalog, aspects=aspects)

        with_references = request(plan_of(make_subject, catalog=catalog), "s01")
        without = request(plan_of(make_subject, {"assets": []}, catalog=catalog), "s02")

        assert with_references["input"]["aspect_ratio"] == "9:16"
        assert "aspect_ratio" not in without["input"]

    def test_the_field_may_carry_another_name(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        aspects = {"text_to_video": "ratio", "image_to_video": None, "reference_to_video": "ratio"}
        catalog = shaped(shipped_catalog, aspects=aspects)

        sent = request(plan_of(make_subject, catalog=catalog), "s01")["input"]

        assert (sent["ratio"], "aspect_ratio" in sent) == ("9:16", False)


class TestAudioSwitch:
    def test_a_generator_with_a_switch_is_asked_for_sound_and_expected_to_have_it(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = shaped(shipped_catalog, audio_flag="with_sound")

        shot = request(plan_of(make_subject, catalog=catalog), "s01")

        assert shot["input"]["with_sound"] is True
        assert shot["expect"]["has_audio"] is True

    def test_a_silent_shot_asks_the_switch_for_none(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = shaped(shipped_catalog, audio_flag="with_sound")

        shot = request(
            plan_of(make_subject, {"shots[0].audio_content": "none"}, catalog=catalog), "s01"
        )

        assert shot["input"]["with_sound"] is False
        assert shot["expect"]["has_audio"] is False


class TestFixedInputs:
    def test_they_come_right_after_the_prompt_in_the_order_of_the_row(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        fixed = {"seed_mode": "free", "prompt_expansion_mode": "disabled"}
        catalog = shaped(shipped_catalog, fixed=fixed)

        shot = request(plan_of(make_subject, catalog=catalog), "s01")

        assert list(shot["input"])[:3] == ["prompt", "seed_mode", "prompt_expansion_mode"]

    def test_a_row_with_none_adds_nothing(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        shot = request(plan_of(make_subject, catalog=shaped(shipped_catalog, fixed={})), "s01")

        assert "prompt_expansion_mode" not in shot["input"]


class TestSeedanceKeepsItsShape:
    def test_the_seedance_row_writes_the_request_the_way_it_was_always_written(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = with_profile(
            shipped_catalog, "generators", request=read_request_shape(SEEDANCE_REQUEST, "row")
        )

        shot = request(plan_of(make_subject, LIP_SYNC, catalog=catalog), "s02")

        assert list(shot["input"]) == [
            "prompt",
            "image_urls",
            "audio_urls",
            "resolution",
            "duration",
            "aspect_ratio",
            "generate_audio",
        ]
        assert shot["input"]["duration"] == "4"
        assert shot["input"]["resolution"] == "720p"
        assert "@Audio1 carries the voice of the fisherman" in shot["input"]["prompt"]
        assert shot["expect"] == {"duration_s": 4, "fps": 24, "has_audio": True}


H3_PACKAGE: Json = {"brief.generator_profile": "h3-max@1", "brief.resolution": "768p"}


class TestTheShippedH3Profile:
    def test_a_shot_with_a_plate_goes_to_the_reference_endpoint_in_the_shape_of_the_row(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, H3_PACKAGE)
        shot = request(export, "s01")

        assert export.problems == ()
        assert shot["endpoint"] == "minimax/h3-max/reference-to-video"
        assert shot["input"] == {
            "prompt": shot["input"]["prompt"],
            "prompt_expansion_mode": "disabled",
            "reference_image_urls": ["@ref:harbour-plate"],
            "resolution": "768P",
            "duration": 6,
            "aspect_ratio": "9:16",
        }
        assert shot["expect"] == {
            "duration_s": 6,
            "fps": 24,
            "window": {"in_s": 1, "out_s": 5},
        }

    def test_a_shot_without_a_picture_goes_to_the_text_endpoint(
        self, make_subject: MakeSubject
    ) -> None:
        shot = request(plan_of(make_subject, {**H3_PACKAGE, "assets": []}), "s02")

        assert shot["endpoint"] == "minimax/h3-max/text-to-video"
        assert not {"reference_image_urls", "reference_video_urls", "reference_audio_urls"} & set(
            shot["input"]
        )

    def test_every_reference_a_prompt_names_is_sent(self, make_subject: MakeSubject) -> None:
        export = plan_of(make_subject, H3_PACKAGE)

        assert [unsent(request(export, shot)) for shot in ("s01", "s02", "s03", "s04")] == [[]] * 4

    def test_the_tiers_of_seedance_are_not_tiers_of_h3_max(self, make_subject: MakeSubject) -> None:
        export = plan_of(make_subject, {**H3_PACKAGE, "brief.resolution": "720p"})

        assert [problem.path for problem in export.problems] == ["brief.resolution"]
        assert export.problems[0].line.startswith(
            "brief.resolution: h3-max makes 480p, 768p, 1080p"
        )

    def test_a_clip_shorter_than_the_window_of_h3_max_is_a_problem_at_the_shot(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {**H3_PACKAGE, "shots[1].planned_s": 1})

        assert "shots[1].planned_s" in [problem.path for problem in export.problems]

    def test_a_clip_that_seedance_makes_longer_than_h3_max_is_a_problem_at_the_shot(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {**H3_PACKAGE, "shots[1].planned_s": 20})

        assert "shots[1].planned_s" in [problem.path for problem in export.problems]
