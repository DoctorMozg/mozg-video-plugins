"""Frames for the face measures: the call to ffmpeg, its refusals and real decodes."""

from __future__ import annotations

from pathlib import Path

import pytest
from fal_fetch_docs import media, requires_ffmpeg
from fal_scan_docs import Clips, PaintingRunner, clips
from falkit.config import SCAN_TIMEOUT_SECONDS
from falkit.face_frames import ColourFrame, FrameError, face_frames
from falkit.fetch_frame import FFMPEG
from falkit.fetch_process import SubprocessRunner

PIXEL = bytes((1, 2, 3))


@pytest.fixture
def take(tmp_path: Path) -> Path:
    path = tmp_path / "take.mp4"
    path.write_bytes(b"not read: the runner is a fake")
    return path


def showinfo(*times: str, size: str = "2x1") -> str:
    """What the showinfo filter logs for bgr24 frames, among other lines."""
    lines = ["Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'take.mp4':"]
    for number, when in enumerate(times):
        lines.append(
            f"[Parsed_showinfo_3 @ 0x55d0c] n:{number:>4} pts:{number * 512:>6} "
            f"pts_time:{when}  duration:512 fmt:bgr24 cl:left sar:1/1 s:{size} i:P iskey:1"
        )
    return "\n".join(lines)


def painted(*times: str, data: bytes | None = None, size: str = "2x1") -> PaintingRunner:
    """Frames of 2x1 pixels, one for each time, unless other bytes are given."""
    written = PIXEL * 2 * len(times) if data is None else data
    return PaintingRunner(written, showinfo(*times, size=size))


def decoded(take: Path, runner: PaintingRunner, step_s: float | None = 0.5) -> list[ColourFrame]:
    return list(face_frames(take, runner, step_s, max_side=1920))


class TestTheCallToFfmpeg:
    def test_a_take_is_sampled_twice_a_second_shrunk_only_and_kept_in_colour(
        self, take: Path
    ) -> None:
        runner = painted("0")

        decoded(take, runner)

        ((args, timeout),) = runner.calls
        assert args[0] == FFMPEG
        assert args[args.index("-i") + 1] == str(take)
        assert args[args.index("-vf") + 1] == (
            "select='isnan(prev_selected_t)+gt(floor(t*2+0.001),floor(prev_selected_t*2+0.001))',"
            "scale='min(iw,1920)':'min(ih,1920)':force_original_aspect_ratio=decrease"
            ":force_divisible_by=2,format=bgr24,showinfo"
        )
        assert args[args.index("-fps_mode") + 1] == "passthrough"
        assert timeout == SCAN_TIMEOUT_SECONDS

    def test_every_frame_is_kept_when_no_step_is_given(self, take: Path) -> None:
        runner = painted("0")

        decoded(take, runner, step_s=None)

        vf = runner.calls[0][0][runner.calls[0][0].index("-vf") + 1]
        assert vf.startswith("scale=")
        assert "select" not in vf

    def test_only_the_first_video_stream_and_only_local_files(self, take: Path) -> None:
        runner = painted("0")

        decoded(take, runner)

        args = runner.calls[0][0]
        assert args[args.index("-map") + 1] == "0:v:0"
        assert args[args.index("-protocol_whitelist") + 1] == "file"
        assert "-an" in args

    def test_nothing_runs_until_the_frames_are_asked_for(self, take: Path) -> None:
        runner = painted("0")

        frames = face_frames(take, runner)

        assert runner.calls == []
        assert len(list(frames)) == 1

    def test_the_frames_go_to_a_folder_that_is_gone_afterwards(self, take: Path) -> None:
        runner = painted("0", "0.5")

        decoded(take, runner)

        target = Path(runner.calls[0][0][-1])
        assert not target.parent.exists()
        assert target.parent != take.parent

    def test_a_take_left_half_read_removes_its_folder_when_closed(self, take: Path) -> None:
        runner = painted("0", "0.5")
        frames = face_frames(take, runner)

        next(frames)
        frames.close()

        assert not Path(runner.calls[0][0][-1]).parent.exists()


class TestReadingTheFrames:
    def test_each_frame_has_its_pixels_size_and_time_from_the_first(self, take: Path) -> None:
        data = bytes(range(6)) + bytes(range(6, 12))

        frames = decoded(take, painted("0.25", "0.75", data=data))

        assert frames == [
            ColourFrame(0.0, 2, 1, bytes(range(6))),
            ColourFrame(0.5, 2, 1, bytes(range(6, 12))),
        ]


