"""The recipe switches of a delivery spec: the words they add to command lines, what they refuse."""

from __future__ import annotations

import inspect
import itertools
import math
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from deliver_docs import (
    GOOD_FACTS,
    MASTER_FACTS,
    MASTER_LOUDNESS,
    PRESET_TAGS,
    SPEC,
    FakeFfmpeg,
    changed,
    exactly,
    joined,
)
from dvrkit.commands import CommandError, run_with_closed_stdin
from dvrkit.deliver import ColourTags, DeliveryError, DeliverySpec, MasterFormatError, gop_frames
from dvrkit.deliver_finish import finish_chain
from dvrkit.deliver_qc import colour_problems
from dvrkit.deliver_run import Deliverer

PLATFORM_TAGS = ColourTags("bt709", "bt709", "bt709", "tv")
PLATFORM = replace(
    SPEC,
    colour=PLATFORM_TAGS,
    gop_seconds=0.5,
    closed_gop=True,
    level="4.2",
    plain_container=True,
    oversampled_limiter=True,
    retag_colour=True,
)
TRIM = "atrim=start_sample=1024,asetpts=PTS-STARTPTS"
DEFAULT_CONTAINER = ("-movflags", "+faststart", "-write_tmcd", "0")
PLAIN_CONTAINER = joined(
    ("-movflags", "+faststart+negative_cts_offsets", "-use_editlist", "0"),
    ("-write_tmcd", "0", "-map_metadata", "-1", "-map_chapters", "-1"),
)
# What ffmpeg 6.1.1 prints for a map that matches nothing; the first line is cut from errors.
NO_SOUND_COMPLAINT = (
    b"Stream map '0:a:0' matches no streams.\n"
    b"Failed to set value '0:a:0' for option 'map': Invalid argument\n"
    b"Error parsing options for output file -.\n"
    b"Error opening output files: Invalid argument\n"
)
NO_SOUND_MESSAGE = "film.mp4 has no audio stream, so there is no loudness to measure"
EncodeWords = Callable[..., tuple[str, ...]]


@pytest.fixture
def ffmpeg(tmp_path: Path) -> FakeFfmpeg:
    return FakeFfmpeg(tmp_path)


@pytest.fixture
def master(tmp_path: Path, ffmpeg: FakeFfmpeg) -> Path:
    return ffmpeg.add_master(tmp_path / "master.mov", MASTER_FACTS, MASTER_LOUDNESS)


@pytest.fixture
def encode_words(tmp_path: Path, ffmpeg: FakeFfmpeg, master: Path) -> EncodeWords:
    """The encode command line of a spec without the name of its partial output."""
    names = itertools.count()

    def words(spec: DeliverySpec, audio_filter: str = "anull") -> tuple[str, ...]:
        before = len(ffmpeg.commands("encode"))
        Deliverer(spec, run=ffmpeg).encode(master, tmp_path / f"out{next(names)}.mp4", audio_filter)
        return ffmpeg.commands("encode")[before][:-1]

    return words


def without_run(words: Sequence[str], run: Sequence[str]) -> tuple[str, ...]:
    """The words minus the first stretch equal to `run`; unchanged when there is none."""
    for start in range(len(words) - len(run) + 1):
        if tuple(words[start : start + len(run)]) == tuple(run):
            return (*words[:start], *words[start + len(run) :])
    return tuple(words)


def filter_of(words: Sequence[str]) -> str:
    return words[words.index("-af") + 1]


def without_filter(words: Sequence[str]) -> tuple[str, ...]:
    return without_run(words, ("-af", filter_of(words)))


class TestSwitchesAreOffByDefault:
    def test_the_vertical_preset_leaves_every_switch_off_but_the_oversampled_limiter(self) -> None:
        assert (
            SPEC.gop_seconds,
            SPEC.closed_gop,
            SPEC.level,
            SPEC.plain_container,
            SPEC.oversampled_limiter,
            SPEC.retag_colour,
        ) == (None, False, None, False, True, False)

    @pytest.mark.parametrize(("seconds", "stored"), [(1, 1.0), (np.float32(0.5), 0.5)])
    def test_the_gap_is_kept_as_a_plain_float(self, seconds: object, stored: float) -> None:
        kept = changed(SPEC, gop_seconds=seconds).gop_seconds

        assert type(kept) is float
        assert kept == stored


