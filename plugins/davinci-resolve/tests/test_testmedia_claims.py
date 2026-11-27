"""The claims of a clip kind: what a finished file must say, and how a deviation is worded."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from dvrkit.testmedia_facts import AudioFacts, claim_problems
from dvrkit.testmedia_kinds import AIGC_KEY, AUDIO_OFFSET_TOLERANCE_S, KINDS, Scale
from testmedia_fakes import (
    facts_of,
    plan_for,
    probe_document,
    problems_of,
    with_audio,
    with_tags,
    with_video,
    without_audio,
)

NAMES = [kind.name for kind in KINDS]
PLAIN = plan_for("plain-24n1")
DOC = probe_document(PLAIN)


class TestKeepingTheClaimsOfAKind:
    @pytest.mark.parametrize("name", NAMES)
    def test_a_clip_that_is_as_promised_has_no_problems(self, name: str) -> None:
        assert problems_of(probe_document(plan_for(name)), name) == []

    @pytest.mark.parametrize("name", NAMES)
    def test_it_holds_at_full_size_too(self, name: str) -> None:
        plan = plan_for(name, Scale.FULL)

        assert claim_problems(facts_of(probe_document(plan)), plan.expected()) == []

    @pytest.mark.parametrize(
        ("change", "message"),
        [
            (dict(codec_name="hevc"), "video codec is 'hevc', expected 'h264'"),
            (dict(profile="Main"), "profile is 'Main', expected 'High'"),
            (dict(pix_fmt="yuv444p"), "pixel format is 'yuv444p', expected 'yuv420p'"),
            (dict(width=145), "width is 145, expected 144"),
            (dict(height=257), "height is 257, expected 256"),
            (dict(nb_frames="26"), "frames in the container is 26, expected 25"),
            (dict(nb_read_frames="24"), "decoded frames is 24, expected 25"),
            (dict(r_frame_rate="25/1"), "r_frame_rate is '25/1', expected '24/1'"),
            (dict(avg_frame_rate="9600/401"), "avg_frame_rate is '9600/401', expected '24/1'"),
            (
                dict(
                    color_range="tv",
                    color_space="bt709",
                    color_transfer="bt709",
                    color_primaries="bt709",
                ),
                "colour tags is ('tv', 'bt709', 'bt709', 'bt709'), expected None",
            ),
            (
                dict(sample_aspect_ratio="1665:1664"),
                "the pixels are not square: sample aspect ratio 1665:1664",
            ),
        ],
    )
    def test_each_difference_in_the_picture_is_one_problem_with_a_clear_message(
        self, change: dict[str, Any], message: str
    ) -> None:
        assert problems_of(with_video(DOC, **change)) == [message]

    @pytest.mark.parametrize("ratio", ["1:1", "0:1", "N/A"])
    def test_the_ways_ffprobe_says_square_pixels_are_all_accepted(self, ratio: str) -> None:
        assert problems_of(with_video(DOC, sample_aspect_ratio=ratio)) == []

    def test_two_differences_are_two_problems_in_a_fixed_order(self) -> None:
        problems = problems_of(with_video(DOC, codec_name="hevc", width=1, nb_frames="2"))

        assert [problem.split(" is ")[0] for problem in problems] == [
            "video codec",
            "width",
            "frames in the container",
        ]

    def test_a_sound_that_should_not_be_there_is_a_problem(self) -> None:
        assert problems_of(probe_document(plan_for("plain-24n1")), "silent") == [
            "there is a sound stream, expected none"
        ]

    def test_a_sound_that_is_missing_is_a_problem(self) -> None:
        assert problems_of(without_audio(DOC)) == ["there is no sound stream, expected one"]

    @pytest.mark.parametrize(
        ("change", "message"),
        [
            (dict(codec_name="mp3"), "audio codec is 'mp3', expected 'aac'"),
            (dict(sample_rate="44100"), "audio rate is 44100, expected 48000"),
            (dict(channels=1), "audio channels is 1, expected 2"),
        ],
    )
    def test_each_difference_in_the_sound_is_one_problem(
        self, change: dict[str, Any], message: str
    ) -> None:
        assert problems_of(with_audio(DOC, **change)) == [message]

    @pytest.mark.parametrize(
        ("kind", "offset", "ok"),
        [
            ("plain-24n1", 0.0249, True),
            ("plain-24n1", -0.0249, True),
            ("plain-24n1", 0.0251, False),
            ("plain-24n1", -0.0251, False),
            ("audio-long", 0.199 + 0.0249, True),
            ("audio-long", 0.199 - 0.0249, True),
            ("audio-long", 0.199 + 0.0251, False),
            ("audio-long", 0.199 - 0.0251, False),
            ("audio-short", -0.087 + 0.0249, True),
            ("audio-short", -0.087 - 0.0251, False),
        ],
    )
    def test_the_sound_may_be_off_by_a_little_less_than_one_audio_frame(
        self, kind: str, offset: float, ok: bool
    ) -> None:
        document = probe_document(plan_for(kind))
        picture = float(document["streams"][0]["duration"])
        shifted = with_audio(document, duration=f"{picture + offset:.6f}")

        assert (problems_of(shifted, kind) == []) is ok

    def test_a_sound_exactly_at_the_tolerance_is_still_in_step(self) -> None:
        sound = AudioFacts("aac", 48000, 2, AUDIO_OFFSET_TOLERANCE_S)
        facts = replace(facts_of(DOC), seconds=0.0, audio=sound)

        assert claim_problems(facts, PLAIN.expected()) == []

    def test_a_wrong_sound_length_says_how_far_off_it_is(self) -> None:
        document = probe_document(plan_for("audio-long"))
        picture = float(document["streams"][0]["duration"])
        shifted = with_audio(document, duration=f"{picture:.6f}")

        assert problems_of(shifted, "audio-long") == [
            "the sound runs +0.000 s against the picture, expected +0.199 s within 0.025 s"
        ]

    @pytest.mark.parametrize(
        ("average", "ok"),
        [
            ("2394/100", True),
            ("2387/100", True),
            ("2397/100", True),
            ("2386/100", False),
            ("2398/100", False),
            ("24/1", False),
            ("0/0", False),
            ("junk", False),
        ],
    )
    def test_the_drifting_clip_must_average_inside_the_measured_band(
        self, average: str, ok: bool
    ) -> None:
        document = with_video(probe_document(plan_for("drift")), avg_frame_rate=average)

        assert (problems_of(document, "drift") == []) is ok

    def test_a_drifting_clip_that_does_not_drift_says_what_band_it_missed(self) -> None:
        document = with_video(probe_document(plan_for("drift")), avg_frame_rate="24/1")

        assert problems_of(document, "drift") == [
            "avg_frame_rate is '24/1' (24.0000 fps), expected 23.87 to 23.97 fps"
        ]

    def test_claims_that_say_nothing_of_the_average_rate_accept_any(self) -> None:
        silent = replace(PLAIN.expected(), avg_frame_rate=None, avg_fps_range=None)

        assert claim_problems(facts_of(with_video(DOC, avg_frame_rate="9600/401")), silent) == []

    def test_a_steady_clip_must_average_exactly_its_nominal_rate(self) -> None:
        document = with_video(DOC, avg_frame_rate="2394/100")

        assert problems_of(document) == ["avg_frame_rate is '2394/100', expected '24/1'"]

    def test_the_aigc_tag_must_be_there_with_its_value(self) -> None:
        document = probe_document(plan_for("aigc-tag"))
        tags = dict(document["format"]["tags"])

        assert problems_of(document, "aigc-tag") == []
        assert problems_of(with_tags(document, {**tags, AIGC_KEY: "{}"}), "aigc-tag") == [
            "the container tag AIGC is missing or has another value"
        ]
        assert problems_of(with_tags(document, {}), "aigc-tag") == [
            "the container tag AIGC is missing or has another value"
        ]

    def test_other_kinds_may_carry_extra_tags(self) -> None:
        assert problems_of(with_tags(DOC, {"AIGC": "{}", "x": "y"})) == []

    def test_a_damaged_clip_must_decode_fewer_frames_than_it_claims(self) -> None:
        document = probe_document(plan_for("damaged"))

        assert problems_of(document, "damaged") == []
        assert problems_of(with_video(document, nb_read_frames="25"), "damaged") == [
            "all 25 frames decode, expected a cut-off file"
        ]
        assert problems_of(with_video(document, nb_read_frames="26"), "damaged") == [
            "all 25 frames decode, expected a cut-off file"
        ]
        assert problems_of(with_video(document, nb_read_frames="0"), "damaged") == []

    @pytest.mark.parametrize("facts", [None, "x", {}, 5])
    def test_facts_that_are_not_facts_are_a_caller_error(self, facts: object) -> None:
        with pytest.raises(ValueError, match="facts must be a ClipFacts"):
            claim_problems(facts, PLAIN.expected())  # type: ignore[arg-type]

    @pytest.mark.parametrize("expected", [None, "x", {}, 5])
    def test_claims_that_are_not_claims_are_a_caller_error(self, expected: object) -> None:
        with pytest.raises(ValueError, match="expected must be a Expected"):
            claim_problems(facts_of(DOC), expected)  # type: ignore[arg-type]
