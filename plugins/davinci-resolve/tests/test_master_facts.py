"""The facts a good master has, and each way a file can differ from them."""

from __future__ import annotations

import dataclasses
import logging
import re
from dataclasses import replace
from fractions import Fraction
from typing import Any

import numpy as np
import pytest
from dvrkit import deliver, master_facts
from dvrkit.deliver import UNSET_COLOUR, ColourTags, MediaFacts
from dvrkit.master_facts import MasterSpec, fact_problems
from dvrkit.renders import prores_master

LOGGER = "dvrkit.master_facts"
SECONDS = 10
SAMPLE_RATE = 48000
COUNT_FIELDS = ["width", "height", "frames", "sample_rate", "channels", "audio_samples"]
TEXT_FIELDS = [
    "video_codec",
    "video_profile",
    "pix_fmt",
    "colour_matrix",
    "colour_transfer",
    "colour_primaries",
    "audio_codec",
]


def value_id(value: object) -> str:
    """A short name for a test case, since a huge integer would make a page of one."""
    return f"{type(value).__name__}:{str(value)[:12]}"


def fault_id(value: object) -> str | None:
    """Names a case of the fault table after the facts it changes."""
    if isinstance(value, dict):
        return ",".join(f"{key}={item!r}" for key, item in value.items())[:48]
    return None


def project_numbers(rate: int) -> dict[str, Any]:
    """The numbers of a ten-second master of a project at this frame rate."""
    frames = SECONDS * rate
    return {
        "width": 1920,
        "height": 1080,
        "fps": float(rate),
        "frames": frames,
        "sample_rate": SAMPLE_RATE,
        "channels": 2,
        "audio_samples": frames * SAMPLE_RATE // rate,
    }


def master_at(rate: int) -> MediaFacts:
    """What ffprobe reads on a ProRes 422 HQ master that Resolve rendered at this rate."""
    numbers = project_numbers(rate)
    return MediaFacts(
        width=numbers["width"],
        height=numbers["height"],
        fps=numbers["fps"],
        duration=float(SECONDS),
        video_codec="prores",
        audio_codec="pcm_s24le",
        sample_rate=numbers["sample_rate"],
        channels=numbers["channels"],
        video_profile="HQ",
        pix_fmt="yuv422p10le",
        frames=numbers["frames"],
        audio_samples=numbers["audio_samples"],
        colour=ColourTags("bt709", "bt470m", "bt709", ""),
    )


@pytest.fixture
def spec() -> MasterSpec:
    return MasterSpec(**project_numbers(25))


@pytest.fixture
def good() -> MediaFacts:
    return master_at(25)


class TestAGoodMaster:
    def test_a_container_that_says_what_the_spec_says_has_no_problems(
        self, good: MediaFacts, spec: MasterSpec
    ) -> None:
        assert fact_problems(good, spec) == []

    @pytest.mark.parametrize("rate", [24, 25, 30])
    def test_a_good_master_has_no_problems_at_each_frame_rate(self, rate: int) -> None:
        assert fact_problems(master_at(rate), MasterSpec(**project_numbers(rate))) == []

    def test_the_duration_is_not_part_of_the_spec(self, good: MediaFacts, spec: MasterSpec) -> None:
        assert fact_problems(replace(good, duration=99.0), spec) == []

    def test_the_colour_range_is_not_part_of_the_spec(
        self, good: MediaFacts, spec: MasterSpec
    ) -> None:
        full_range = ColourTags("bt709", "bt470m", "bt709", "pc")

        assert fact_problems(replace(good, colour=full_range), spec) == []

    def test_the_spec_decides_what_counts_as_a_problem(
        self, good: MediaFacts, spec: MasterSpec
    ) -> None:
        short = replace(good, frames=10, audio_samples=19_200)

        assert fact_problems(short, spec) != []
        assert fact_problems(short, replace(spec, frames=10, audio_samples=19_200)) == []

    def test_a_spec_can_describe_another_kind_of_master(self, good: MediaFacts) -> None:
        h264 = replace(good, video_codec="h264", video_profile="High", pix_fmt="yuv420p")
        spec = MasterSpec(
            **project_numbers(25),
            video_codec="h264",
            video_profile="High",
            pix_fmt="yuv420p",
        )

        assert fact_problems(h264, spec) == []

    def test_the_spec_is_required(self, good: MediaFacts) -> None:
        with pytest.raises(TypeError):
            fact_problems(good)  # type: ignore[call-arg]


