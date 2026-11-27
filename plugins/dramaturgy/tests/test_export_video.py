"""The video of a plan: one request for each generated shot, with the pictures, the end of the
clip before and the voice that the shot is told to use."""

from __future__ import annotations

import pytest
from catalog_edits import with_generator
from dramakit.catalog import Catalog
from dramakit.profile_values import ReferenceCounts
from export_docs import (
    BLANK_TEXTS,
    LIP_SYNC,
    Json,
    MakeSubject,
    ids,
    plan_of,
    problem_lines,
    problems_at,
    request,
    requests,
    unsent_tokens,
    with_profile,
)
from frame_docs import ON_FRAME

TEXT_TO_VIDEO = "bytedance/seedance-2.5/text-to-video"
REFERENCE_TO_VIDEO = "bytedance/seedance-2.5/reference-to-video"
H3_MAX: Json = {"brief.generator_profile": "h3-max@1", "brief.resolution": "768p"}
H3_PLAIN: Json = {"brief.generator_profile": "h3@1", "brief.resolution": "768p"}
# The fisherman's first line is a voice-over over s01, and shot s02 lip-syncs a later one.
LATER_LINE: Json = {
    **LIP_SYNC,
    "narration": lambda old: [
        {**old[0], "shot_id": "s01", "delivery_mode": "voice_over"},
        {**old[0], "id": "narration_s02"},
    ],
}
SAMPLE_WORDS = (
    "Audio 2 is a sample of the voice of the fisherman, for its timbre only; "
    "do not speak its words."
)


def two_lines(first_s: float, second_s: float) -> Json:
    """Edits that give shot s02 a second lip-sync line of the fisherman after the first."""
    return {
        "narration": lambda old: [
            {**old[0], "est_duration_s": first_s},
            {**old[0], "id": "narration_s02", "est_duration_s": second_s},
        ],
    }


def with_limits(catalog: Catalog, **changes: int) -> Catalog:
    limits = {"images": 30, "videos": 10, "audios": 10, "files": 50, **changes}
    return with_profile(catalog, "generators", reference_counts=ReferenceCounts(**limits))


def sounds_on_s01(*intents: str | None) -> Json:
    """Edits that give shot s01 one ambience cue for the video model to make for each intent."""
    cues = [
        {"id": f"cue_{n}", "kind": "ambience", "source": "generate", "shot_id": "s01", "intent": i}
        for n, i in enumerate(intents)
    ]
    return {"audio_cues": lambda old: [*old, *cues]}


def prompt_of_s01(make_subject: MakeSubject, edits: Json) -> str:
    return str(request(plan_of(make_subject, edits), "s01")["input"]["prompt"])


class TestVideoRequest:
    def test_a_generated_shot_with_a_plate_is_made_from_the_plate(
        self, make_subject: MakeSubject
    ) -> None:
        shot = request(plan_of(make_subject), "s01")
        assert shot["kind"] == "video"
        assert shot["endpoint"] == REFERENCE_TO_VIDEO
        assert list(shot["input"]) == [
            "prompt",
            "image_urls",
            "resolution",
            "duration",
            "aspect_ratio",
            "generate_audio",
        ]
        assert shot["input"]["image_urls"] == ["@ref:harbour-plate"]
        assert shot["input"]["resolution"] == "720p"
        assert shot["input"]["duration"] == "6"
        assert shot["input"]["aspect_ratio"] == "9:16"
        assert shot["input"]["generate_audio"] is True
        assert shot["depends_on"] == ["harbour-plate"]

    def test_the_request_says_what_the_clip_has_to_be_so_that_a_fetch_can_be_checked(
        self, make_subject: MakeSubject
    ) -> None:
        shot = request(plan_of(make_subject), "s01")
        assert shot["expect"] == {
            "duration_s": 6,
            "fps": 24,
            "has_audio": True,
            "window": {"in_s": 1, "out_s": 5},
        }
        assert shot["links"] == {"shot_id": "s01"}

    @pytest.mark.parametrize(
        ("shot_id", "priority"), [("s01", 1), ("s02", 2), ("s03", 2), ("s04", 2)]
    )
    def test_the_priority_follows_how_much_the_shot_matters(
        self, make_subject: MakeSubject, shot_id: str, priority: int
    ) -> None:
        assert request(plan_of(make_subject), shot_id)["priority"] == priority

    @pytest.mark.parametrize(("criticality", "priority"), [("must", 1), ("should", 2), ("may", 3)])
    def test_every_criticality_has_its_priority(
        self, make_subject: MakeSubject, criticality: str, priority: int
    ) -> None:
        export = plan_of(make_subject, {"shots[1].criticality": criticality})
        assert request(export, "s02")["priority"] == priority

    def test_a_shot_waits_for_every_plate_it_takes_in_the_order_it_takes_them(
        self, make_subject: MakeSubject
    ) -> None:
        shot = request(plan_of(make_subject), "s02")
        assert shot["input"]["image_urls"] == ["@ref:harbour-plate", "@ref:fisherman-ref"]
        assert shot["depends_on"] == ["harbour-plate", "fisherman-ref"]

    def test_a_shot_without_any_picture_is_made_from_words(self, make_subject: MakeSubject) -> None:
        shot = request(plan_of(make_subject, {"assets": []}), "s02")
        assert shot["endpoint"] == TEXT_TO_VIDEO
        assert "image_urls" not in shot["input"]
        assert "depends_on" not in shot

    def test_shots_are_requested_in_the_order_they_play(self, make_subject: MakeSubject) -> None:
        export = plan_of(make_subject, {"shots[0].order": 2, "shots[1].order": 1})
        assert [each for each in ids(export) if each.startswith("s0")] == [
            "s02",
            "s01",
            "s03",
            "s04",
        ]

    @pytest.mark.parametrize("shot_id", ["s01", "s02", "s03", "s04"])
    def test_the_prompt_names_only_references_the_request_sends(
        self, make_subject: MakeSubject, shot_id: str
    ) -> None:
        assert unsent_tokens(request(plan_of(make_subject), shot_id)) == []


