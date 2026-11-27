"""The platform recipe run by the real ffmpeg on tiny clips: container, GOP, sound, limiter."""

from __future__ import annotations

import subprocess
from array import array
from dataclasses import replace
from pathlib import Path

import pytest
from deliver_docs import SPEC, exactly
from dvrkit.commands import BytesRunner, run_with_closed_stdin
from dvrkit.deliver import DeliveryError, DeliverySpec
from dvrkit.deliver_args import PRIMING_TRIM
from dvrkit.deliver_finish import finish_chain
from dvrkit.deliver_run import Deliverer
from dvrkit.mp4_boxes import Mp4BoxWalker, Mp4Layout
from dvrkit.probe import MediaFacts, Rate
from dvrkit.verify_readers import FileMeasures
from media_files import requires_ffmpeg
from test_deliver_real import click_positions
from test_deliver_recipe import PLATFORM

TINY = replace(PLATFORM, width=64, height=36)
FLASH_FRAME = 15
CLICK_SAMPLE = 24000
# AAC puts 1024 samples of priming before the sound: 21.3 ms at 48 kHz.
PRIMING_S = 1024 / 48000
MASTER_TITLE = "master title"
# Samples of a 12 kHz wave at this phase peak at 0.64 while the wave between them reaches 0.9.
INTER_SAMPLE_WAVE = "0.9*sin(2*PI*12000*t+PI/4)"


def run(command: list[str]) -> bytes:
    done = subprocess.run(command, capture_output=True, check=True, stdin=subprocess.DEVNULL)
    return done.stdout


def lavfi(*sources: str) -> list[str]:
    command = ["ffmpeg", "-nostdin", "-v", "error", "-y"]
    for source in sources:
        command += ["-f", "lavfi", "-i", source]
    return command


def make_sync_master(path: Path) -> Path:
    """A 2 s ProRes master like Resolve's: a white frame and a click at one moment, a timecode."""
    flash = "drawbox=w=iw:h=ih:color=white:t=fill:enable='eq(n," + str(FLASH_FRAME) + ")'"
    picture = f"color=c=black:s=64x36:r=30:d=2,{flash}"
    click = f"0.5*eq(n\\,{CLICK_SAMPLE})"
    command = lavfi(picture, f"aevalsrc={click}|{click}:s=48000:d=2")
    command += ["-c:v", "prores_ks", "-profile:v", "2", "-pix_fmt", "yuv422p10le"]
    command += ["-c:a", "pcm_s16le", "-timecode", "01:00:00:00"]
    run([*command, "-metadata", f"title={MASTER_TITLE}", str(path)])
    return path


def decoded(path: Path, *options: str) -> bytes:
    return run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), *options, "-"])


def click_ms(path: Path) -> float:
    """Where the loudest sample of the sound sits, in milliseconds."""
    samples = array("f")
    samples.frombytes(decoded(path, "-map", "0:a:0", "-ac", "1", "-f", "f32le"))
    return max(range(len(samples)), key=lambda at: abs(samples[at])) * 1000 / 48000


def flash_ms(path: Path) -> float:
    """Where the brightest frame of the picture sits, in milliseconds."""
    frames = decoded(path, "-map", "0:v:0", "-vf", "scale=1:1,format=gray", "-f", "rawvideo")
    return max(range(len(frames)), key=frames.__getitem__) * 1000 / 30


def sound_lead_ms(path: Path) -> float:
    """How much later than the picture the sound plays the moment both were marked."""
    return click_ms(path) - flash_ms(path)


def facts_of(path: Path) -> MediaFacts:
    return FileMeasures(path).facts()


def stream_starts(path: Path) -> tuple[float | None, float | None]:
    facts = facts_of(path)
    assert facts.video is not None
    assert facts.audio is not None
    return facts.video.start_s, facts.audio.start_s


def sound_extra_length(path: Path) -> float:
    """How much longer the sound stream is than the picture stream, in seconds."""
    facts = facts_of(path)
    assert facts.video is not None
    assert facts.audio is not None
    assert facts.video.duration_s is not None
    assert facts.audio.duration_s is not None
    return facts.audio.duration_s - facts.video.duration_s


def layout_of(path: Path) -> Mp4Layout:
    return Mp4BoxWalker().walk(path)


def without_trim(
    command: list[str], *, capture_output: bool, timeout: float, check: bool
) -> subprocess.CompletedProcess[bytes]:
    """Runs the command as given but with the priming trim cut out of the audio filter."""
    words = [word.replace(f",{PRIMING_TRIM}", "") for word in command]
    return run_with_closed_stdin(words, capture_output=capture_output, timeout=timeout, check=check)


def encoded(spec: DeliverySpec, master: Path, out: Path, runner: BytesRunner) -> Path:
    Deliverer(spec, run=runner).encode(master, out, "anull")
    return out


