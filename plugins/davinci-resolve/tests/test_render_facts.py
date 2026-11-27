"""The facts a render is judged by: names, rates, timeline facts, sizes and the master check."""

from __future__ import annotations

import json
import re
import time
from dataclasses import replace
from datetime import datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from dvrkit.deliver import (
    UNSET_COLOUR,
    ColourTags,
    DeliveryError,
)
from dvrkit.errors import ResolveError
from dvrkit.render_facts import (
    MAX_NAME_LENGTH,
    MEASURED_OUTPUT_SPACE,
    SCENE_OUTPUT_SPACE,
    check_master,
    default_name,
    describe_facts,
    describe_size,
    estimate_size,
    exact_rate,
    expected_sound_samples,
    fact_finding,
    facts_as_dict,
    master_spec,
    probe_finding,
    shown,
    slugify,
)
from dvrkit.renders import NAME_PATTERN
from dvrkit.sizes import GIB, MIB
from dvrkit.timecode import NTSC_TOLERANCE
from render_docs import MASTER_COLOUR, codes_of, good_master, master, timeline_facts

HOSTILE = ["\x00", "\x1b[31m", "a\nb", "\U0000202e", "\ud800", "../../x", "$(rm -rf /)", "a" * 5000]
NOT_NUMBERS: list[Any] = [True, False, None, "30", float("nan"), float("inf"), -1.0, 0.0, 0]


class TestSlug:
    @pytest.mark.parametrize(
        ("text", "slug"),
        [
            ("cut", "cut"),
            ("My Reel v2", "My_Reel_v2"),
            ("a--b", "a--b"),
            ("a__b", "a__b"),
            ("  spaced  ", "spaced"),
            ("café", "cafe"),
            ("Ünïcödé", "Unicode"),
            ("a/b\\c:d", "a_b_c_d"),
            ("../etc", "etc"),
            ("-leading", "leading"),
            ("trailing-", "trailing"),
            ("_x_", "x"),
            ("tab\tand\nnewline", "tab_and_newline"),
            ("\U0000ff57\U0000ff49\U0000ff44\U0000ff45", "wide"),
            ("emoji \U0001f3ac cut", "emoji_cut"),
            ("Фильм", ""),
            ("", ""),
            ("!!!", ""),
        ],
    )
    def test_only_letters_digits_and_separators_stay(self, text: str, slug: str) -> None:
        assert slugify(text) == slug

    @pytest.mark.parametrize("text", HOSTILE)
    def test_whatever_the_name_the_slug_holds_only_letters_digits_and_separators(
        self, text: str
    ) -> None:
        assert re.fullmatch(r"[A-Za-z0-9_-]*", slugify(text))

    @pytest.mark.parametrize("value", [None, 5, b"cut", ["cut"]])
    def test_a_text_is_required(self, value: Any) -> None:  # noqa: ANN401
        with pytest.raises(ValueError, match="text to slug must be a string"):
            slugify(value)