class TestSound:
    @pytest.mark.parametrize(("audio_content", "wanted"), [("none", False), ("ambience", True)])
    def test_the_generator_makes_the_sound_unless_the_shot_is_silent(
        self, make_subject: MakeSubject, audio_content: str, wanted: bool
    ) -> None:
        export = plan_of(make_subject, {"shots[1].audio_content": audio_content})
        shot = request(export, "s02")
        assert shot["input"]["generate_audio"] is wanted
        assert shot["expect"]["has_audio"] is wanted

    def test_a_silent_shot_of_the_example_is_the_continuous_one(
        self, make_subject: MakeSubject
    ) -> None:
        shot = request(plan_of(make_subject), "s03")
        assert shot["input"]["generate_audio"] is False
        assert shot["expect"]["has_audio"] is False

    def test_the_sound_cues_of_a_shot_are_what_its_prompt_says_is_heard(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of_s01(make_subject, sounds_on_s01("rope scraping on stone", "gulls"))
        assert (
            "Audio: rope scraping on stone; gulls, no music; "
            "nobody speaks and every mouth stays closed." in prompt
        )

    @pytest.mark.parametrize("intent", BLANK_TEXTS)
    def test_a_cue_with_no_words_leaves_the_prompt_as_if_it_were_not_there(
        self, make_subject: MakeSubject, intent: str
    ) -> None:
        blank = prompt_of_s01(make_subject, sounds_on_s01(intent))
        assert blank == prompt_of_s01(make_subject, sounds_on_s01(None))
        assert (
            "Audio: the natural ambience of the setting, no music; "
            "nobody speaks and every mouth stays closed." in blank
        )

    def test_a_cue_with_no_words_does_not_hide_the_one_beside_it(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of_s01(make_subject, sounds_on_s01("   ", "wind in the rigging"))
        assert (
            "Audio: wind in the rigging, no music; "
            "nobody speaks and every mouth stays closed." in prompt
        )


class TestFrame:
    def test_a_size_of_the_brief_asks_for_the_tier_of_its_short_side(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"brief.resolution": "1080x1920"})
        assert request(export, "s01")["input"]["resolution"] == "1080p"

    @pytest.mark.parametrize(
        ("edits", "message"),
        [
            (
                {"brief.resolution": "2160p"},
                "brief.resolution: seedance-2.5 makes 480p, 720p, 1080p, and the brief asks for "
                "2160p",
            ),
            (
                {"brief.aspect_ratio": "5:4"},
                "brief.aspect_ratio: seedance-2.5 makes 21:9, 16:9, 4:3, 1:1, 3:4, 9:16, and the "
                "brief asks for 5:4",
            ),
        ],
        ids=["tier", "ratio"],
    )
    def test_a_frame_the_generator_does_not_make_is_a_problem_at_the_brief(
        self, make_subject: MakeSubject, edits: Json, message: str
    ) -> None:
        assert message in problem_lines(plan_of(make_subject, edits))

    def test_a_resolution_that_is_no_tier_and_no_size_is_a_problem_at_the_brief(
        self, make_subject: MakeSubject
    ) -> None:
        (line,) = problem_lines(plan_of(make_subject, {"brief.resolution": "4K"}))
        assert line.startswith("brief.resolution: ")
        assert "'4K'" in line

    def test_no_shot_is_requested_while_the_frame_is_wrong(self, make_subject: MakeSubject) -> None:
        export = plan_of(make_subject, {"brief.resolution": "2160p"})
        assert not any(each.startswith("s0") for each in ids(export))


class TestClipWindow:
    @pytest.mark.parametrize(
        ("seconds", "asked", "window"),
        [
            (4, 6, {"in_s": 1, "out_s": 5}),
            (12, 14, {"in_s": 1, "out_s": 13}),
            (29, 30, {"in_s": 0, "out_s": 29}),
            (30, 30, None),
        ],
    )
    def test_a_shot_inside_the_clip_window_asks_for_its_length_and_its_handles(
        self, make_subject: MakeSubject, seconds: int, asked: int, window: dict[str, int] | None
    ) -> None:
        shot = request(plan_of(make_subject, {"shots[0].planned_s": seconds}), "s01")
        assert shot["input"]["duration"] == str(asked)
        assert shot["expect"]["duration_s"] == asked
        assert shot["expect"].get("window") == window

    @pytest.mark.parametrize("seconds", [3, 31, 60])
    def test_a_shot_outside_the_clip_window_is_a_problem_at_its_length(
        self, make_subject: MakeSubject, seconds: int
    ) -> None:
        export = plan_of(make_subject, {"shots[0].planned_s": seconds})
        assert problem_lines(export) == [
            f"shots[0].planned_s: {seconds} s is outside the 4 to 30 s that seedance-2.5 makes "
            "in one clip"
        ]

    def test_the_other_shots_are_still_requested_when_one_cannot_be(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"shots[0].planned_s": 3})
        assert [each for each in ids(export) if each.startswith("s0")] == ["s02", "s03", "s04"]