BAD_SWITCHES = [
    pytest.param("gop_seconds", 0, "gop_seconds must be a positive", id="zero gap"),
    pytest.param("gop_seconds", -0.5, "gop_seconds must be a positive", id="negative gap"),
    pytest.param("gop_seconds", math.nan, "gop_seconds must be a positive", id="nan gap"),
    pytest.param("gop_seconds", True, "gop_seconds must be a positive", id="bool gap"),
    pytest.param("gop_seconds", "0.5", "gop_seconds must be a positive", id="text gap"),
    pytest.param("gop_seconds", 0.01, "shorter than one frame at 30 fps", id="gap under a frame"),
    pytest.param("gop_seconds", 0.0333, "shorter than one frame at 30 fps", id="just under one"),
    pytest.param("level", "4", "level must look like 4.2", id="level without decimal"),
    pytest.param("level", "4.20", "level must look like 4.2", id="level with two decimals"),
    pytest.param("level", 4.2, "level must look like 4.2", id="level as number"),
    pytest.param("level", "", "level must look like 4.2", id="empty level"),
    pytest.param("level", "4.2 -x", "level must look like 4.2", id="level with an option"),
    pytest.param("closed_gop", 1, "closed_gop must be True or False", id="closed_gop as int"),
    pytest.param("plain_container", "yes", "plain_container must be True", id="plain as text"),
    pytest.param("oversampled_limiter", None, "oversampled_limiter must be", id="limiter none"),
    pytest.param("retag_colour", 0, "retag_colour must be True or False", id="retag as int"),
]