@pytest.fixture(scope="module")
def sync_master(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return make_sync_master(tmp_path_factory.mktemp("sync") / "master.mov")


@pytest.fixture(scope="module")
def trimmed(sync_master: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("trimmed") / "out.mp4"
    return encoded(TINY, sync_master, out, run_with_closed_stdin)


@pytest.fixture(scope="module")
def untrimmed(sync_master: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("untrimmed") / "out.mp4"
    return encoded(TINY, sync_master, out, without_trim)


@pytest.fixture(scope="module")
def with_edit_lists(sync_master: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("default_container") / "out.mp4"
    return encoded(replace(TINY, plain_container=False), sync_master, out, run_with_closed_stdin)


@requires_ffmpeg
class TestPlainContainer:
    def test_the_index_comes_first_and_there_is_no_edit_list_or_timecode(
        self, trimmed: Path
    ) -> None:
        layout = layout_of(trimmed)

        assert layout.moov_first is True
        assert layout.edit_list_count == 0
        assert layout.timecode_tracks == ()
        assert layout.problems == ()

    def test_it_holds_one_picture_and_one_sound_and_nothing_else(self, trimmed: Path) -> None:
        layout = layout_of(trimmed)

        assert [track.kind for track in layout.tracks] == ["video", "audio"]
        assert layout.uuid_boxes == ()
        assert layout.family == "mp4"

    def test_the_title_of_the_master_does_not_travel(
        self, sync_master: Path, trimmed: Path
    ) -> None:
        assert facts_of(sync_master).tags["title"] == MASTER_TITLE
        assert "title" not in facts_of(trimmed).tags

    def test_the_default_container_keeps_its_edit_lists(self, with_edit_lists: Path) -> None:
        assert layout_of(with_edit_lists).edit_list_count > 0


@requires_ffmpeg
class TestVideoOfTheRecipe:
    def test_the_picture_is_h264_high_at_level_4_2_progressive_and_tagged(
        self, trimmed: Path
    ) -> None:
        video = facts_of(trimmed).video

        assert video is not None
        assert (video.profile, video.level, video.pix_fmt, video.field_order) == (
            "High",
            42,
            "yuv420p",
            "progressive",
        )
        assert (video.colour_space, video.colour_transfer, video.colour_primaries) == (
            "bt709",
            "bt709",
            "bt709",
        )
        assert video.colour_range == "tv"
        assert video.r_frame_rate == video.avg_frame_rate == Rate(30, 1)

    def test_a_keyframe_comes_every_half_second_and_the_gop_is_closed(self, trimmed: Path) -> None:
        measures = FileMeasures(trimmed)

        assert measures.keyframes() == pytest.approx((0.0, 0.5, 1.0, 1.5))
        assert measures.open_gop().open is False


@requires_ffmpeg
class TestWhereTheSoundStarts:
    def test_the_master_itself_is_in_sync(self, sync_master: Path) -> None:
        assert sound_lead_ms(sync_master) == pytest.approx(0.0, abs=0.1)

    def test_with_the_trim_the_click_lands_on_the_frame_of_the_flash(self, trimmed: Path) -> None:
        assert sound_lead_ms(trimmed) == pytest.approx(0.0, abs=0.1)

    def test_without_the_trim_the_sound_is_late_by_the_priming(self, untrimmed: Path) -> None:
        assert sound_lead_ms(untrimmed) == pytest.approx(PRIMING_S * 1000, abs=0.1)

    @pytest.mark.parametrize("which", ["trimmed", "untrimmed"])
    def test_the_first_packets_start_together_either_way(
        self, request: pytest.FixtureRequest, which: str
    ) -> None:
        assert stream_starts(request.getfixturevalue(which)) == (0.0, 0.0)

    @pytest.mark.parametrize(("which", "extra_s"), [("trimmed", 0.0), ("untrimmed", PRIMING_S)])
    def test_the_priming_shows_as_extra_length_of_the_sound(
        self, request: pytest.FixtureRequest, which: str, extra_s: float
    ) -> None:
        extra = sound_extra_length(request.getfixturevalue(which))

        assert extra == pytest.approx(extra_s, abs=0.001)


@requires_ffmpeg
class TestLimiterAtHighRate:
    def test_peaks_between_samples_pass_a_limiter_at_48_khz_but_not_at_192_khz(
        self, tmp_path: Path
    ) -> None:
        tone = tmp_path / "tone.wav"
        both_channels = f"aevalsrc={INTER_SAMPLE_WAVE}|{INTER_SAMPLE_WAVE}:s=48000:d=1"
        run([*lavfi(both_channels), "-c:a", "pcm_s16le", str(tone)])
        deliverer = Deliverer(SPEC)

        plain = deliverer.measure_loudness(
            tone, finish_chain(replace(SPEC, oversampled_limiter=False), 0.0)
        )
        oversampled = deliverer.measure_loudness(tone, finish_chain(SPEC, 0.0))

        assert plain.true_peak > SPEC.max_true_peak
        assert oversampled.true_peak == pytest.approx(SPEC.limiter_ceiling_db, abs=0.1)

    def test_the_oversampled_limiter_neither_delays_the_sound_nor_loses_its_end(self) -> None:
        clicks = [0, 100, 239, 24000, 47900, 47999]

        assert click_positions(clicks, finish_chain(PLATFORM, 0.0)) == clicks


@requires_ffmpeg
class TestMeterOnAFileWithoutSound:
    def test_the_real_ffmpeg_message_is_recognised(self, tmp_path: Path) -> None:
        silent = tmp_path / "film.mp4"
        run([*lavfi("color=c=gray:s=64x36:r=30:d=1"), "-c:v", "libx264", str(silent)])

        with pytest.raises(
            DeliveryError,
            match=exactly("film.mp4 has no audio stream, so there is no loudness to measure"),
        ):
            Deliverer(SPEC).measure_loudness(silent)