class TestContinuation:
    def test_a_continuous_shot_takes_the_last_seconds_of_the_clip_it_continues(
        self, make_subject: MakeSubject
    ) -> None:
        shot = request(plan_of(make_subject), "s03")
        assert shot["input"]["video_urls"] == ["@tail:s02:3"]
        assert shot["depends_on"] == ["harbour-plate", "fisherman-ref", "s02"]
        assert "Continue after the final moment of @Video1" in shot["input"]["prompt"]

    def test_the_tail_is_as_long_as_the_profile_says(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = with_profile(shipped_catalog, "generators", continuation_tail_s=2.5)
        shot = request(plan_of(make_subject, catalog=catalog), "s03")
        assert shot["input"]["video_urls"] == ["@tail:s02:2.5"]

    def test_a_cut_takes_no_video(self, make_subject: MakeSubject) -> None:
        assert "video_urls" not in request(plan_of(make_subject), "s02")["input"]

    @pytest.mark.parametrize(
        ("edits", "place", "message"),
        [
            (
                {"shots[2].continuity_from": None},
                "shots[2].continuity_from",
                "a continuous shot names the shot it continues from",
            ),
            (
                {"shots[2].continuity_from": "s04"},
                "shots[2].continuity_from",
                "s04 has no generated clip before this shot to take the end of",
            ),
            (
                {"shots[2].continuity_from": "s99"},
                "shots[2].continuity_from",
                "s99 has no generated clip before this shot to take the end of",
            ),
            (
                {"shots[0].transition": "continuous", "shots[0].continuity_from": "s02"},
                "shots[0].continuity_from",
                "s02 has no generated clip before this shot to take the end of",
            ),
        ],
        ids=["names nothing", "a later shot", "a shot the package lacks", "the first shot"],
    )
    def test_a_continuation_with_no_clip_to_take_is_a_problem_at_the_shot(
        self, make_subject: MakeSubject, edits: Json, place: str, message: str
    ) -> None:
        assert problem_lines(plan_of(make_subject, edits)) == [f"{place}: {message}"]

    def test_a_shot_that_continues_from_a_shot_that_could_not_be_made_says_so(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"shots[1].planned_s": 3})
        assert problems_at(export, "shots[2]") == [
            "shots[2].continuity_from: s02 could not be made, so the end of its clip is missing"
        ]