class TestDefaultName:
    def test_it_is_the_slug_and_the_local_time(self) -> None:
        assert default_name("My Reel", datetime(2026, 10, 19, 12, 30, 45).timestamp()) == (
            "My_Reel_20261019-123045"
        )

    def test_a_name_with_nothing_to_keep_falls_back_to_a_word(self) -> None:
        assert default_name("Фильм", datetime(2026, 1, 2, 3, 4, 5).timestamp()) == (
            "timeline_20260102-030405"
        )

    def test_the_limit_of_the_renderer_is_the_limit_here(self) -> None:
        assert NAME_PATTERN.fullmatch("a" * MAX_NAME_LENGTH)
        assert not NAME_PATTERN.fullmatch("a" * (MAX_NAME_LENGTH + 1))

    def test_a_long_timeline_name_is_cut_so_that_the_whole_name_has_exactly_the_most_allowed(
        self,
    ) -> None:
        name = default_name("a" * 500, datetime(2026, 10, 19, 12, 30, 45).timestamp())

        assert name == "a" * 84 + "_20261019-123045"
        assert len(name) == MAX_NAME_LENGTH

    def test_a_cut_that_ends_on_a_separator_does_not_leave_it_hanging(self) -> None:
        name = default_name(
            "a" * 83 + "_" + "b" * 50, datetime(2026, 10, 19, 12, 30, 45).timestamp()
        )

        assert name == "a" * 83 + "_20261019-123045"

    @pytest.mark.parametrize("text", HOSTILE)
    def test_whatever_the_timeline_is_called_the_renderer_takes_the_name(self, text: str) -> None:
        assert NAME_PATTERN.fullmatch(
            default_name(text, datetime(2026, 10, 19, 12, 30, 45).timestamp())
        )

    @pytest.mark.parametrize("now", [True, None, "1", float("nan"), float("inf"), -float("inf")])
    def test_a_time_that_is_no_number_is_refused(self, now: Any) -> None:  # noqa: ANN401
        with pytest.raises(ValueError, match="must be a finite number of seconds"):
            default_name("cut", now)

    def test_a_time_no_date_can_hold_is_refused(self) -> None:
        with pytest.raises(ValueError, match="cannot date a name"):
            default_name("cut", 1e20)

    @pytest.mark.parametrize("error", [OverflowError, OSError, ValueError])
    def test_whatever_the_platform_says_of_a_date_it_cannot_make_is_named(
        self, monkeypatch: pytest.MonkeyPatch, error: type[Exception]
    ) -> None:
        def refuse(seconds: float) -> time.struct_time:
            raise error("no such date")

        monkeypatch.setattr(time, "localtime", refuse)

        with pytest.raises(ValueError, match=r"cannot date a name with 5\.0 seconds: no such date"):
            default_name("cut", 5.0)


class TestExactRate:
    @pytest.mark.parametrize(
        ("stated", "exact"),
        [
            (24.0, Fraction(24)),
            (25.0, Fraction(25)),
            (30.0, Fraction(30)),
            (60.0, Fraction(60)),
            (23.976, Fraction(24000, 1001)),
            (29.97, Fraction(30000, 1001)),
            (59.94, Fraction(60000, 1001)),
            (47.952, Fraction(48000, 1001)),
            (119.88, Fraction(120000, 1001)),
            (14.985, Fraction(15000, 1001)),
            (23.98, Fraction(1199, 50)),
            (24.5, Fraction(49, 2)),
            (0.5, Fraction(1, 2)),
            (0.4, Fraction(2, 5)),
            (1000.0, Fraction(1000)),
            (7, Fraction(7)),
        ],
    )
    def test_a_stated_ntsc_rate_is_the_fraction_it_stands_for(
        self, stated: float, exact: Fraction
    ) -> None:
        assert exact_rate(stated) == exact

    def test_the_gap_that_still_counts_as_ntsc_is_the_tolerance(self) -> None:
        ntsc = float(Fraction(24000, 1001))

        assert exact_rate(ntsc + NTSC_TOLERANCE * 0.9) == Fraction(24000, 1001)
        assert exact_rate(ntsc + NTSC_TOLERANCE * 1.1) != Fraction(24000, 1001)

    @pytest.mark.parametrize("rate", NOT_NUMBERS)
    def test_a_rate_that_is_no_positive_number_is_refused(self, rate: Any) -> None:  # noqa: ANN401
        with pytest.raises(ValueError, match="the frame rate must be a positive number"):
            exact_rate(rate)

    @pytest.mark.parametrize("rate", [1000.5, 1e6, 1e300])
    def test_a_rate_no_timeline_has_is_refused_before_it_can_overflow(self, rate: float) -> None:
        with pytest.raises(ValueError, match="the frame rate must be at most 1000"):
            exact_rate(rate)