class TestTheSpecDefaults:
    def test_the_codec_and_tags_are_those_of_a_resolve_prores_hq_master(
        self, spec: MasterSpec
    ) -> None:
        assert (spec.video_codec, spec.video_profile, spec.pix_fmt) == (
            "prores",
            "HQ",
            "yuv422p10le",
        )
        assert spec.audio_codec == "pcm_s24le"
        assert (spec.colour_matrix, spec.colour_transfer, spec.colour_primaries) == (
            "bt709",
            "bt470m",
            "bt709",
        )

    def test_the_defaults_agree_with_the_file_prores_master_asks_resolve_for(
        self, spec: MasterSpec
    ) -> None:
        render = prores_master(spec.width, spec.height, spec.fps)

        assert render.codec.endswith(spec.video_profile)
        assert render.settings["AudioCodec"] == "lpcm"
        assert f"pcm_s{render.settings['AudioBitDepth']}le" == spec.audio_codec
        assert render.settings["AudioSampleRate"] == spec.sample_rate

    @pytest.mark.parametrize("field", [*COUNT_FIELDS, "fps"])
    def test_a_number_of_the_project_is_never_guessed(self, field: str) -> None:
        numbers = project_numbers(25)
        del numbers[field]

        with pytest.raises(TypeError, match=field):
            MasterSpec(**numbers)

    def test_the_numbers_cannot_be_given_by_position(self) -> None:
        with pytest.raises(TypeError):
            MasterSpec(1920, 1080, 25.0, 250, 48000, 2, 480_000)  # type: ignore[misc]

    def test_an_unknown_fact_is_refused(self) -> None:
        with pytest.raises(TypeError, match="colour_range"):
            MasterSpec(**project_numbers(25), colour_range="tv")  # type: ignore[call-arg]

    def test_a_spec_cannot_be_changed_after_it_was_checked(self, spec: MasterSpec) -> None:
        with pytest.raises(dataclasses.FrozenInstanceError):
            spec.frames = 0  # type: ignore[misc]


class TestEachFault:
    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            (
                {"width": 1280, "height": 720},
                "picture is 1280x720, the master needs 1920x1080",
            ),
            ({"width": 1080}, "picture is 1080x1080, the master needs 1920x1080"),
            ({"height": 1920}, "picture is 1920x1920, the master needs 1920x1080"),
            ({"fps": 29.97}, "frame rate is 29.97, the master needs 25"),
            ({"fps": 24.0}, "frame rate is 24, the master needs 25"),
            ({"frames": 249}, "length is 249 frames, the master needs 250 frames"),
            ({"frames": 251}, "length is 251 frames, the master needs 250 frames"),
            ({"frames": 1}, "length is 1 frames, the master needs 250 frames"),
            ({"frames": 0}, "length is not stated, the master needs 250 frames"),
            (
                {"video_codec": "h264"},
                "video is h264 HQ yuv422p10le, the master needs prores HQ yuv422p10le",
            ),
            (
                {"video_profile": "Standard"},
                "video is prores Standard yuv422p10le, the master needs prores HQ yuv422p10le",
            ),
            (
                {"video_profile": ""},
                "video is prores none yuv422p10le, the master needs prores HQ yuv422p10le",
            ),
            (
                {"pix_fmt": "yuv420p"},
                "video is prores HQ yuv420p, the master needs prores HQ yuv422p10le",
            ),
            (
                {"colour": ColourTags("bt2020nc", "bt470m", "bt709", "")},
                "colour tags are bt2020nc/bt470m/bt709, the master needs bt709/bt470m/bt709",
            ),
            (
                {"colour": ColourTags("bt709", "arib-std-b67", "bt709", "")},
                "colour tags are bt709/arib-std-b67/bt709, the master needs bt709/bt470m/bt709",
            ),
            (
                {"colour": ColourTags("bt709", "bt470m", "bt2020", "")},
                "colour tags are bt709/bt470m/bt2020, the master needs bt709/bt470m/bt709",
            ),
            (
                {"colour": UNSET_COLOUR},
                "colour tags are none/none/none, the master needs bt709/bt470m/bt709",
            ),
            (
                {"audio_codec": "aac"},
                "sound is aac at 48000 Hz with 2 channel(s), "
                "the master needs pcm_s24le at 48000 Hz with 2",
            ),
            (
                {"sample_rate": 44100},
                "sound is pcm_s24le at 44100 Hz with 2 channel(s), "
                "the master needs pcm_s24le at 48000 Hz with 2",
            ),
            (
                {"channels": 1},
                "sound is pcm_s24le at 48000 Hz with 1 channel(s), "
                "the master needs pcm_s24le at 48000 Hz with 2",
            ),
            (
                {"audio_samples": 479_999},
                "sound length is 479999 samples, the master needs 480000 samples",
            ),
            (
                {"audio_samples": 480_001},
                "sound length is 480001 samples, the master needs 480000 samples",
            ),
            (
                {"audio_samples": 1},
                "sound length is 1 samples, the master needs 480000 samples",
            ),
            (
                {"audio_samples": 0},
                "sound length is not stated, the master needs 480000 samples",
            ),
        ],
        ids=fault_id,
    )
    def test_one_fault_gives_one_line_that_says_what_it_is_and_what_is_needed(
        self, good: MediaFacts, spec: MasterSpec, changes: dict[str, Any], message: str
    ) -> None:
        assert fact_problems(replace(good, **changes), spec) == [message]