class TestVoice:
    def test_a_lip_sync_shot_is_sent_the_voice_that_was_made_for_it(
        self, make_subject: MakeSubject
    ) -> None:
        shot = request(plan_of(make_subject, LIP_SYNC), "s02")
        assert shot["input"]["audio_urls"] == ["@ref:narration_s01"]
        assert shot["depends_on"] == ["harbour-plate", "fisherman-ref", "narration_s01"]
        assert shot["input"]["generate_audio"] is True
        assert "@Audio1 carries the voice of the fisherman" in shot["input"]["prompt"]

    def test_the_speech_comes_before_the_video_that_takes_it(
        self, make_subject: MakeSubject
    ) -> None:
        order = ids(plan_of(make_subject, LIP_SYNC))
        assert order.index("narration_s01") < order.index("s02")

    def test_a_lip_sync_shot_without_a_line_to_sync_is_a_problem_at_the_shot(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"shots[1].audio_content": "speech_lipsync"})
        assert problems_at(export, "shots[1]") == [
            "shots[1].audio_content: a lip-sync shot needs a narration line of the shot in "
            "lip_sync delivery"
        ]

    def test_a_voice_over_line_of_the_shot_is_not_a_line_to_sync(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**LIP_SYNC, "narration[0].delivery_mode": "voice_over"}
        (line,) = problems_at(plan_of(make_subject, edits), "shots[1]")
        assert line.startswith("shots[1].audio_content: a lip-sync shot needs a narration line")

    def test_a_voice_with_no_picture_beside_it_is_sent_all_the_same(
        self, make_subject: MakeSubject
    ) -> None:
        # Whether the generator takes a voice alone is open, so SHT-038 warns and the export sends.
        export = plan_of(make_subject, {**LIP_SYNC, "assets": []})
        shot = request(export, "s02")
        assert export.problems == ()
        assert shot["input"]["audio_urls"] == ["@ref:narration_s01"]
        assert "image_urls" not in shot["input"]

    @pytest.mark.parametrize("seconds", [1.8, 3.2, 30.2])
    def test_a_voice_inside_the_limits_of_the_generator_is_sent(
        self, make_subject: MakeSubject, seconds: float
    ) -> None:
        export = plan_of(make_subject, {**LIP_SYNC, "narration[0].est_duration_s": seconds})
        assert export.problems == ()

    def test_a_voice_shorter_than_the_generator_takes_is_a_problem_at_the_line(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {**LIP_SYNC, "narration[0].est_duration_s": 1.2})
        assert problems_at(export, "narration[0]") == [
            "narration[0].est_duration_s: the line runs about 1.2 s, and seedance-2.5 takes a "
            "voice of 1.8 s at least"
        ]

    def test_a_measured_voice_is_held_to_the_floor_over_its_estimate(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**LIP_SYNC, "narration[0].measured_duration_s": 1.567}
        export = plan_of(make_subject, edits)
        assert problems_at(export, "narration[0]") == [
            "narration[0].measured_duration_s: the line runs about 1.567 s, and seedance-2.5 "
            "takes a voice of 1.8 s at least"
        ]

    def test_voices_that_together_run_longer_than_the_cap_are_a_problem_at_the_shot(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {**LIP_SYNC, **two_lines(20, 12)})
        assert problems_at(export, "shots[1]") == [
            "shots[1].audio_content: the voices run about 32 s together, and seedance-2.5 takes "
            "30.2 s at most"
        ]

    def test_a_line_whose_duration_is_not_estimated_is_not_counted(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {**LIP_SYNC, "narration[0].est_duration_s": None})
        assert export.problems == ()


