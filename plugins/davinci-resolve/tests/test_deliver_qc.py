"""The checks a delivered file is held to against its spec and its master."""

from __future__ import annotations

import math
from dataclasses import replace

import pytest
from deliver_docs import GOOD_FACTS, GOOD_LOUDNESS, PRESET_TAGS, SPEC, SPELLINGS_OF_30, changed
from dvrkit.deliver import UNSET_COLOUR, ColourTags, Loudness, MediaFacts
from dvrkit.deliver_qc import check, colour_problems


def good_with(**changes: object) -> MediaFacts:
    return changed(GOOD_FACTS, **changes)


class TestCheck:
    def test_a_clean_delivery_has_no_problems(self) -> None:
        assert check(SPEC, GOOD_FACTS, GOOD_LOUDNESS, GOOD_FACTS) == []

    @pytest.mark.parametrize(
        ("integrated", "message"),
        [
            (-20.0, "integrated loudness is -20.0 LUFS, target -14 ± 1"),
            (-8.0, "integrated loudness is -8.0 LUFS, target -14 ± 1"),
            (-12.9, "integrated loudness is -12.9 LUFS, target -14 ± 1"),
            (-15.1, "integrated loudness is -15.1 LUFS, target -14 ± 1"),
            (-math.inf, "integrated loudness is -inf LUFS, target -14 ± 1"),
        ],
    )
    def test_loudness_outside_the_target_is_reported(self, integrated: float, message: str) -> None:
        loudness = Loudness(integrated, -3.0)

        assert check(SPEC, GOOD_FACTS, loudness, GOOD_FACTS) == [message]

    @pytest.mark.parametrize(
        ("true_peak", "message"),
        [(-0.2, "true peak is -0.2 dBTP, limit -1"), (0.8, "true peak is 0.8 dBTP, limit -1")],
    )
    def test_a_peak_over_the_limit_is_reported(self, true_peak: float, message: str) -> None:
        loudness = Loudness(-14.0, true_peak)

        assert check(SPEC, GOOD_FACTS, loudness, GOOD_FACTS) == [message]

    @pytest.mark.parametrize(
        ("integrated", "true_peak"),
        [(-13.0, -1.0), (-15.0, -1.0), (-14.0, -1.0), (-14.0, -math.inf), (-14.0, -1.04)],
        ids=["loud edge", "quiet edge", "peak edge", "silent peak", "peak just under"],
    )
    def test_values_on_or_inside_the_limits_pass(self, integrated: float, true_peak: float) -> None:
        assert check(SPEC, GOOD_FACTS, Loudness(integrated, true_peak), GOOD_FACTS) == []

    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"width": 720, "height": 1280}, "size is 720x1280, not 1080x1920"),
            ({"height": 1280}, "size is 1080x1280, not 1080x1920"),
            ({"width": 720}, "size is 720x1920, not 1080x1920"),
            ({"fps": 25.0}, "frame rate is 25.00, not 30"),
            ({"fps": 29.97}, "frame rate is 29.97, not 30"),
            ({"video_codec": "hevc"}, "codecs are hevc/aac, not h264/aac"),
            ({"audio_codec": "mp3"}, "codecs are h264/mp3, not h264/aac"),
            ({"sample_rate": 44100}, "audio is 44100 Hz with 2 channels, not 48000 Hz with 2"),
            ({"channels": 1}, "audio is 48000 Hz with 1 channels, not 48000 Hz with 2"),
            ({"duration": 26.5}, "length is 26.50 s, the master is 25.73 s"),
            ({"duration": 25.5}, "length is 25.50 s, the master is 25.73 s"),
            ({"frames": 771}, "frame count is 771, the master has 772"),
        ],
    )
    def test_each_wrong_stream_fact_is_reported_on_its_own(
        self, changes: dict[str, object], message: str
    ) -> None:
        master = good_with(frames=772)
        delivered = good_with(**{"frames": 772, **changes})

        assert check(SPEC, delivered, GOOD_LOUDNESS, master) == [message]

    @pytest.mark.parametrize("fps", [30.0, 30.005, 29.995])
    def test_a_frame_rate_a_hair_off_is_the_same_rate(self, fps: float) -> None:
        assert check(SPEC, good_with(fps=fps), GOOD_LOUDNESS, GOOD_FACTS) == []

    @pytest.mark.parametrize("fps", [30.02, 29.98, 24.0])
    def test_a_frame_rate_further_off_is_reported(self, fps: float) -> None:
        problems = check(SPEC, good_with(fps=fps), GOOD_LOUDNESS, GOOD_FACTS)

        assert [problem[:14] for problem in problems] == ["frame rate is "]

    def test_a_frame_rate_exactly_the_tolerance_away_is_still_the_same_rate(self) -> None:
        # 0.02 - 0.01 is exactly the tolerance in binary floating point, which 30 +- 0.01 is not.
        spec = replace(SPEC, fps=0.01)

        assert check(spec, good_with(fps=0.02), GOOD_LOUDNESS, GOOD_FACTS) == []
        assert len(check(spec, good_with(fps=0.03), GOOD_LOUDNESS, GOOD_FACTS)) == 1

    @pytest.mark.parametrize("spec_fps", SPELLINGS_OF_30)
    def test_the_wanted_rate_reads_the_same_whichever_way_the_spec_spells_it(
        self, spec_fps: float
    ) -> None:
        spec = replace(SPEC, fps=spec_fps)

        problems = check(spec, good_with(fps=25.0), GOOD_LOUDNESS, GOOD_FACTS)

        assert problems == ["frame rate is 25.00, not 30"]

    def test_a_length_exactly_the_tolerance_away_passes_and_a_hair_more_does_not(self) -> None:
        spec = replace(SPEC, duration_tolerance=0.5)
        master = good_with(duration=2.0)
        hair = 2**-40

        assert check(spec, good_with(duration=2.5), GOOD_LOUDNESS, master) == []
        assert check(spec, good_with(duration=1.5), GOOD_LOUDNESS, master) == []
        assert len(check(spec, good_with(duration=2.5 + hair), GOOD_LOUDNESS, master)) == 1
        assert len(check(spec, good_with(duration=1.5 - hair), GOOD_LOUDNESS, master)) == 1

    @pytest.mark.parametrize("duration", [25.73, 25.80, 25.66])
    def test_the_padding_aac_adds_to_the_length_is_tolerated(self, duration: float) -> None:
        assert check(SPEC, good_with(duration=duration), GOOD_LOUDNESS, GOOD_FACTS) == []

    @pytest.mark.parametrize("duration", [25.84, 25.62, 0.0])
    def test_a_length_further_off_is_reported(self, duration: float) -> None:
        problems = check(SPEC, good_with(duration=duration), GOOD_LOUDNESS, GOOD_FACTS)

        assert [problem[:10] for problem in problems] == ["length is "]

    @pytest.mark.parametrize(
        ("delivered_frames", "master_frames"), [(0, 772), (772, 0), (0, 0), (772, 772)]
    )
    def test_a_frame_count_is_compared_only_when_both_files_state_one(
        self, delivered_frames: int, master_frames: int
    ) -> None:
        delivered = good_with(frames=delivered_frames)
        master = good_with(frames=master_frames)

        assert check(SPEC, delivered, GOOD_LOUDNESS, master) == []

    def test_every_problem_is_listed_in_the_order_the_checks_run(self) -> None:
        delivered = MediaFacts(
            width=720,
            height=1280,
            fps=25.0,
            duration=30.0,
            video_codec="hevc",
            audio_codec="mp3",
            sample_rate=44100,
            channels=1,
            frames=1,
            colour=UNSET_COLOUR,
        )
        master = good_with(frames=2)

        problems = check(SPEC, delivered, Loudness(-20.0, 0.0), master)

        assert [problem.split(" is ")[0].split(" are ")[0] for problem in problems] == [
            "size",
            "frame rate",
            "codecs",
            "audio",
            "frame count",
            "length",
            "colour tags",
            "integrated loudness",
            "true peak",
        ]

    def test_the_limits_come_from_the_spec_and_not_from_the_preset(self) -> None:
        spec = replace(
            SPEC,
            width=640,
            height=360,
            fps=29.97,
            sample_rate=44100,
            channels=1,
            target_lufs=-16.5,
            lufs_tolerance=0.5,
            max_true_peak=-2.0,
            duration_tolerance=0.5,
        )
        delivered = good_with(width=640, height=360, fps=29.97, sample_rate=44100, channels=1)

        assert check(spec, delivered, Loudness(-16.5, -2.0), GOOD_FACTS) == []
        assert check(spec, delivered, Loudness(-17.1, -1.9), GOOD_FACTS) == [
            "integrated loudness is -17.1 LUFS, target -16.5 ± 0.5",
            "true peak is -1.9 dBTP, limit -2",
        ]
        assert check(spec, GOOD_FACTS, Loudness(-16.5, -2.0), GOOD_FACTS) == [
            "size is 1080x1920, not 640x360",
            "frame rate is 30.00, not 29.97",
            "audio is 48000 Hz with 2 channels, not 44100 Hz with 1",
        ]

    def test_a_longer_length_tolerance_in_the_spec_is_honoured(self) -> None:
        spec = replace(SPEC, duration_tolerance=2.0)

        assert check(spec, good_with(duration=27.0), GOOD_LOUDNESS, GOOD_FACTS) == []
        assert len(check(spec, good_with(duration=28.0), GOOD_LOUDNESS, GOOD_FACTS)) == 1