class TestSwitchChecks:
    @pytest.mark.parametrize(("name", "value", "message"), BAD_SWITCHES)
    def test_a_bad_switch_is_refused_and_named(
        self, name: str, value: object, message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            changed(SPEC, **{name: value})

    # The last two fall short of one frame by 5e-7 and by exactly the 1e-6 the check forgives.
    @pytest.mark.parametrize(
        ("fps", "seconds"),
        [(30, 1 / 30), (30, (1 - 5e-7) / 30), (24, 0.041666625)],
        ids=["one frame", "float noise", "the tolerance"],
    )
    def test_a_gap_of_one_frame_is_allowed_to_within_float_noise(
        self, fps: float, seconds: float
    ) -> None:
        assert replace(SPEC, fps=fps, gop_seconds=seconds).gop_seconds == seconds


class TestGopFrames:
    @pytest.mark.parametrize(
        ("seconds", "fps", "frames"),
        [
            (0.5, 30, 15),
            (2.0, 30, 60),
            (0.5, 29.97, 14),
            (0.51, 30, 15),
            (1.16, 25, 29),
            (1 / 30, 30, 1),
        ],
    )
    def test_the_gap_is_rounded_down_to_whole_frames(
        self, seconds: float, fps: float, frames: int
    ) -> None:
        assert gop_frames(replace(SPEC, fps=fps, gop_seconds=seconds)) == frames

    def test_no_gap_means_no_frame_count(self) -> None:
        assert gop_frames(SPEC) is None


class TestEncodeCommand:
    def test_a_platform_spec_command_line_is_pinned_word_by_word(
        self, encode_words: EncodeWords, master: Path
    ) -> None:
        assert encode_words(PLATFORM) == joined(
            ("ffmpeg", "-nostdin", "-v", "error", "-n", "-i", str(master)),
            ("-map", "0:v:0", "-map", "0:a:0"),
            ("-c:v", "libx264", "-preset", "slow", "-profile:v", "high", "-pix_fmt", "yuv420p"),
            ("-b:v", "10M", "-maxrate", "12M", "-bufsize", "24M", "-fps_mode", "cfr"),
            ("-level:v", "4.2", "-g", "15", "-keyint_min", "15", "-sc_threshold", "0", "-bf", "2"),
            ("-x264-params", "open-gop=none"),
            ("-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"),
            ("-color_range", "tv", "-af", f"anull,{TRIM}"),
            ("-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"),
            ("-movflags", "+faststart+negative_cts_offsets", "-use_editlist", "0"),
            ("-write_tmcd", "0", "-map_metadata", "-1", "-map_chapters", "-1", "-f", "mp4"),
        )

    @pytest.mark.parametrize(
        ("change", "added"),
        [
            pytest.param({"level": "4.1"}, ("-level:v", "4.1"), id="level"),
            pytest.param(
                {"gop_seconds": 2.0},
                ("-g", "60", "-keyint_min", "60", "-sc_threshold", "0", "-bf", "2"),
                id="gap",
            ),
            pytest.param({"closed_gop": True}, ("-x264-params", "open-gop=none"), id="closed"),
        ],
    )
    def test_a_video_switch_adds_exactly_its_own_words(
        self, encode_words: EncodeWords, change: dict[str, object], added: tuple[str, ...]
    ) -> None:
        switched = encode_words(changed(SPEC, **change))

        assert without_run(switched, added) == encode_words(SPEC)
        assert len(switched) == len(encode_words(SPEC)) + len(added)

    def test_the_plain_container_swaps_only_the_container_words(
        self, encode_words: EncodeWords
    ) -> None:
        plain = without_filter(encode_words(replace(SPEC, plain_container=True)))
        default = without_filter(encode_words(SPEC))

        assert len(plain) == len(default) - len(DEFAULT_CONTAINER) + len(PLAIN_CONTAINER)
        assert without_run(plain, PLAIN_CONTAINER) == without_run(default, DEFAULT_CONTAINER)

    @pytest.mark.parametrize(
        ("plain", "filter_text"),
        [(False, "anull"), (True, f"anull,{TRIM}")],
        ids=["default", "plain"],
    )
    def test_only_the_plain_container_cuts_the_priming_from_the_sound(
        self, encode_words: EncodeWords, plain: bool, filter_text: str
    ) -> None:
        assert filter_of(encode_words(replace(SPEC, plain_container=plain))) == filter_text

    def test_the_trim_comes_after_the_gain_and_the_limiter(self, encode_words: EncodeWords) -> None:
        chain = finish_chain(PLATFORM, 5.0)

        assert filter_of(encode_words(PLATFORM, chain)) == f"{chain},{TRIM}"

    def test_the_default_recipe_has_no_edit_list_metadata_or_keyframe_words(
        self, encode_words: EncodeWords
    ) -> None:
        words = encode_words(SPEC, finish_chain(SPEC, 5.0))

        assert not {"-use_editlist", "-map_metadata", "-map_chapters", "-level:v", "-g"} & set(
            words
        )
        assert not any(word.startswith("-x264") for word in words)


class TestEveryFfmpegCommandLine:
    @pytest.mark.parametrize("spec", [SPEC, PLATFORM], ids=["default", "platform"])
    def test_none_of_them_can_wait_for_a_keypress(
        self, tmp_path: Path, ffmpeg: FakeFfmpeg, master: Path, spec: DeliverySpec
    ) -> None:
        Deliverer(spec, run=ffmpeg).deliver(master, tmp_path / "out.mp4", tmp_path / "cover.png")

        ffmpeg_calls = [call for call in ffmpeg.calls if call.command[0] == "ffmpeg"]
        assert {call.kind for call in ffmpeg_calls} == {"measure", "encode", "cover"}
        assert {call.command[1] for call in ffmpeg_calls} == {"-nostdin"}

    def test_the_default_runner_gives_the_program_no_input(self) -> None:
        assert inspect.signature(Deliverer).parameters["run"].default is run_with_closed_stdin


class TestOversampledLimiter:
    def test_the_limiter_runs_at_192_khz_and_comes_back_to_the_sample_rate(self) -> None:
        assert finish_chain(PLATFORM, 5.0) == (
            "volume=5.00dB,aresample=192000,"
            "alimiter=limit=0.7943:attack=5:release=50:level=disabled:latency=1,"
            "aresample=48000"
        )

    def test_it_comes_back_to_the_rate_of_the_spec(self) -> None:
        assert finish_chain(replace(PLATFORM, sample_rate=44100), 0.0).endswith(",aresample=44100")

    def test_the_vertical_preset_limits_at_192_khz_like_the_platform_files(self) -> None:
        assert finish_chain(SPEC, 5.0) == finish_chain(PLATFORM, 5.0)

    def test_with_the_switch_off_the_chain_does_not_resample(self) -> None:
        assert finish_chain(replace(SPEC, oversampled_limiter=False), 5.0) == (
            "volume=5.00dB,alimiter=limit=0.7943:attack=5:release=50:level=disabled:latency=1"
        )


class TestRetaggedColour:
    def test_a_master_with_other_tags_is_no_problem_when_retagging_is_asked_for(self) -> None:
        delivered = replace(GOOD_FACTS, colour=PLATFORM_TAGS)

        assert colour_problems(PLATFORM, delivered, MASTER_FACTS) == []

    def test_without_the_switch_the_same_file_counts_as_a_renamed_picture(self) -> None:
        delivered = replace(GOOD_FACTS, colour=PLATFORM_TAGS)

        (problem,) = colour_problems(replace(PLATFORM, retag_colour=False), delivered, MASTER_FACTS)

        assert problem == (
            "the master says bt709/bt470m/bt709 but the file says bt709/bt709/bt709: "
            "its picture is renamed"
        )

    def test_wrong_tags_on_the_file_are_reported_even_when_retagging(self) -> None:
        delivered = replace(GOOD_FACTS, colour=PRESET_TAGS)

        assert colour_problems(PLATFORM, delivered, MASTER_FACTS) == [
            "colour tags are bt709/bt470m/bt709/tv, not bt709/bt709/bt709/tv"
        ]


class TestMeterOnAFileWithoutSound:
    def test_the_missing_sound_is_named_instead_of_ffmpegs_stream_map_complaint(
        self, ffmpeg: FakeFfmpeg
    ) -> None:
        ffmpeg.failures["measure"] = subprocess.CalledProcessError(
            234, ["ffmpeg"], stderr=NO_SOUND_COMPLAINT
        )

        with pytest.raises(DeliveryError, match=exactly(NO_SOUND_MESSAGE)) as caught:
            Deliverer(SPEC, run=ffmpeg).measure_loudness(Path("film.mp4"))

        assert isinstance(caught.value.__cause__, CommandError)

    @pytest.mark.parametrize(
        "failure",
        [
            subprocess.CalledProcessError(1, ["ffmpeg"], stderr=b"film.mp4: Invalid data\n"),
            FileNotFoundError("ffmpeg"),
            subprocess.TimeoutExpired(["ffmpeg"], 300),
        ],
        ids=["other failure", "no program", "timeout"],
    )
    def test_any_other_failure_of_the_meter_is_not_blamed_on_the_file(
        self, ffmpeg: FakeFfmpeg, failure: BaseException
    ) -> None:
        ffmpeg.failures["measure"] = failure

        with pytest.raises(CommandError) as caught:
            Deliverer(SPEC, run=ffmpeg).measure_loudness(Path("film.mp4"))

        assert not isinstance(caught.value, DeliveryError)

    def test_a_program_that_could_not_run_is_not_a_file_without_sound(
        self, ffmpeg: FakeFfmpeg
    ) -> None:
        ffmpeg.failures["measure"] = OSError("for option 'map'")

        with pytest.raises(CommandError, match="could not run") as caught:
            Deliverer(SPEC, run=ffmpeg).measure_loudness(Path("film.mp4"))

        assert caught.value.ran is False

    def test_a_working_meter_runs_no_second_program(self, ffmpeg: FakeFfmpeg, master: Path) -> None:
        Deliverer(SPEC, run=ffmpeg).measure_loudness(master)

        assert ffmpeg.kinds() == ["measure"]


class TestMasterFormat:
    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            (
                {"width": 1920, "height": 1080},
                "master is 1920x1080 at 30.00 fps, expected 1080x1920",
            ),
            ({"fps": 24.0}, "master is 1080x1920 at 24.00 fps, expected 1080x1920 at 30"),
            ({"sample_rate": 44100}, "master sound is 44100 Hz with 2 channels, expected 48000 Hz"),
            ({"channels": 1}, "master sound is 48000 Hz with 1 channels, expected 48000 Hz with 2"),
        ],
        ids=["size", "rate", "sample rate", "channels"],
    )
    def test_a_master_of_another_shape_is_a_format_error(
        self, tmp_path: Path, ffmpeg: FakeFfmpeg, changes: dict[str, object], message: str
    ) -> None:
        facts = changed(MASTER_FACTS, **changes)
        odd = ffmpeg.add_master(tmp_path / "odd.mov", facts, MASTER_LOUDNESS)

        with pytest.raises(MasterFormatError, match=message):
            Deliverer(SPEC, run=ffmpeg).require_master(odd)

    def test_a_missing_master_is_no_format_error(self, tmp_path: Path, ffmpeg: FakeFfmpeg) -> None:
        with pytest.raises(DeliveryError, match="master not found") as caught:
            Deliverer(SPEC, run=ffmpeg).require_master(tmp_path / "none.mov")

        assert not isinstance(caught.value, MasterFormatError)

    def test_a_master_of_the_right_shape_gives_its_facts(
        self, ffmpeg: FakeFfmpeg, master: Path
    ) -> None:
        assert Deliverer(SPEC, run=ffmpeg).require_master(master) == MASTER_FACTS