class TestTimelineFacts:
    def test_the_length_in_seconds_is_exact_at_a_fractional_rate(self) -> None:
        facts = timeline_facts(rate=23.976, frames=240)

        assert facts.seconds == Fraction(240 * 1001, 24000)
        assert facts.exact_rate == Fraction(24000, 1001)

    def test_a_whole_rate_gives_whole_seconds(self) -> None:
        assert timeline_facts(rate=30.0, frames=780).seconds == 26

    def test_a_timeline_with_no_frames_lasts_no_time(self) -> None:
        assert timeline_facts(frames=0, video_items=0).seconds == 0

    def test_the_largest_timeline_is_still_measured_and_shown_without_overflow(self) -> None:
        largest = timeline_facts(width=65_536, height=65_536, rate=1000.0, frames=10**9)

        assert json.dumps(largest.as_dict(), allow_nan=False)
        assert describe_size(estimate_size(largest).total_bytes).endswith(" GiB")

    def test_the_smallest_timeline_is_one_pixel_and_one_frame(self) -> None:
        smallest = timeline_facts(width=1, height=1, rate=0.5, frames=1)

        assert smallest.seconds == 2

    @pytest.mark.parametrize(
        ("space", "judged"),
        [
            ("Rec.709 Gamma 2.2", True),
            ("Rec.709 (Scene)", True),
            ("Rec.709 (scene)", False),
            ("Rec.709 Gamma 2.4", False),
            ("Rec.709", False),
            ("Rec.2020", False),
            ("rec.709 gamma 2.2", False),
            ("", False),
        ],
    )
    def test_only_an_output_space_with_measured_tags_is_judged(
        self, space: str, judged: bool
    ) -> None:
        assert timeline_facts(output_space=space).colour_judged is judged

    def test_it_is_shown_as_json_with_exact_seconds(self) -> None:
        shown = timeline_facts(rate=29.97, frames=1).as_dict()

        assert json.loads(json.dumps(shown, allow_nan=False)) == {
            "name": "cut",
            "width": 1080,
            "height": 1920,
            "frame_rate": 29.97,
            "frames": 1,
            "seconds": 0.033367,
            "video_items": 3,
            "output_space": "Rec.709 Gamma 2.2",
        }

    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"name": ""}, "the timeline name must be a non-empty text"),
            ({"name": "  "}, "the timeline name must be a non-empty text"),
            ({"width": 0}, "the timeline width must be a whole number, 1 or more"),
            ({"width": 1.5}, "the timeline width must be a whole number, 1 or more"),
            ({"width": True}, "the timeline width must be a whole number, 1 or more"),
            ({"height": -1}, "the timeline height must be a whole number, 1 or more"),
            ({"rate": 0.0}, "the timeline frame rate must be a positive number"),
            ({"rate": float("nan")}, "the timeline frame rate must be a positive number"),
            ({"rate": "30"}, "the timeline frame rate must be a positive number"),
            ({"rate": float("inf")}, "the timeline frame rate must be a positive number"),
            ({"rate": 1000.5}, "the timeline frame rate must be at most 1000"),
            ({"width": 65_537}, "the timeline width must be at most 65536"),
            ({"height": 65_537}, "the timeline height must be at most 65536"),
            ({"frames": 10**9 + 1}, "the timeline length in frames must be at most 1000000000"),
            ({"frames": True}, "the timeline length in frames must be a whole number"),
            ({"frames": 0}, r"a timeline with 3 video clip\(s\) cannot be 0 frames long"),
            ({"frames": -1}, "the timeline length in frames must be a whole number, 0 or more"),
            ({"frames": 1.0}, "the timeline length in frames must be a whole number, 0 or more"),
            ({"video_items": -1}, "the number of video clips must be a whole number, 0 or more"),
            ({"output_space": None}, "the output colour space must be a string"),
        ],
    )
    def test_a_fact_that_cannot_be_true_is_refused(
        self, changes: dict[str, Any], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            timeline_facts(**changes)


class TestEstimate:
    def test_the_measured_master_is_estimated_at_its_own_size_plus_the_margin(self) -> None:
        estimate = estimate_size(timeline_facts())

        assert estimate.video_bytes == 701_512_000
        assert estimate.sound_bytes == 7_488_000
        assert estimate.total_bytes == 886_250_000

    def test_four_times_the_pixels_is_four_times_the_picture_and_the_same_sound(self) -> None:
        estimate = estimate_size(timeline_facts(width=2160, height=3840))

        assert estimate.video_bytes == 4 * 701_512_000
        assert estimate.sound_bytes == 7_488_000

    def test_twice_the_frames_is_twice_the_picture_and_twice_the_sound(self) -> None:
        estimate = estimate_size(timeline_facts(frames=1560))

        assert (estimate.video_bytes, estimate.sound_bytes) == (2 * 701_512_000, 2 * 7_488_000)

    def test_the_same_frames_at_twice_the_rate_are_the_same_picture_in_half_the_sound(self) -> None:
        estimate = estimate_size(timeline_facts(rate=60.0))

        assert (estimate.video_bytes, estimate.sound_bytes) == (701_512_000, 3_744_000)

    def test_a_sound_that_is_not_a_whole_number_of_bytes_is_rounded_up(self) -> None:
        # One frame at 29.97 fps lasts 1001/30000 s, which is 9609.6 bytes of 24-bit stereo.
        assert estimate_size(timeline_facts(rate=29.97, frames=1)).sound_bytes == 9610

    def test_a_timeline_without_frames_needs_no_room(self) -> None:
        estimate = estimate_size(timeline_facts(frames=0, video_items=0))

        assert (estimate.video_bytes, estimate.sound_bytes, estimate.total_bytes) == (0, 0, 0)

    def test_the_margin_is_a_quarter_and_it_is_rounded_up(self) -> None:
        assert estimate_size(timeline_facts(width=1, height=1, frames=1)).total_bytes == 12002

    def test_it_says_what_it_is_scaled_from(self) -> None:
        shown = estimate_size(timeline_facts()).as_dict()

        assert shown["margin_percent"] == 25
        assert shown["basis"] == (
            "scaled from one measurement, 26 s of 1080x1920 at 30 fps = 709 MB, plus 25 percent"
        )
        assert json.loads(json.dumps(shown, allow_nan=False)) == shown

    @pytest.mark.parametrize(
        ("count", "text"),
        [
            (0, "0.0 MiB"),
            (MIB, "1.0 MiB"),
            (GIB - 1, "1024.0 MiB"),
            (GIB, "1.00 GiB"),
            (886_250_000, "845.2 MiB"),
            (5 * GIB // 2, "2.50 GiB"),
        ],
    )
    def test_a_size_is_told_in_the_unit_that_reads_best(self, count: int, text: str) -> None:
        assert describe_size(count) == text

    @pytest.mark.parametrize("count", [-1, 1.5, True, None, "5", float("nan")])
    def test_a_size_is_a_whole_number_of_bytes(self, count: Any) -> None:  # noqa: ANN401
        with pytest.raises(ValueError, match="a size in bytes must be a whole number"):
            describe_size(count)

    def test_an_estimate_needs_timeline_facts(self) -> None:
        with pytest.raises(ValueError, match="the timeline facts must be TimelineFacts"):
            estimate_size("cut")  # type: ignore[arg-type]


class TestMasterSpec:
    def test_it_asks_of_the_master_the_size_rate_and_length_of_the_timeline(self) -> None:
        spec = master_spec(timeline_facts())

        assert (spec.width, spec.height, spec.fps, spec.frames) == (1080, 1920, 30.0, 780)

    def test_the_sound_is_48_khz_stereo_and_as_long_as_the_timeline(self) -> None:
        spec = master_spec(timeline_facts())

        assert (spec.sample_rate, spec.channels, spec.audio_samples) == (48000, 2, 1_248_000)

    def test_the_codec_and_tags_are_those_the_renderer_asks_resolve_for(self) -> None:
        spec = master_spec(timeline_facts())

        assert (spec.video_codec, spec.video_profile, spec.pix_fmt) == (
            "prores",
            "HQ",
            "yuv422p10le",
        )
        assert (spec.audio_codec, spec.colour_transfer) == ("pcm_s24le", "bt470m")

    def test_an_ntsc_rate_is_asked_for_as_the_exact_fraction(self) -> None:
        spec = master_spec(timeline_facts(rate=29.97, frames=300))

        assert spec.fps == float(Fraction(30000, 1001))
        assert spec.audio_samples == 480_480

    @pytest.mark.parametrize(
        ("probed", "samples"),
        [(None, 1602), (0, 1602), (1600, 1602), (1601, 1601), (1602, 1602), (1603, 1602)],
    )
    def test_a_frame_that_is_not_a_whole_number_of_samples_may_end_on_either_one(
        self, probed: int | None, samples: int
    ) -> None:
        assert master_spec(timeline_facts(rate=29.97, frames=1), probed).audio_samples == samples

    @pytest.mark.parametrize(("probed", "samples"), [(3203, 3203), (3204, 3204), (3205, 3203)])
    def test_either_neighbour_is_taken_when_the_exact_count_is_nearer_the_other(
        self, probed: int, samples: int
    ) -> None:
        # Two frames at 29.97 fps are 3203.2 samples: rounded 3203, neighbours 3203 and 3204.
        assert master_spec(timeline_facts(rate=29.97, frames=2), probed).audio_samples == samples

    def test_a_count_that_was_probed_never_moves_a_whole_expectation(self) -> None:
        assert master_spec(timeline_facts(), 1_248_001).audio_samples == 1_248_000

    def test_a_timeline_without_frames_has_no_master(self) -> None:
        with pytest.raises(ValueError, match="has no frames, so no master can match it"):
            master_spec(timeline_facts(frames=0, video_items=0))

    def test_it_needs_timeline_facts(self) -> None:
        with pytest.raises(ValueError, match="the timeline facts must be TimelineFacts"):
            master_spec("cut")  # type: ignore[arg-type]


class TestExpectedSound:
    @pytest.mark.parametrize(
        ("rate", "frames", "samples"),
        [
            (30.0, 780, Fraction(1_248_000)),
            (24.0, 1, Fraction(2000)),
            (29.97, 300, Fraction(480_480)),
            (29.97, 1, Fraction(8008, 5)),
            (23.976, 1, Fraction(2002)),
            (59.94, 1, Fraction(4004, 5)),
        ],
    )
    def test_it_is_the_length_in_seconds_times_the_sample_rate(
        self, rate: float, frames: int, samples: Fraction
    ) -> None:
        assert expected_sound_samples(timeline_facts(rate=rate, frames=frames)) == samples


class TestCheckMaster:
    def test_a_correct_master_has_nothing_against_it(self) -> None:
        assert check_master(timeline_facts(), master()) == []

    @pytest.mark.parametrize(
        ("changes", "code"),
        [
            ({"width": 1920}, "master_size"),
            ({"height": 1080}, "master_size"),
            ({"fps": 24.0}, "master_rate"),
            ({"frames": 779}, "master_length"),
            ({"frames": 0}, "master_length"),
            ({"video_codec": "h264"}, "master_video"),
            ({"video_profile": "LT"}, "master_video"),
            ({"pix_fmt": "yuv420p"}, "master_video"),
            ({"colour": ColourTags("smpte170m", "bt470m", "bt709", "")}, "master_colour"),
            ({"colour": ColourTags("bt709", "bt709", "bt709", "")}, "master_colour"),
            ({"colour": ColourTags("bt709", "bt470m", "bt2020", "")}, "master_colour"),
            ({"colour": UNSET_COLOUR}, "master_colour"),
            ({"audio_codec": "aac"}, "master_sound"),
            ({"audio_codec": "pcm_s16le"}, "master_sound"),
            ({"sample_rate": 44100}, "master_sound"),
            ({"channels": 1}, "master_sound"),
            ({"audio_samples": 1_247_999}, "master_sound_length"),
            ({"audio_samples": 0}, "master_sound_length"),
        ],
    )
    def test_each_wrong_fact_is_named_by_the_code_of_its_group(
        self, changes: dict[str, Any], code: str
    ) -> None:
        found = check_master(timeline_facts(), master(**changes))

        assert [(finding.level, finding.code) for finding in found] == [("fail", code)]

    @pytest.mark.parametrize(
        ("space", "colour", "found"),
        [
            (SCENE_OUTPUT_SPACE, ColourTags("bt709", "bt709", "bt709", ""), []),
            (SCENE_OUTPUT_SPACE, ColourTags("bt709", "bt470m", "bt709", ""), ["master_colour"]),
            (MEASURED_OUTPUT_SPACE, ColourTags("bt709", "bt709", "bt709", ""), ["master_colour"]),
        ],
        ids=["scene as tagged", "scene with the gamma 2.2 transfer", "gamma 2.2 with bt709"],
    )
    def test_each_measured_output_space_is_held_to_its_own_tags(
        self, space: str, colour: ColourTags, found: list[str]
    ) -> None:
        timeline = timeline_facts(output_space=space)

        assert codes_of(timeline, master(colour=colour)) == found

    def test_a_scene_master_is_asked_for_its_own_tags_by_name(self) -> None:
        timeline = timeline_facts(output_space=SCENE_OUTPUT_SPACE)
        spec = master_spec(timeline)

        assert (spec.colour_matrix, spec.colour_transfer, spec.colour_primaries) == (
            "bt709",
            "bt709",
            "bt709",
        )
        (finding,) = check_master(timeline, master(colour=UNSET_COLOUR))
        assert finding.message.endswith("the master needs bt709/bt709/bt709")

    def test_the_colour_range_is_no_part_of_the_spec(self) -> None:
        tagged = master(colour=ColourTags("bt709", "bt470m", "bt709", "tv"))

        assert check_master(timeline_facts(), tagged) == []

    def test_a_sound_that_fell_back_to_aac_is_named_with_what_was_asked(self) -> None:
        found = check_master(timeline_facts(), master(audio_codec="aac"))

        assert "sound is aac at 48000 Hz" in found[0].message
        assert "the master needs pcm_s24le" in found[0].message

    def test_several_wrong_facts_come_in_a_fixed_order_with_the_length_last(self) -> None:
        wrong = master(audio_samples=1, width=1, duration=3.0, frames=1)

        assert codes_of(timeline_facts(), wrong) == [
            "master_size",
            "master_length",
            "master_sound_length",
            "master_duration",
        ]

    @pytest.mark.parametrize(
        ("delta", "found"),
        [
            (0.0, []),
            (1 / 30, []),
            (-1 / 30, []),
            (1 / 30 + 9e-7, []),
            (1 / 30 + 1.1e-6, ["master_duration"]),
            (-(1 / 30 + 1.1e-6), ["master_duration"]),
            (5.0, ["master_duration"]),
            (float("nan"), ["master_duration"]),
            (float("inf"), ["master_duration"]),
        ],
    )
    def test_the_length_may_differ_by_one_frame_and_not_by_more(
        self, delta: float, found: list[str]
    ) -> None:
        assert codes_of(timeline_facts(), master(duration=26.0 + delta)) == found

    def test_the_length_message_gives_both_lengths_and_the_frame(self) -> None:
        found = check_master(timeline_facts(), master(duration=27.0))

        assert (found[0].level, found[0].code) == ("fail", "master_duration")
        assert found[0].message == (
            "the file lasts 27.000 s, the timeline 26.000 s: more than one frame (33.3 ms) apart"
        )

    def test_an_ntsc_master_with_its_own_numbers_passes(self) -> None:
        timeline = timeline_facts(rate=29.97, frames=300)

        assert check_master(timeline, good_master(timeline)) == []

    @pytest.mark.parametrize(
        ("samples", "found"),
        [(1601, []), (1602, []), (1600, ["master_sound_length"]), (1603, ["master_sound_length"])],
    )
    def test_an_ntsc_frame_may_end_on_either_neighbouring_sample(
        self, samples: int, found: list[str]
    ) -> None:
        timeline = timeline_facts(rate=29.97, frames=1)

        assert codes_of(timeline, replace(good_master(timeline), audio_samples=samples)) == found

    def test_the_tags_of_an_output_space_that_was_not_measured_are_not_held_to_the_spec(
        self,
    ) -> None:
        wide = master(colour=ColourTags("bt2020nc", "arib-std-b67", "bt2020", ""))

        assert check_master(timeline_facts(output_space="Rec.2020"), wide) == []
        assert check_master(timeline_facts(output_space=""), wide) == []

    def test_the_other_failures_of_an_unmeasured_space_still_count(self) -> None:
        wide = master(colour=ColourTags("bt2020nc", "arib-std-b67", "bt2020", ""), width=1)

        assert codes_of(timeline_facts(output_space="Rec.2020"), wide) == ["master_size"]

    def test_it_gives_a_new_list_every_time(self) -> None:
        first = check_master(timeline_facts(), master())
        first.append(fact_finding("x"))

        assert check_master(timeline_facts(), master()) == []

    def test_it_needs_timeline_facts_and_file_facts(self) -> None:
        with pytest.raises(ValueError, match="the timeline facts must be TimelineFacts"):
            check_master("cut", master())  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="the file facts must be the MediaFacts of a file"):
            check_master(timeline_facts(), "master.mov")  # type: ignore[arg-type]


class TestFindingCodes:
    @pytest.mark.parametrize(
        ("line", "code"),
        [
            ("picture is 1x1, the master needs 2x2", "master_size"),
            ("frame rate is 24, the master needs 30", "master_rate"),
            ("length is 5 frames, the master needs 6 frames", "master_length"),
            ("video is h264 high yuv420p, the master needs prores HQ yuv422p10le", "master_video"),
            (
                "colour tags are none/none/none, the master needs bt709/bt470m/bt709",
                "master_colour",
            ),
            ("sound is aac at 44100 Hz with 1 channel(s), the master needs x", "master_sound"),
            ("sound length is 5 samples, the master needs 6 samples", "master_sound_length"),
            ("something master_facts may say one day", "master_fact"),
            ("Picture is capital, so it is no known start", "master_fact"),
        ],
    )
    def test_a_line_of_master_facts_gets_the_code_of_its_group(self, line: str, code: str) -> None:
        finding = fact_finding(line)

        assert (finding.level, finding.code, finding.message) == ("fail", code, line)

    @pytest.mark.parametrize(
        ("error", "code"),
        [
            (DeliveryError("m.mov has no audio stream"), "master_no_sound"),
            (DeliveryError("m.mov has no video stream"), "master_unreadable"),
            (DeliveryError("has no audio stream has no video stream"), "master_unreadable"),
            (DeliveryError("odd has no audio stream suffix"), "master_unreadable"),
            (DeliveryError("there is no audio stream"), "master_unreadable"),
            (ResolveError("ffprobe timed out after 30 s"), "master_unreadable"),
            (OSError("No such file or directory"), "master_unreadable"),
        ],
    )
    def test_a_file_that_could_not_be_read_is_told_from_one_without_sound(
        self, error: Exception, code: str
    ) -> None:
        finding = probe_finding(error)

        assert (finding.level, finding.code) == ("fail", code)
        assert finding.message == f"the master could not be read: {error}"

    def test_a_hostile_message_cannot_break_the_line(self) -> None:
        finding = probe_finding(DeliveryError("x\x1b[31m\nFAKE: ok" + " pad" * 100))

        assert not any(char in finding.message for char in "\x1b\n")
        assert len(finding.message) <= 240


class TestFactsView:
    def test_everything_ffprobe_read_is_shown_under_the_names_of_the_report(self) -> None:
        shown = facts_as_dict(good_master(timeline_facts()))

        assert json.loads(json.dumps(shown, allow_nan=False)) == {
            "width": 1080,
            "height": 1920,
            "frame_rate": 30.0,
            "frames": 780,
            "duration_seconds": 26.0,
            "video_codec": "prores",
            "video_profile": "HQ",
            "pix_fmt": "yuv422p10le",
            "colour": {
                "matrix": MASTER_COLOUR.matrix,
                "transfer": MASTER_COLOUR.transfer,
                "primaries": MASTER_COLOUR.primaries,
                "range": MASTER_COLOUR.range,
            },
            "audio_codec": "pcm_s24le",
            "sample_rate": 48000,
            "channels": 2,
            "audio_samples": 1_248_000,
        }

    def test_one_line_tells_a_person_what_the_file_is(self) -> None:
        assert describe_facts(good_master(timeline_facts())) == (
            "prores HQ yuv422p10le 1080x1920 at 30 fps, 780 frames, 26.000 s, "
            "colour bt709/bt470m/bt709; sound pcm_s24le 48000 Hz 2 ch, 1248000 samples"
        )

    def test_what_the_file_does_not_say_reads_as_none(self) -> None:
        bare = master(video_profile="", pix_fmt="", colour=UNSET_COLOUR)

        assert describe_facts(bare).startswith("prores none none 1080x1920")
        assert "colour none/none/none;" in describe_facts(bare)

    def test_words_from_the_file_are_folded_and_cut(self) -> None:
        hostile = master(video_codec="pro\nres\x1b[31m", audio_codec="pcm " + "x" * 400)

        line = describe_facts(hostile)

        assert not any(char in line for char in "\x1b\n")
        assert len(line) <= 240
        assert line.startswith("pro res?[31m HQ")

    @pytest.mark.parametrize("function", [facts_as_dict, describe_facts])
    def test_both_need_the_facts_of_a_file(self, function: Any) -> None:  # noqa: ANN401
        with pytest.raises(ValueError, match="the file facts must be the MediaFacts of a file"):
            function("master.mov")


class TestShown:
    @pytest.mark.parametrize(
        ("text", "line"),
        [
            ("cut", "'cut'"),
            ("two words", "'two words'"),
            ("", "''"),
            ("it's", '"it\'s"'),
            ("\u043a\u0430\u0434\u0440", "'\u043a\u0430\u0434\u0440'"),
            ("a\nb", "'a\\nb'"),
        ],
    )
    def test_a_name_is_quoted_so_that_its_edges_show(self, text: str, line: str) -> None:
        assert shown(text) == line

    def test_a_path_is_quoted_the_same_way(self) -> None:
        assert shown(Path("/vol/my renders")) == "'/vol/my renders'"

    @pytest.mark.parametrize("length", [117, 118])
    def test_a_line_that_fits_is_kept_whole(self, length: int) -> None:
        assert shown("x" * length) == f"'{'x' * length}'"

    def test_a_longer_line_ends_in_an_ellipsis_at_the_limit(self) -> None:
        line = shown("x" * 120)

        assert len(line) == 120
        assert line.endswith("\u2026")

    def test_the_limit_can_be_changed(self) -> None:
        assert shown("abcdefghij", limit=6) == "'abcd\u2026"

    @pytest.mark.parametrize("text", HOSTILE)
    def test_control_characters_cannot_reach_a_line(self, text: str) -> None:
        assert all(char.isprintable() for char in shown(text))

    @pytest.mark.parametrize("limit", [1, 0, -5])
    def test_a_limit_below_two_is_refused(self, limit: int) -> None:
        with pytest.raises(ValueError, match="limit must be at least 2"):
            shown("cut", limit=limit)