class TestVoiceSample:
    """H3 Max is sent one sample of each speaking character's voice once it speaks a line itself."""

    def test_a_shot_of_a_later_line_is_sent_the_first_line_as_a_sample_of_the_voice(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        speaking = with_generator(shipped_catalog, "h3-max", speech_audio=True)
        export = plan_of(make_subject, {**LATER_LINE, **H3_MAX}, catalog=speaking)

        shot = request(export, "s02")
        prompt = shot["input"]["prompt"]
        assert export.problems == ()
        assert shot["endpoint"] == "minimax/h3-max/reference-to-video"
        assert shot["input"]["reference_audio_urls"] == ["@ref:narration_s02", "@ref:narration_s01"]
        assert "Audio 1 carries the voice of the fisherman; preserve its spoken" in prompt
        assert SAMPLE_WORDS in prompt

    def test_a_shot_of_the_first_line_sends_that_voice_once(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        speaking = with_generator(shipped_catalog, "h3-max", speech_audio=True)
        shot = request(plan_of(make_subject, {**LIP_SYNC, **H3_MAX}, catalog=speaking), "s02")

        assert shot["input"]["reference_audio_urls"] == ["@ref:narration_s01"]
        assert "a sample of the voice" not in shot["input"]["prompt"]

    def test_plain_h3_is_sent_no_sample(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        # Plain H3 makes 5 s at least, so the shot is lengthened to be made at all.
        speaking = with_generator(shipped_catalog, "h3", speech_audio=True)
        edits = {**LATER_LINE, **H3_PLAIN, "shots[1].planned_s": 5}
        shot = request(plan_of(make_subject, edits, catalog=speaking), "s02")

        assert shot["input"]["reference_audio_urls"] == ["@ref:narration_s02"]
        assert "a sample of the voice" not in shot["input"]["prompt"]

    def test_the_shipped_h3_max_sends_the_voice_as_target_audio_and_no_sample(
        self, make_subject: MakeSubject
    ) -> None:
        shot = request(plan_of(make_subject, {**LATER_LINE, **H3_MAX, "assets": []}), "s02")

        assert shot["input"]["target_audio_url"] == "@ref:narration_s02"
        assert "reference_audio_urls" not in shot["input"]

    @pytest.mark.parametrize("seconds", [None, 1.5, 12.0])
    def test_a_sample_that_may_not_fit_is_left_out_and_the_shot_is_made(
        self, make_subject: MakeSubject, shipped_catalog: Catalog, seconds: float | None
    ) -> None:
        # Unknown, under the 2 s H3 Max takes, or over 15 s together with the 3.2 s line.
        speaking = with_generator(shipped_catalog, "h3-max", speech_audio=True)
        edits = {**LATER_LINE, **H3_MAX, "narration[0].est_duration_s": seconds}
        export = plan_of(make_subject, edits, catalog=speaking)

        assert export.problems == ()
        assert request(export, "s02")["input"]["reference_audio_urls"] == ["@ref:narration_s02"]


class TestReferenceLimits:
    def test_more_pictures_than_the_generator_takes_is_a_problem_at_the_shot(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        export = plan_of(make_subject, catalog=with_limits(shipped_catalog, images=1))
        assert problems_at(export, "shots[1]") == [
            "shots[1]: the shot sends 2 picture references, and seedance-2.5 takes 1"
        ]

    def test_more_voices_than_the_generator_takes_is_a_problem_at_the_shot(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        both = {**LIP_SYNC, **two_lines(3, 4)}
        export = plan_of(make_subject, both, catalog=with_limits(shipped_catalog, audios=1))
        assert problems_at(export, "shots[1]") == [
            "shots[1]: the shot sends 2 voice references, and seedance-2.5 takes 1"
        ]

    def test_more_files_in_all_than_the_generator_takes_is_a_problem_at_the_shot(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        export = plan_of(make_subject, catalog=with_limits(shipped_catalog, files=1))
        assert problems_at(export, "shots[1]") == [
            "shots[1]: the shot sends 2 reference files, and seedance-2.5 takes 1"
        ]

    def test_references_at_the_limit_are_sent(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        export = plan_of(make_subject, catalog=with_limits(shipped_catalog, images=2, files=3))
        assert export.problems == ()
        assert len(requests(export)) == 8


class TestThePremiseOfATake:
    def test_the_take_names_the_premise_classes_of_its_shot_in_their_order(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"shots[1].premise": ["strike_break", "reflection"]})

        assert request(export, "s02")["premise"] == ["strike_break", "reflection"]

    def test_a_shot_with_no_premise_class_writes_none(self, make_subject: MakeSubject) -> None:
        export = plan_of(make_subject, {"shots[1].premise": ["reflection"]})

        assert [each["id"] for each in requests(export) if "premise" in each] == ["s02"]

    def test_the_frame_of_a_shot_with_a_premise_class_names_none(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**ON_FRAME, "shots[1].premise": ["body_part_closeup"]}

        assert "premise" not in request(plan_of(make_subject, edits), "frame-1")