class TestRefusals:
    def test_ffmpeg_that_fails_is_named_with_what_it_said(self, take: Path) -> None:
        runner = PaintingRunner(None, "take.mp4: Invalid data found", returncode=1)

        with pytest.raises(FrameError, match=r"could not decode 'take\.mp4': .*Invalid data"):
            decoded(take, runner)

    def test_no_file_left_behind_is_named(self, take: Path) -> None:
        with pytest.raises(FrameError, match="left no frames"):
            decoded(take, PaintingRunner(None, showinfo("0")))

    def test_a_file_with_no_frame(self, take: Path) -> None:
        with pytest.raises(FrameError, match="no frame"):
            decoded(take, PaintingRunner(b"", "nothing decoded"))

    def test_bytes_that_do_not_make_the_frames_logged(self, take: Path) -> None:
        with pytest.raises(FrameError, match="wrote 7 bytes for 1 frames of 2x1"):
            decoded(take, painted("0", data=bytes(7)))

    def test_frames_that_change_size(self, take: Path) -> None:
        log = "\n".join([showinfo("0"), showinfo("0.5", size="4x2").splitlines()[-1]])

        with pytest.raises(FrameError, match="change size"):
            decoded(take, PaintingRunner(bytes(6 + 24), log))

    def test_times_that_run_backwards(self, take: Path) -> None:
        with pytest.raises(FrameError, match="run backwards"):
            decoded(take, painted("1.0", "0.5"))

    @pytest.mark.parametrize("when", ["nan", "inf", "N/A"])
    def test_a_frame_without_a_real_time_is_named(self, take: Path, when: str) -> None:
        with pytest.raises(FrameError, match="no time"):
            decoded(take, painted(when))

    def test_a_path_that_is_not_a_file(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="must be a file"):
            face_frames(tmp_path, painted("0"))

    @pytest.mark.parametrize("step_s", [0, -0.5])
    def test_a_step_that_is_no_step(self, take: Path, step_s: float) -> None:
        with pytest.raises(ValueError, match="step_s"):
            face_frames(take, painted("0"), step_s)

    def test_a_size_too_small_to_halve(self, take: Path) -> None:
        with pytest.raises(ValueError, match="max_side"):
            face_frames(take, painted("0"), max_side=1)


@pytest.fixture(scope="module")
def real() -> Clips:
    return clips()


@requires_ffmpeg
class TestARealDecode:
    def times(self, path: Path, step_s: float | None = 0.5) -> list[float]:
        return [frame.seconds for frame in face_frames(path, SubprocessRunner(), step_s)]

    def test_a_take_at_24_fps_gives_its_first_frame_and_one_each_half_second(
        self, real: Clips
    ) -> None:
        assert self.times(real.calm) == [0, 0.5, 1.0, 1.5]

    def test_uneven_frame_times_are_kept_true_and_never_drift(self, real: Clips) -> None:
        assert self.times(real.uneven) == pytest.approx([0, 0.5, 1.0, 1.5, 2.0, 2.5], abs=0.002)

    def test_every_frame_when_no_step_is_given(self, real: Clips) -> None:
        found = self.times(real.calm, None)

        assert len(found) == 48
        assert found[1] == pytest.approx(1 / 24, abs=0.001)

    def test_a_still_gives_its_one_picture_in_bgr_order(self) -> None:
        (frame,) = face_frames(media().picture, SubprocessRunner())

        assert (frame.seconds, frame.width, frame.height) == (0, 64, 48)
        # The shared picture is 0x3050a0, that is red 0x30, green 0x50, blue 0xa0.
        blue, green, red = frame.pixels[:3]
        assert blue == pytest.approx(0xA0, abs=3)
        assert green == pytest.approx(0x50, abs=3)
        assert red == pytest.approx(0x30, abs=3)

    def test_a_large_picture_is_shrunk_to_its_longest_side_and_keeps_its_shape(self) -> None:
        (frame,) = face_frames(media().photo, SubprocessRunner(), max_side=960)

        assert (frame.width, frame.height) == (720, 960)
        assert len(frame.pixels) == 720 * 960 * 3