class TestSeveralFaults:
    def test_every_group_is_reported_once_in_a_stable_order(
        self, good: MediaFacts, spec: MasterSpec
    ) -> None:
        broken = replace(
            good,
            width=720,
            fps=24.0,
            frames=100,
            video_codec="h264",
            colour=UNSET_COLOUR,
            sample_rate=44100,
            audio_samples=5,
        )

        topics = [re.split(r" (?:is|are) ", line)[0] for line in fact_problems(broken, spec)]

        assert topics == [
            "picture",
            "frame rate",
            "length",
            "video",
            "colour tags",
            "sound",
            "sound length",
        ]

    def test_two_faults_in_one_group_are_one_line(self, good: MediaFacts, spec: MasterSpec) -> None:
        problems = fact_problems(replace(good, sample_rate=44100, channels=1), spec)

        assert len(problems) == 1
        assert "44100 Hz with 1 channel(s)" in problems[0]

    def test_a_fault_in_one_group_leaves_the_other_groups_unnamed(
        self, good: MediaFacts, spec: MasterSpec
    ) -> None:
        problems = fact_problems(replace(good, frames=1, audio_samples=1), spec)

        assert [line.split(" is ")[0] for line in problems] == ["length", "sound length"]

    def test_the_same_container_is_judged_the_same_every_time(
        self, good: MediaFacts, spec: MasterSpec
    ) -> None:
        broken = replace(good, frames=1)

        assert fact_problems(broken, spec) == fact_problems(broken, spec)


class TestFrameRate:
    @pytest.mark.parametrize(
        ("found", "wanted"),
        [(30000 / 1001, 29.97), (24000 / 1001, 23.976), (60000 / 1001, 59.94)],
        ids=["29.97", "23.976", "59.94"],
    )
    def test_a_broadcast_rate_matches_its_decimal_spelling(
        self, good: MediaFacts, spec: MasterSpec, found: float, wanted: float
    ) -> None:
        assert fact_problems(replace(good, fps=found), replace(spec, fps=wanted)) == []

    @pytest.mark.parametrize(
        ("found", "wanted", "message"),
        [
            (24.0, 23.976, "frame rate is 24, the master needs 23.976"),
            (23.976, 24.0, "frame rate is 23.976, the master needs 24"),
            (30000 / 1001, 30.0, "frame rate is 29.97, the master needs 30"),
            (30.0, 29.97, "frame rate is 30, the master needs 29.97"),
        ],
    )
    def test_neighbouring_standard_rates_stay_different(
        self, good: MediaFacts, spec: MasterSpec, found: float, wanted: float, message: str
    ) -> None:
        assert fact_problems(replace(good, fps=found), replace(spec, fps=wanted)) == [message]

    def test_a_broadcast_rate_master_still_has_its_counts_compared_exactly(
        self, good: MediaFacts, spec: MasterSpec
    ) -> None:
        facts = replace(good, fps=30000 / 1001, frames=300, audio_samples=480_480)
        wanted = replace(spec, fps=29.97, frames=300, audio_samples=480_480)

        assert fact_problems(facts, wanted) == []
        assert fact_problems(replace(facts, audio_samples=480_479), wanted) == [
            "sound length is 480479 samples, the master needs 480480 samples"
        ]

    @pytest.mark.parametrize("found", [float("nan"), float("inf"), -float("inf"), 0.0])
    def test_a_rate_that_cannot_be_a_frame_rate_is_a_problem(
        self, good: MediaFacts, spec: MasterSpec, found: float
    ) -> None:
        [problem] = fact_problems(replace(good, fps=found), spec)

        assert problem == f"frame rate is {found:g}, the master needs 25"

    @pytest.mark.parametrize(("found", "problems"), [(24.5, 0), (25.5, 0), (24.4, 1), (25.6, 1)])
    def test_a_rate_exactly_one_tolerance_away_still_matches(
        self,
        good: MediaFacts,
        spec: MasterSpec,
        monkeypatch: pytest.MonkeyPatch,
        found: float,
        problems: int,
    ) -> None:
        monkeypatch.setattr(master_facts, "FPS_TOLERANCE", 0.5)

        assert len(fact_problems(replace(good, fps=found), spec)) == problems

    def test_the_tolerance_is_the_one_the_delivery_uses(
        self, good: MediaFacts, spec: MasterSpec
    ) -> None:
        tolerance = deliver.FPS_TOLERANCE

        assert fact_problems(replace(good, fps=25.0 + tolerance / 2), spec) == []
        assert fact_problems(replace(good, fps=25.0 + tolerance * 2), spec) != []


