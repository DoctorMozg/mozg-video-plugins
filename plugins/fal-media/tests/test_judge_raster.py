"""A take as small grey pictures: the call to ffmpeg, its refusals and a real decode."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest
from fal_fetch_docs import requires_ffmpeg
from fal_scan_docs import Clips, PaintingRunner, clips, showinfo
from falkit import judge_raster
from falkit.config import SCAN_TIMEOUT_SECONDS
from falkit.fetch_frame import FFMPEG
from falkit.fetch_process import ProcessResult, SubprocessRunner, ToolError
from falkit.judge_raster import Frame, Raster, RasterError, decode_raster

SIZE = 4 * 2


@pytest.fixture
def video(tmp_path: Path) -> Path:
    path = tmp_path / "take.mp4"
    path.write_bytes(b"not read: the runner is a fake")
    return path


def decoded(video: Path, runner: PaintingRunner, size: int = SIZE) -> Raster:
    return decode_raster(video, runner, 4, size // 4)


class TestTheCallToFfmpeg:
    def test_every_frame_is_kept_in_grey_at_the_size_asked_with_its_time_logged(
        self, video: Path
    ) -> None:
        runner = PaintingRunner(bytes(SIZE), showinfo("0"))

        decoded(video, runner)

        ((args, timeout),) = runner.calls
        assert args[0] == FFMPEG
        assert args[args.index("-i") + 1] == str(video)
        assert args[args.index("-vf") + 1] == "scale=4:2:flags=area,format=gray,showinfo"
        assert args[args.index("-fps_mode") + 1] == "passthrough"
        assert args[args.index("-f") + 1] == "rawvideo"
        assert timeout == SCAN_TIMEOUT_SECONDS

    def test_only_the_first_video_stream_is_read_and_only_local_files(self, video: Path) -> None:
        runner = PaintingRunner(bytes(SIZE), showinfo("0"))

        decoded(video, runner)

        args = runner.calls[0][0]
        assert args[args.index("-map") + 1] == "0:v:0"
        assert "-an" in args
        assert args[args.index("-protocol_whitelist") + 1] == "file"
        assert "-nostdin" in args

    def test_the_raster_goes_to_a_folder_that_is_gone_afterwards(self, video: Path) -> None:
        runner = PaintingRunner(bytes(SIZE), showinfo("0"))

        decoded(video, runner)

        target = Path(runner.calls[0][0][-1])
        assert not target.exists()
        assert not target.parent.exists()
        assert target.parent != video.parent


class TestReadingTheFrames:
    def test_each_frame_is_numbered_from_one_and_timed_from_the_first(self, video: Path) -> None:
        data = bytes(range(SIZE)) + bytes(range(10, 10 + SIZE)) + bytes(SIZE)
        runner = PaintingRunner(data, showinfo("1.5", "1.541667", "1.583333"))

        raster = decoded(video, runner)

        assert [frame.number for frame in raster.frames] == [1, 2, 3]
        assert [frame.seconds for frame in raster.frames] == [0, 0.041667, 0.083333]
        assert raster.frames[1].pixels == bytes(range(10, 10 + SIZE))

    def test_the_log_lines_that_are_not_frames_are_ignored(self, video: Path) -> None:
        log = showinfo("0", "0.04") + "\nframe=  2 fps=0.0 q=-0.0 size=N/A\nVideo: h264"
        runner = PaintingRunner(bytes(2 * SIZE), log)

        assert len(decoded(video, runner).frames) == 2

    def test_a_take_that_starts_late_is_timed_from_its_own_first_frame(self, video: Path) -> None:
        runner = PaintingRunner(bytes(2 * SIZE), showinfo("10.0", "10.5"))

        assert [frame.seconds for frame in decoded(video, runner).frames] == [0, 0.5]

    def test_the_luma_of_a_frame_is_its_mean_grey(self) -> None:
        assert Frame(1, 0.0, bytes([0, 0, 255, 255])).luma == 127.5


class TestRefusals:
    def test_ffmpeg_that_fails_is_named_with_what_it_said(self, video: Path) -> None:
        runner = PaintingRunner(None, "Invalid data found when processing input", returncode=1)

        with pytest.raises(RasterError, match=r"could not decode 'take.mp4': Invalid data found"):
            decoded(video, runner)

    def test_ffmpeg_that_fails_without_a_word_is_named_by_its_status(self, video: Path) -> None:
        runner = PaintingRunner(None, "", returncode=7)

        with pytest.raises(RasterError, match="exit status 7"):
            decoded(video, runner)

    def test_no_file_left_behind_is_named(self, video: Path) -> None:
        with pytest.raises(RasterError, match="left no frames"):
            decoded(video, PaintingRunner(None, showinfo("0")))

    def test_a_raster_that_is_not_a_whole_number_of_frames(self, video: Path) -> None:
        with pytest.raises(RasterError, match="not a whole number of frames"):
            decoded(video, PaintingRunner(bytes(SIZE + 3), showinfo("0")))

    def test_frames_and_times_that_do_not_match(self, video: Path) -> None:
        with pytest.raises(RasterError, match="wrote 2 frames but timed 1"):
            decoded(video, PaintingRunner(bytes(2 * SIZE), showinfo("0")))

    def test_a_take_with_no_frame(self, video: Path) -> None:
        with pytest.raises(RasterError, match="decoded no frame"):
            decoded(video, PaintingRunner(b"", ""))

    def test_times_that_run_backwards(self, video: Path) -> None:
        with pytest.raises(RasterError, match="run backwards"):
            decoded(video, PaintingRunner(bytes(2 * SIZE), showinfo("1.0", "0.5")))

    @pytest.mark.parametrize("when", ["nan", "inf", "N/A"])
    def test_a_frame_without_a_real_time_is_named(self, video: Path, when: str) -> None:
        with pytest.raises(RasterError, match="gave frame 0 no time"):
            decoded(video, PaintingRunner(bytes(SIZE), showinfo(when)))

    def test_a_runner_that_times_out_leaves_the_error_to_the_caller(self, video: Path) -> None:
        class Slow:
            def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
                raise ToolError("ffmpeg did not finish within 180 s")

        with pytest.raises(ToolError, match="did not finish"):
            decode_raster(video, Slow(), 4, 2)

    @pytest.mark.parametrize("value", [None, "take.mp4", 3])
    def test_a_video_that_is_not_a_path(self, value: object) -> None:
        with pytest.raises(ValueError, match="video must be a file"):
            decode_raster(value, PaintingRunner(), 4, 2)  # type: ignore[arg-type]

    def test_a_path_that_is_not_a_file(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="video must be a file"):
            decode_raster(tmp_path / "gone.mp4", PaintingRunner(), 4, 2)

    @pytest.mark.parametrize("width", [0, -4, 2.5, True])
    def test_a_size_that_is_no_size(self, video: Path, width: object) -> None:
        with pytest.raises(ValueError, match="width"):
            decode_raster(video, PaintingRunner(), width, 2)  # type: ignore[arg-type]


class TestTheRasterAsAWhole:
    def frames_at(self, *seconds: float) -> Raster:
        return Raster(tuple(Frame(n + 1, when, b"\0") for n, when in enumerate(seconds)))

    def test_the_rate_is_the_mean_from_the_first_frame_to_the_last(self) -> None:
        raster = self.frames_at(*(place / 24 for place in range(25)))

        assert raster.fps == pytest.approx(24)

    def test_a_single_frame_has_no_rate(self) -> None:
        assert self.frames_at(0.0).fps is None

    def test_frames_at_one_time_have_no_rate(self) -> None:
        assert self.frames_at(0.0, 0.0).fps is None

    def test_the_last_frame_lasts_as_long_as_a_typical_one(self) -> None:
        raster = self.frames_at(0.0, 0.5, 1.0, 1.5)

        assert raster.duration_s == pytest.approx(2.0)

    def test_the_duration_is_not_thrown_off_by_one_long_gap(self) -> None:
        raster = self.frames_at(0.0, 0.04, 0.08, 1.08)

        assert raster.duration_s == pytest.approx(1.12)

    def test_a_single_frame_lasts_no_time_that_can_be_told(self) -> None:
        assert self.frames_at(0.0).duration_s == 0.0


@pytest.fixture(scope="module")
def real() -> Clips:
    return clips()


@requires_ffmpeg
class TestARealDecode:
    def raster_of(self, path: Path) -> Raster:
        return decode_raster(path, SubprocessRunner(), 64, 36)

    def test_every_frame_comes_at_the_size_asked(self, real: Clips) -> None:
        raster = self.raster_of(real.calm)

        assert len(raster.frames) == 48
        assert all(len(frame.pixels) == 64 * 36 for frame in raster.frames)

    def test_the_times_are_those_of_the_file(self, real: Clips) -> None:
        raster = self.raster_of(real.calm)

        assert raster.frames[0].seconds == 0
        assert raster.fps == pytest.approx(24, abs=0.01)
        assert raster.duration_s == pytest.approx(2.0, abs=0.01)

    def test_grey_is_full_range_so_a_dark_start_reads_dark_and_a_scene_reads_mid(
        self, real: Clips
    ) -> None:
        raster = self.raster_of(real.dark_start)

        assert raster.frames[0].luma == pytest.approx(8, abs=2)
        assert 60 < raster.frames[-1].luma < 200

    def test_a_take_of_uneven_times_keeps_its_true_times_and_all_its_frames(
        self, real: Clips
    ) -> None:
        raster = self.raster_of(real.uneven)

        assert len(raster.frames) == 48
        early = raster.frames[10].seconds - raster.frames[9].seconds
        late = raster.frames[40].seconds - raster.frames[39].seconds
        assert early == pytest.approx(1 / 24, abs=0.002)
        assert late == pytest.approx(2 / 24, abs=0.002)
        assert raster.duration_s == pytest.approx(2.96, abs=0.05)

    def test_a_take_of_one_frame_is_one_frame(self, real: Clips) -> None:
        raster = self.raster_of(real.one_frame)

        assert len(raster.frames) == 1
        assert raster.fps is None

    def test_a_held_picture_is_decoded_as_the_same_pixels(self, real: Clips) -> None:
        raster = self.raster_of(real.freeze)

        assert raster.frames[30].pixels == raster.frames[31].pixels

    def test_a_file_that_is_not_a_video_is_refused_with_what_ffmpeg_said(
        self, tmp_path: Path
    ) -> None:
        garbage = tmp_path / "broken.mp4"
        garbage.write_bytes(b"this is text, not a video" * 20)

        with pytest.raises(RasterError, match=r"could not decode 'broken.mp4'"):
            self.raster_of(garbage)

    def test_a_file_that_ffmpeg_cannot_finish_in_time_is_a_tool_error(
        self, real: Clips, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(judge_raster, "SCAN_TIMEOUT_SECONDS", 0.001)

        with pytest.raises(ToolError, match=r"did not finish within 0\.001 s"):
            self.raster_of(real.calm)

    def test_a_smaller_picture_is_the_size_asked(self, real: Clips) -> None:
        raster = decode_raster(real.calm, SubprocessRunner(), 16, 9)

        assert all(len(frame.pixels) == 16 * 9 for frame in raster.frames)
