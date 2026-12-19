"""FileMeasures reads one file: scripted programs for the corners, real clips for the rest."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path

import mp4_docs as md
import pytest
from dvrkit.deliver import Loudness
from dvrkit.mp4_boxes import Mp4BoxWalker, Mp4Layout, Mp4ReadError
from dvrkit.verify_model import (
    DecodeResult,
    MeasureError,
    Measures,
    OpenGop,
    ToolMissingError,
    has_loudness,
)
from dvrkit.verify_readers import (
    SETTINGS_LENGTH,
    SETTINGS_WINDOW,
    FileMeasures,
    FileUnavailableError,
    Limits,
    Tools,
    gop_from_settings,
)
from media_files import ClipSpec, make_clip, requires_ffmpeg
from probe_docs import (
    FakeFfprobe,
    audio_stream,
    completed,
    printed,
    probe_document,
    truncated_copy,
    video_stream,
)

SETTINGS = b"x264 - core 164 r3108 - H.264/MPEG-4 AVC codec - options: cabac=1 open_gop=0 ref=3"
SUMMARY = (
    "Summary:\n\n  Integrated loudness:\n    I:         -14.2 LUFS\n"
    "    Threshold: -24.2 LUFS\n\n  True peak:\n    Peak:       -1.4 dBFS\n"
)
TIMES = b"2.000000\n0.000000\nN/A\n\nnan\ninf\n2.000000\n0.500000\n"


def done(
    stdout: bytes = b"", stderr: bytes = b"", code: int = 0
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.CompletedProcess(["x"], code, stdout, stderr)


class FakeRun:
    """A runner that answers per program from a script and, like subprocess.run, honours check."""

    def __init__(self, **replies: subprocess.CompletedProcess[bytes] | BaseException) -> None:
        self.replies = replies
        self.calls: list[tuple[list[str], dict[str, object]]] = []

    def __call__(
        self, argv: Sequence[str], **options: object
    ) -> subprocess.CompletedProcess[bytes]:
        self.calls.append((list(argv), options))
        reply = self.replies[Path(argv[0]).name]
        if isinstance(reply, BaseException):
            raise reply
        if options.get("check") and reply.returncode != 0:
            raise subprocess.CalledProcessError(
                reply.returncode, list(argv), reply.stdout, reply.stderr
            )
        return reply

    def only_call(self) -> tuple[list[str], dict[str, object]]:
        assert len(self.calls) == 1, self.calls
        return self.calls[0]


class CountingWalker(Mp4BoxWalker):
    def __init__(self) -> None:
        super().__init__()
        self.walks = 0

    def walk(self, path: str | os.PathLike[str]) -> Mp4Layout:
        self.walks += 1
        return super().walk(path)


class BrokenWalker(Mp4BoxWalker):
    def walk(self, path: str | os.PathLike[str]) -> Mp4Layout:
        raise Mp4ReadError("'clip.mp4' cannot be read (Permission denied)")


def installed(name: str) -> str:
    return f"/usr/bin/{name}"


def tools(**changes: object) -> Tools:
    """Tools whose programs all seem to be installed, with some of them replaced."""
    return Tools(**{"which": installed, **changes})  # type: ignore[arg-type]


def mp4_of(folder: Path, payload: bytes = bytes(64), before_media: bytes = b"") -> Path:
    """A file with the index first and these bytes as its media data."""
    tracks = md.trak("vide", "avc1", 1) + md.trak("soun", "mp4a", 2)
    path = folder / "clip.mp4"
    path.write_bytes(md.ftyp() + md.moov(tracks) + before_media + md.box("mdat", payload))
    return path


@pytest.fixture
def clip(tmp_path: Path) -> Path:
    return mp4_of(tmp_path)


def measuring(clip: Path, **changes: object) -> FileMeasures:
    return FileMeasures(clip, tools(**changes))


class TestLimits:
    @pytest.mark.parametrize("name", ["probe", "keyframes", "decode", "loudness"])
    def test_every_limit_must_be_positive(self, name: str) -> None:
        with pytest.raises(ValueError, match=f"{name} time limit"):
            Limits(**{name: 0})


class TestGopFromSettings:
    def test_a_zero_says_closed(self) -> None:
        assert gop_from_settings(SETTINGS) == OpenGop(False, "x264 wrote open_gop=0")

    @pytest.mark.parametrize("value", ["1", "2"])
    def test_any_other_number_says_open(self, value: str) -> None:
        found = gop_from_settings(SETTINGS.replace(b"open_gop=0", b"open_gop=" + value.encode()))
        assert found == OpenGop(True, f"x264 wrote open_gop={value}")

    def test_bytes_without_the_encoders_signature_say_nothing(self) -> None:
        found = gop_from_settings(b"open_gop=0 and nothing else")
        assert found == OpenGop(None, "the stream carries no x264 settings text to read it from")

    def test_settings_that_leave_the_option_out_say_nothing(self) -> None:
        found = gop_from_settings(b"x264 - core 164 - options: cabac=1 ref=3")
        assert found == OpenGop(
            None, "the x264 settings text in the stream does not mention open_gop"
        )

    def test_an_option_before_the_signature_is_not_the_encoders(self) -> None:
        assert gop_from_settings(b"open_gop=1 " + SETTINGS).open is False

    def test_an_option_far_behind_the_signature_is_not_the_encoders(self) -> None:
        far = b"x264 - core 164" + bytes(SETTINGS_LENGTH) + b" open_gop=1"
        assert gop_from_settings(far).open is None

    def test_a_longer_option_name_is_not_the_option(self) -> None:
        assert gop_from_settings(b"x264 - core 164 noopen_gop=1").open is None


class TestOpening:
    @pytest.mark.parametrize("path", ["", 5, None])
    def test_a_path_must_be_text_or_a_path(self, path: object) -> None:
        with pytest.raises(ValueError, match="path must be a non-empty text or a path"):
            FileMeasures(path, tools())  # type: ignore[arg-type]

    def test_a_missing_file_is_named(self, tmp_path: Path) -> None:
        with pytest.raises(FileUnavailableError) as raised:
            FileMeasures(tmp_path / "gone.mp4", tools())
        assert str(raised.value) == "'gone.mp4' cannot be read (No such file or directory)"

    def test_a_directory_is_no_file(self, tmp_path: Path) -> None:
        with pytest.raises(FileUnavailableError, match="is not a regular file"):
            FileMeasures(tmp_path, tools())

    def test_a_pipe_is_not_opened(self, tmp_path: Path) -> None:
        pipe = tmp_path / "pipe.mp4"
        os.mkfifo(pipe)
        with pytest.raises(
            FileUnavailableError, match=re.escape("'pipe.mp4' is not a regular file")
        ):
            FileMeasures(pipe, tools())

    def test_a_name_with_a_null_byte_is_refused_not_crashed_on(self) -> None:
        with pytest.raises(FileUnavailableError, match=r"embedded null (?:byte|character in path)"):
            FileMeasures("a\0b.mp4", tools())

    def test_a_long_name_is_cut_in_the_message(self, tmp_path: Path) -> None:
        with pytest.raises(FileUnavailableError) as raised:
            FileMeasures(tmp_path / ("n" * 400), tools())
        assert str(raised.value).startswith("'" + "n" * 118 + "… cannot be read")

    @pytest.mark.parametrize(
        ("on_path", "words"),
        [
            ({}, "ffprobe and ffmpeg not found on PATH"),
            ({"ffprobe": installed("ffprobe")}, "ffmpeg not found on PATH"),
            ({"ffmpeg": installed("ffmpeg")}, "ffprobe not found on PATH"),
        ],
    )
    def test_missing_programs_end_the_run_before_any_measuring(
        self, clip: Path, on_path: dict[str, str], words: str
    ) -> None:
        with pytest.raises(ToolMissingError, match=f"^{words}; install FFmpeg"):
            FileMeasures(clip, Tools(which=on_path.get))

    def test_a_missing_file_is_reported_before_missing_programs(self, tmp_path: Path) -> None:
        with pytest.raises(FileUnavailableError):
            FileMeasures(tmp_path / "gone.mp4", Tools(which=lambda name: None))

    def test_the_path_may_be_text_or_a_path(self, clip: Path) -> None:
        assert measuring(clip).layout() == measuring(str(clip)).layout()  # type: ignore[arg-type]

    def test_it_stands_in_for_the_measures_the_gate_asks_for(self, clip: Path) -> None:
        stands_in: Measures = measuring(clip)
        assert stands_in is not None


class TestFacts:
    def test_facts_come_from_one_ffprobe_run(self, clip: Path) -> None:
        ffprobe = FakeFfprobe(printed(probe_document(video_stream(), audio_stream())))
        measures = measuring(clip, ffprobe=ffprobe)
        first = measures.facts()
        assert measures.facts() is first
        assert first.video is not None
        assert first.audio is not None
        assert len(ffprobe.calls) == 1

    def test_the_limit_reaches_ffprobe(self, clip: Path) -> None:
        ffprobe = FakeFfprobe(printed(probe_document(video_stream())))
        measuring(clip, ffprobe=ffprobe, limits=Limits(probe=7.0)).facts()
        assert ffprobe.calls[0][1] == 7.0

    def test_a_file_ffprobe_cannot_read_fails_once_and_the_failure_is_kept(
        self, clip: Path
    ) -> None:
        ffprobe = FakeFfprobe(completed(returncode=1, stderr="Invalid data found"))
        measures = measuring(clip, ffprobe=ffprobe)
        with pytest.raises(
            MeasureError, match=re.escape("ffprobe could not read 'clip.mp4'")
        ) as first:
            measures.facts()
        with pytest.raises(MeasureError) as second:
            measures.facts()
        assert second.value is first.value
        assert len(ffprobe.calls) == 1

    def test_an_ffprobe_that_cannot_start_ends_the_run(self, clip: Path) -> None:
        ffprobe = FakeFfprobe(FileNotFoundError("no such program"))
        with pytest.raises(ToolMissingError, match="ffprobe could not be started"):
            measuring(clip, ffprobe=ffprobe).facts()

    def test_an_empty_file_has_no_facts(self, tmp_path: Path) -> None:
        empty = tmp_path / "empty.mp4"
        empty.write_bytes(b"")
        with pytest.raises(MeasureError, match=re.escape("'empty.mp4' is empty")):
            measuring(empty).facts()


class TestLayout:
    def test_the_boxes_are_walked_once(self, clip: Path) -> None:
        walker = CountingWalker()
        measures = measuring(clip, walker=walker)
        layout = measures.layout()
        assert measures.layout() is layout
        assert (walker.walks, layout.moov_first) == (1, True)

    def test_a_file_that_cannot_be_opened_is_a_measure_error(self, clip: Path) -> None:
        with pytest.raises(MeasureError, match=re.escape("'clip.mp4' cannot be read")):
            measuring(clip, walker=BrokenWalker()).layout()


class TestKeyframes:
    def test_times_are_sorted_distinct_and_finite(self, clip: Path) -> None:
        run = FakeRun(ffprobe=done(TIMES))
        assert measuring(clip, run=run).keyframes() == (0.0, 0.5, 2.0)

    def test_ffprobe_is_asked_for_the_key_frames_of_the_first_picture(self, clip: Path) -> None:
        run = FakeRun(ffprobe=done(TIMES))
        measuring(clip, run=run, limits=Limits(keyframes=33.0)).keyframes()
        argv, options = run.only_call()
        assert argv[-1] == str(clip.absolute())
        assert argv[argv.index("-select_streams") + 1] == "v:0"
        assert argv[argv.index("-skip_frame") + 1] == "nokey"
        assert argv[argv.index("-protocol_whitelist") + 1] == "file"
        assert argv[argv.index("-show_entries") + 1] == "frame=pts_time"
        assert argv[argv.index("-of") + 1] == "default=noprint_wrappers=1:nokey=1"
        assert options["timeout"] == 33.0

    def test_a_picture_without_keyframes_gives_an_empty_tuple(self, clip: Path) -> None:
        assert measuring(clip, run=FakeRun(ffprobe=done())).keyframes() == ()

    @pytest.mark.parametrize(
        ("reply", "words"),
        [
            (done(stderr=b"Invalid data found", code=1), r"ffprobe failed \(Invalid data found\)"),
            (subprocess.TimeoutExpired("ffprobe", 5), "ffprobe could not run"),
        ],
    )
    def test_a_failing_ffprobe_is_a_measure_error(
        self, clip: Path, reply: subprocess.CompletedProcess[bytes] | BaseException, words: str
    ) -> None:
        measures = measuring(clip, run=FakeRun(ffprobe=reply))
        with pytest.raises(
            MeasureError, match=f"keyframes of 'clip.mp4' could not be listed: {words}"
        ):
            measures.keyframes()


class TestOpenGop:
    def test_the_settings_are_read_at_the_start_of_the_media_data(self, tmp_path: Path) -> None:
        measures = measuring(mp4_of(tmp_path, bytes(16) + SETTINGS))
        assert measures.open_gop() == OpenGop(False, "x264 wrote open_gop=0")

    def test_settings_in_a_box_before_the_media_data_do_not_count(self, tmp_path: Path) -> None:
        free = md.box("free", SETTINGS)
        assert measuring(mp4_of(tmp_path, bytes(64), free)).open_gop().open is None

    def test_settings_after_the_first_window_are_not_looked_for(self, tmp_path: Path) -> None:
        late = mp4_of(tmp_path, bytes(SETTINGS_WINDOW) + SETTINGS)
        assert measuring(late).open_gop().open is None

    def test_settings_inside_the_first_window_are_found(self, tmp_path: Path) -> None:
        deep_inside = bytes(200_000) + SETTINGS
        assert measuring(mp4_of(tmp_path, deep_inside)).open_gop().open is False

    def test_a_file_without_media_data_cannot_say(self, tmp_path: Path) -> None:
        path = tmp_path / "bare.mp4"
        path.write_bytes(md.ftyp() + md.moov())
        found = measuring(path).open_gop()
        assert found == OpenGop(
            None, "the file has no media data box to read encoder settings from"
        )

    def test_a_file_that_cannot_be_walked_cannot_say_either(self, clip: Path) -> None:
        with pytest.raises(MeasureError, match=re.escape("'clip.mp4' cannot be read")):
            measuring(clip, walker=BrokenWalker()).open_gop()

    def test_a_file_that_vanishes_after_the_walk_is_a_measure_error(self, clip: Path) -> None:
        measures = measuring(clip)
        measures.layout()
        clip.unlink()
        with pytest.raises(MeasureError) as raised:
            measures.open_gop()
        assert str(raised.value) == (
            "'clip.mp4' cannot be read for encoder settings (No such file or directory)"
        )


class TestDecode:
    def test_a_quiet_decode_is_clean(self, clip: Path) -> None:
        result = measuring(clip, run=FakeRun(ffmpeg=done())).decode()
        assert (result, result.clean) == (DecodeResult(0), True)

    def test_complaints_are_counted_and_the_first_ones_kept(self, clip: Path) -> None:
        text = b"  first  \n\n\nsecond\nthird\nfourth\nfifth\n"
        result = measuring(clip, run=FakeRun(ffmpeg=done(stderr=text, code=1))).decode()
        assert result == DecodeResult(1, ("first", "second", "third"), 5)

    def test_a_long_complaint_is_cut(self, clip: Path) -> None:
        result = measuring(clip, run=FakeRun(ffmpeg=done(stderr=b"x" * 500, code=1))).decode()
        assert result.complaints[0] == "x" * 159 + "…"

    def test_a_failing_exit_without_words_is_kept(self, clip: Path) -> None:
        result = measuring(clip, run=FakeRun(ffmpeg=done(code=69))).decode()
        assert (result.exit_status, result.complaint_count, result.clean) == (69, 0, False)

    def test_bytes_that_are_no_text_are_replaced(self, clip: Path) -> None:
        result = measuring(clip, run=FakeRun(ffmpeg=done(stderr=b"bad \xff byte\n"))).decode()
        assert result.complaints == ("bad � byte",)

    def test_a_decode_that_never_ends_is_a_measure_error(self, clip: Path) -> None:
        run = FakeRun(ffmpeg=subprocess.TimeoutExpired("ffmpeg", 0.5))
        measures = measuring(clip, run=run, limits=Limits(decode=0.5))
        with pytest.raises(
            MeasureError, match=re.escape("ffmpeg did not finish decoding 'clip.mp4' in 0.5 s")
        ):
            measures.decode()

    def test_an_ffmpeg_that_cannot_start_is_a_measure_error(self, clip: Path) -> None:
        measures = measuring(clip, run=FakeRun(ffmpeg=PermissionError("denied")))
        with pytest.raises(
            MeasureError, match=r"ffmpeg could not be started for 'clip.mp4' \(denied\)"
        ):
            measures.decode()

    def test_ffmpeg_decodes_everything_and_never_reads_the_keyboard(self, clip: Path) -> None:
        run = FakeRun(ffmpeg=done())
        measuring(clip, run=run, limits=Limits(decode=44.0)).decode()
        argv, options = run.only_call()
        assert argv[:2] == ["ffmpeg", "-nostdin"]
        assert argv[argv.index("-v") + 1] == "error"
        assert argv[argv.index("-protocol_whitelist") + 1] == "file"
        assert argv[argv.index("-i") + 1] == str(clip.absolute())
        assert argv[-3:] == ["-f", "null", "-"]
        assert options == {"capture_output": True, "timeout": 44.0, "check": False}


class TestPathsGivenToPrograms:
    @pytest.mark.parametrize("measure", ["keyframes", "decode", "loudness"])
    def test_a_relative_name_reaches_the_programs_as_an_absolute_path(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, measure: str
    ) -> None:
        # A name that starts with "-" would pass for an option if it were handed over as it is.
        mp4_of(tmp_path).rename(tmp_path / "-clip.mp4")
        monkeypatch.chdir(tmp_path)
        run = FakeRun(ffmpeg=done(stderr=SUMMARY.encode()), ffprobe=done())
        getattr(FileMeasures("-clip.mp4", tools(run=run)), measure)()
        argv, _ = run.only_call()
        assert str(tmp_path / "-clip.mp4") in argv


class TestLoudness:
    def test_the_summary_of_the_meter_is_read(self, clip: Path) -> None:
        run = FakeRun(ffmpeg=done(stderr=SUMMARY.encode()))
        assert measuring(clip, run=run).loudness() == Loudness(integrated=-14.2, true_peak=-1.4)

    def test_the_meter_gets_the_sound_of_this_file(self, clip: Path) -> None:
        run = FakeRun(ffmpeg=done(stderr=SUMMARY.encode()))
        measuring(clip, run=run, limits=Limits(loudness=42.0)).loudness()
        argv, options = run.only_call()
        assert argv[argv.index("-i") + 1] == str(clip.absolute())
        assert argv[argv.index("-map") + 1] == "0:a:0"
        assert "ebur128" in argv[argv.index("-af") + 1]
        assert options["timeout"] == 42.0

    def test_a_failing_meter_is_a_measure_error(self, clip: Path) -> None:
        run = FakeRun(ffmpeg=done(stderr=b"Stream map '0:a:0' matches no streams.", code=1))
        with pytest.raises(
            MeasureError,
            match=re.escape("loudness of 'clip.mp4' could not be measured: ffmpeg failed"),
        ):
            measuring(clip, run=run).loudness()

    def test_a_meter_that_prints_no_summary_is_a_measure_error(self, clip: Path) -> None:
        run = FakeRun(ffmpeg=done(stderr=b"nothing useful"))
        with pytest.raises(MeasureError, match="ebur128 printed no summary"):
            measuring(clip, run=run).loudness()

    def test_the_result_is_kept(self, clip: Path) -> None:
        run = FakeRun(ffmpeg=done(stderr=SUMMARY.encode()))
        measures = measuring(clip, run=run)
        assert measures.loudness() is measures.loudness()
        assert len(run.calls) == 1


@pytest.fixture(scope="module")
def real(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    folder = tmp_path_factory.mktemp("verify_readers")
    specs = [
        ClipSpec(name="plain.mp4", frames=48, gop=24, audio_codec="aac"),
        ClipSpec(name="open.mp4", frames=48, gop=24, video_args=("-x264-params", "open-gop=1")),
        ClipSpec(
            name="silent.mp4", frames=48, gop=24, audio_codec="aac", audio_args=("-af", "volume=0")
        ),
        ClipSpec(name="mpeg4.mp4", frames=24, video_codec="mpeg4"),
    ]
    clips = {spec.name: make_clip(folder, spec) for spec in specs}
    clips["cut.mp4"] = truncated_copy(clips["plain.mp4"], "cut.mp4", 0.5)
    return clips


@requires_ffmpeg
class TestRealClips:
    def test_a_good_clip_is_measured_in_every_way(self, real: dict[str, Path]) -> None:
        measures = FileMeasures(real["plain.mp4"])
        facts = measures.facts()
        assert facts.video is not None
        assert facts.audio is not None
        assert (facts.video.codec, facts.audio.codec) == ("h264", "aac")
        assert len(measures.layout().tracks) == 2
        assert measures.keyframes() == (0.0, 1.0)
        assert measures.open_gop() == OpenGop(False, "x264 wrote open_gop=0")
        assert measures.decode() == DecodeResult(0)
        reading = measures.loudness()
        assert has_loudness(reading)
        assert reading.true_peak < 0

    def test_an_open_gop_is_told_by_the_encoder(self, real: dict[str, Path]) -> None:
        assert FileMeasures(real["open.mp4"]).open_gop() == OpenGop(True, "x264 wrote open_gop=1")

    def test_another_encoder_leaves_the_gop_unproven(self, real: dict[str, Path]) -> None:
        found = FileMeasures(real["mpeg4.mp4"]).open_gop()
        assert (found.open, "no x264 settings" in found.evidence) == (None, True)

    def test_silence_reads_as_the_meter_floor_and_no_peak(self, real: dict[str, Path]) -> None:
        reading = FileMeasures(real["silent.mp4"]).loudness()
        assert (reading.integrated, reading.true_peak) == (-70.0, float("-inf"))
        assert not has_loudness(reading)

    def test_a_clip_without_sound_has_no_loudness_to_read(self, real: dict[str, Path]) -> None:
        with pytest.raises(
            MeasureError, match=re.escape("loudness of 'mpeg4.mp4' could not be measured")
        ):
            FileMeasures(real["mpeg4.mp4"]).loudness()

    def test_a_cut_off_file_decodes_with_complaints(self, real: dict[str, Path]) -> None:
        result = FileMeasures(real["cut.mp4"]).decode()
        assert result.exit_status != 0
        assert any("moov atom not found" in line for line in result.complaints)

    def test_a_cut_off_file_has_no_facts(self, real: dict[str, Path]) -> None:
        with pytest.raises(MeasureError, match=re.escape("ffprobe could not read 'cut.mp4'")):
            FileMeasures(real["cut.mp4"]).facts()


@requires_ffmpeg
class TestOddPaths:
    @pytest.mark.parametrize("name", ["two words.mp4", "ёж ünï.mp4", "-dash first.mp4"])
    def test_spaces_unicode_and_a_leading_dash_do_not_change_the_measures(
        self, real: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
    ) -> None:
        shutil.copy(real["plain.mp4"], tmp_path / name)
        monkeypatch.chdir(tmp_path)
        measures = FileMeasures(Path(name))
        assert measures.keyframes() == (0.0, 1.0)
        assert measures.decode() == DecodeResult(0)
        assert has_loudness(measures.loudness())
        assert measures.facts().video is not None

    def test_a_link_to_a_file_is_followed(self, real: dict[str, Path], tmp_path: Path) -> None:
        link = tmp_path / "link.mp4"
        link.symlink_to(real["plain.mp4"])
        assert FileMeasures(link).keyframes() == (0.0, 1.0)

    def test_a_link_to_nothing_is_a_missing_file(self, tmp_path: Path) -> None:
        dangling = tmp_path / "dangling.mp4"
        dangling.symlink_to(tmp_path / "missing.mp4")
        with pytest.raises(FileUnavailableError, match=re.escape("'dangling.mp4' cannot be read")):
            FileMeasures(dangling)