class TestTheSpecIsChecked:
    @pytest.mark.parametrize("field", COUNT_FIELDS)
    @pytest.mark.parametrize(
        "value",
        [0, -1, True, False, 1.5, 30.0, float("nan"), float("inf"), "5", None, Fraction(7, 2)],
        ids=value_id,
    )
    def test_a_count_that_is_not_a_whole_number_of_one_or_more_is_refused_by_name(
        self, field: str, value: object
    ) -> None:
        with pytest.raises(ValueError, match=rf"^{field} must be a whole number, 1 or more"):
            MasterSpec(**{**project_numbers(25), field: value})

    @pytest.mark.parametrize("field", COUNT_FIELDS)
    @pytest.mark.parametrize("value", [np.int64(5), np.int32(5), 5], ids=value_id)
    def test_a_count_is_kept_as_a_plain_whole_number(self, field: str, value: object) -> None:
        spec = MasterSpec(**{**project_numbers(25), field: value})

        assert getattr(spec, field) == 5
        assert type(getattr(spec, field)) is int

    def test_a_huge_count_is_kept_whole_and_not_turned_into_a_float(self) -> None:
        spec = MasterSpec(**{**project_numbers(25), "frames": 10**400})

        assert spec.frames == 10**400

    @pytest.mark.parametrize(
        "value",
        [0, 0.0, -25, True, False, float("nan"), float("inf"), -float("inf"), "25", None, 10**400],
        ids=value_id,
    )
    def test_a_frame_rate_that_is_not_a_positive_number_is_refused_by_name(
        self, value: object
    ) -> None:
        with pytest.raises(ValueError, match=r"^fps must be a positive number"):
            MasterSpec(**{**project_numbers(25), "fps": value})

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (25, 25.0),
            (np.float64(23.976), 23.976),
            (np.float32(25.0), 25.0),
            (0.001, 0.001),
        ],
        ids=value_id,
    )
    def test_a_frame_rate_is_kept_as_a_plain_float(self, value: object, expected: float) -> None:
        spec = MasterSpec(**{**project_numbers(25), "fps": value})

        assert spec.fps == expected
        assert type(spec.fps) is float

    @pytest.mark.parametrize("field", TEXT_FIELDS)
    @pytest.mark.parametrize("value", ["", "  ", "\t\n", None, 5, b"prores"], ids=value_id)
    def test_a_fact_that_is_no_name_is_refused_by_name(self, field: str, value: object) -> None:
        with pytest.raises(ValueError, match=rf"^{field} must be a non-empty text"):
            MasterSpec(**{**project_numbers(25), field: value})

    def test_a_spec_made_from_another_is_checked_again(self, spec: MasterSpec) -> None:
        with pytest.raises(ValueError, match=r"^frames must be a whole number"):
            replace(spec, frames=0)

    def test_the_first_bad_field_is_the_one_named(self) -> None:
        with pytest.raises(ValueError, match=r"^width must be"):
            MasterSpec(**{**project_numbers(25), "width": 0, "fps": 0})


class TestTheInputsOfTheCheck:
    @pytest.mark.parametrize("facts", [None, {}, (1920, 1080), "prores", 5], ids=value_id)
    def test_something_that_is_not_the_facts_of_a_file_is_refused_and_shown(
        self, spec: MasterSpec, facts: object
    ) -> None:
        with pytest.raises(ValueError, match=re.escape(f"got {facts!r}")) as caught:
            fact_problems(facts, spec)  # type: ignore[arg-type]

        assert str(caught.value).startswith("facts must be the MediaFacts of a file")

    @pytest.mark.parametrize("wrong", [None, {}, "HQ", 5], ids=value_id)
    def test_something_that_is_not_a_spec_is_refused_and_shown(
        self, good: MediaFacts, wrong: object
    ) -> None:
        with pytest.raises(ValueError, match=re.escape(f"got {wrong!r}")) as caught:
            fact_problems(good, wrong)  # type: ignore[arg-type]

        assert str(caught.value).startswith("spec must be a MasterSpec")

    def test_the_facts_are_checked_before_the_spec(self) -> None:
        with pytest.raises(ValueError, match=r"^facts must be"):
            fact_problems(None, None)  # type: ignore[arg-type]


class TestTheLog:
    def test_a_clean_container_is_logged_with_no_problems(
        self, good: MediaFacts, spec: MasterSpec, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger=LOGGER):
            fact_problems(good, spec)

        assert [record.getMessage() for record in caplog.records] == [
            "master facts checked: 0 problem(s)"
        ]

    def test_the_number_of_problems_is_logged(
        self, good: MediaFacts, spec: MasterSpec, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger=LOGGER):
            fact_problems(replace(good, frames=1, width=1), spec)

        assert caplog.records[0].getMessage() == "master facts checked: 2 problem(s)"