class TestColourChecks:
    @pytest.mark.parametrize(
        "tags",
        [
            ColourTags("smpte170m", "bt470m", "bt709", "tv"),
            ColourTags("bt709", "bt709", "bt709", "tv"),
            ColourTags("bt709", "bt470m", "bt470bg", "tv"),
            ColourTags("bt709", "bt470m", "bt709", "pc"),
            ColourTags("", "bt470m", "bt709", "tv"),
            ColourTags("bt709", "", "bt709", "tv"),
            ColourTags("bt709", "bt470m", "", "tv"),
            ColourTags("bt709", "bt470m", "bt709", ""),
            UNSET_COLOUR,
        ],
    )
    def test_a_file_that_does_not_carry_the_promised_tags_is_reported(
        self, tags: ColourTags
    ) -> None:
        problems = colour_problems(SPEC, good_with(colour=tags), GOOD_FACTS)

        assert [problem[:16] for problem in problems] == ["colour tags are "]

    def test_the_report_names_both_sets_of_tags_as_ffprobe_prints_them(self) -> None:
        delivered = good_with(colour=ColourTags("bt709", "bt709", "bt709", ""))

        assert colour_problems(SPEC, delivered, GOOD_FACTS) == [
            "colour tags are bt709/bt709/bt709/unset, not bt709/bt470m/bt709/tv"
        ]

    @pytest.mark.parametrize(
        "master_tags",
        [
            ColourTags("bt709", "bt709", "bt709", "tv"),
            ColourTags("bt470bg", "bt470m", "bt709", "tv"),
            ColourTags("bt709", "bt470m", "smpte170m", "tv"),
            ColourTags("", "bt470m", "", "tv"),
            ColourTags("bt709", "", "", ""),
        ],
    )
    def test_a_master_that_describes_its_picture_differently_is_reported_as_renamed(
        self, master_tags: ColourTags
    ) -> None:
        problems = colour_problems(SPEC, GOOD_FACTS, good_with(colour=master_tags))

        assert len(problems) == 1
        assert problems[0].startswith("the master says ")
        assert problems[0].endswith(": its picture is renamed")

    def test_the_renaming_names_what_the_master_says_and_what_the_file_says(self) -> None:
        master = good_with(colour=ColourTags("bt709", "bt709", "bt709", "tv"))

        assert colour_problems(SPEC, GOOD_FACTS, master) == [
            "the master says bt709/bt709/bt709 but the file says bt709/bt470m/bt709: "
            "its picture is renamed"
        ]

    def test_a_tag_the_master_leaves_out_is_named_as_unset(self) -> None:
        master = good_with(colour=ColourTags("bt709", "", "bt709", "tv"))

        (problem,) = colour_problems(SPEC, GOOD_FACTS, master)

        assert problem.startswith("the master says bt709/unset/bt709 but")

    @pytest.mark.parametrize(
        "master_tags",
        [
            UNSET_COLOUR,
            ColourTags("", "", "", "pc"),
            PRESET_TAGS,
            ColourTags(*PRESET_TAGS[:3], "pc"),
        ],
    )
    def test_a_master_with_nothing_to_rename_is_not_reported(self, master_tags: ColourTags) -> None:
        assert colour_problems(SPEC, GOOD_FACTS, good_with(colour=master_tags)) == []

    def test_a_wrong_file_and_a_renamed_picture_are_two_problems(self) -> None:
        delivered = good_with(colour=UNSET_COLOUR)
        master = good_with(colour=ColourTags("bt470bg", "bt470bg", "bt470bg", ""))

        problems = colour_problems(SPEC, delivered, master)

        assert [problem[:15] for problem in problems] == ["colour tags are", "the master says"]

    def test_the_promised_tags_come_from_the_spec(self) -> None:
        spec = replace(SPEC, colour=ColourTags("smpte170m", "smpte170m", "smpte170m", "pc"))
        carrying = good_with(colour=spec.colour)

        assert colour_problems(spec, carrying, carrying) == []
        assert len(colour_problems(spec, GOOD_FACTS, GOOD_FACTS)) == 2
