"""The last frame of a fetched video: where it lands, how ffmpeg is run, and what is refused."""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
from collections.abc import Callable
from functools import partial
from pathlib import Path

import pytest
from fal_fetch_docs import (
    CLIP_PROBE,
    FRAME_PNG,
    SOUND_PROBE,
    FrameRunner,
    a_probe,
    log_messages,
    media,
    png_bytes,
    real_frame,
    requires_ffmpeg,
)
from falkit.fetch_files import PathTakenError
from falkit.fetch_frame import FrameError, extract_last_frame
from falkit.fetch_probe import probe_file
from falkit.fetch_process import SubprocessRunner, ToolError, ToolMissingError

MakeRunner = Callable[..., FrameRunner]
MOVING_FRAMES = 72


@pytest.fixture
def video(tmp_path: Path) -> Path:
    folder = tmp_path / "out"
    folder.mkdir()
    path = folder / "clip.mp4"
    path.write_bytes(b"video bytes the fake never reads")
    return path


@pytest.fixture
def make_runner(tmp_path: Path) -> MakeRunner:
    return partial(FrameRunner, tmp_path)


def names(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir())


def a_file(path: Path) -> None:
    path.write_bytes(b"somebody else's picture")


def a_dangling_link(path: Path) -> None:
    path.symlink_to(path.parent / "nowhere.png")


def a_link_to_a_file(path: Path) -> None:
    target = path.parent / "target.bin"
    target.write_bytes(b"the target")
    path.symlink_to(target)


def a_folder(path: Path) -> None:
    path.mkdir()


def swapped_for_a_link(target: Path) -> Callable[[Path], None]:
    """What a race looks like: the file ffmpeg wrote is replaced by a link to somewhere else."""

    def swap(output: Path) -> None:
        target.write_bytes(FRAME_PNG)
        output.unlink()
        output.symlink_to(target)

    return swap


def taking_the_final_name(content: bytes) -> Callable[[Path], None]:
    def take(output: Path) -> None:
        output.with_name("clip.last.png").write_bytes(content)

    return take


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class TestTheFrame:
    def test_it_lands_beside_the_video_under_the_name_with_last_in_it(
        self, video: Path, make_runner: MakeRunner
    ) -> None:
        frame = extract_last_frame(video, CLIP_PROBE, make_runner())

        assert frame == video.with_name("clip.last.png")
        assert frame.read_bytes() == FRAME_PNG
        assert names(video.parent) == ["clip.last.png", "clip.mp4"]

    def test_the_video_is_left_as_it_was(self, video: Path, make_runner: MakeRunner) -> None:
        extract_last_frame(video, CLIP_PROBE, make_runner())

        assert video.read_bytes() == b"video bytes the fake never reads"

    def test_a_turned_video_is_accepted_for_the_phone_case(
        self, video: Path, make_runner: MakeRunner
    ) -> None:
        turned = a_probe(width=72, height=128)

        assert extract_last_frame(video, turned, make_runner()).read_bytes() == FRAME_PNG

    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("clip.mp4", "clip.last.png"),
            ("scene one.mp4", "scene_one.last.png"),
            ("clip (1).mp4", "clip_1.last.png"),
            ("take.2.mp4", "take.2.last.png"),
            ("clip.final.mov", "clip.final.last.png"),
            ("a" * 80 + ".mp4", "a" * 75 + ".last.png"),
            ("!!!.mp4", "file.last.png"),
            ("-evil.mp4", "evil.last.png"),
            (".mp4", "mp4.last.png"),
        ],
    )
    def test_the_name_is_made_from_the_videos_own_and_stays_a_safe_one(
        self, tmp_path: Path, make_runner: MakeRunner, name: str, expected: str
    ) -> None:
        source = tmp_path / name
        source.write_bytes(b"video")

        frame = extract_last_frame(source, CLIP_PROBE, make_runner())

        assert frame == tmp_path / expected

    def test_a_linked_video_gets_its_frame_beside_the_link(
        self, video: Path, make_runner: MakeRunner, tmp_path: Path
    ) -> None:
        folder = tmp_path / "links"
        folder.mkdir()
        link = folder / "clip.mp4"
        link.symlink_to(video)

        frame = extract_last_frame(link, CLIP_PROBE, make_runner())

        assert frame == folder / "clip.last.png"
        assert names(video.parent) == ["clip.mp4"]

    def test_the_success_is_logged_with_the_size(
        self, video: Path, make_runner: MakeRunner, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.fetch_frame")

        extract_last_frame(video, CLIP_PROBE, make_runner())

        assert log_messages(caplog) == ["last frame of clip.mp4 kept as clip.last.png (128x72)"]


class TestTheCommand:
    def test_ffmpeg_gets_an_argument_list_no_terminal_and_only_local_files(
        self, video: Path, make_runner: MakeRunner
    ) -> None:
        runner = make_runner()

        extract_last_frame(video, CLIP_PROBE, runner)

        part = str(video.with_name("clip.last.png.part"))
        expected = (
            *("ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file"),
            *("-sseof", "-1", "-i", str(video)),
            *("-an", "-c:v", "png", "-f", "image2", "-update", "1", "-y", part),
        )
        assert runner.calls == [(expected, 60.0)]

    def test_the_name_is_claimed_before_ffmpeg_runs(
        self, video: Path, make_runner: MakeRunner
    ) -> None:
        runner = make_runner()

        extract_last_frame(video, CLIP_PROBE, runner)

        assert runner.part_was_claimed == [True]

    def test_a_relative_path_is_made_absolute(
        self, video: Path, make_runner: MakeRunner, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(video.parent.parent)
        runner = make_runner()

        extract_last_frame(Path("out/clip.mp4"), CLIP_PROBE, runner)

        args = runner.calls[0][0]
        assert args[args.index("-i") + 1] == str(video)
        assert args[-1] == str(video.with_name("clip.last.png.part"))

    def test_a_name_that_looks_like_an_option_is_never_one(
        self, tmp_path: Path, make_runner: MakeRunner, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "-evil.mp4").write_bytes(b"video")
        monkeypatch.chdir(tmp_path)
        runner = make_runner()

        extract_last_frame(Path("-evil.mp4"), CLIP_PROBE, runner)

        args = runner.calls[0][0]
        assert args[args.index("-i") + 1] == str(tmp_path / "-evil.mp4")
        assert args[-1] == str(tmp_path / "evil.last.png.part")


class TestBeforeAnyWork:
    @pytest.mark.parametrize("bad", ["clip.mp4", None, 5, b"clip.mp4"])
    def test_the_video_must_be_a_path(self, make_runner: MakeRunner, bad: object) -> None:
        runner = make_runner()

        with pytest.raises(ValueError, match="video must be a Path"):
            extract_last_frame(bad, CLIP_PROBE, runner)  # type: ignore[arg-type]

        assert runner.calls == []

    @pytest.mark.parametrize("bad", [None, "probe", {}, 5])
    def test_the_probe_must_be_a_probe(
        self, video: Path, make_runner: MakeRunner, bad: object
    ) -> None:
        runner = make_runner()

        with pytest.raises(ValueError, match="probe must be a Probe"):
            extract_last_frame(video, bad, runner)  # type: ignore[arg-type]

        assert runner.calls == []

    def test_a_video_that_is_not_there_has_no_last_frame(
        self, tmp_path: Path, make_runner: MakeRunner
    ) -> None:
        runner = make_runner()

        with pytest.raises(FrameError, match=r"'gone\.mp4' is not a file"):
            extract_last_frame(tmp_path / "gone.mp4", CLIP_PROBE, runner)

        assert (names(tmp_path), runner.calls) == ([], [])

    def test_a_folder_is_not_a_video(self, tmp_path: Path, make_runner: MakeRunner) -> None:
        (tmp_path / "clip.mp4").mkdir()

        with pytest.raises(FrameError, match=r"'clip\.mp4' is not a file"):
            extract_last_frame(tmp_path / "clip.mp4", CLIP_PROBE, make_runner())

        assert names(tmp_path) == ["clip.mp4"]

    @pytest.mark.parametrize(
        "probe",
        [
            SOUND_PROBE,
            a_probe(has_video=False),
            a_probe(width=None),
            a_probe(height=None),
            a_probe(width=0),
            a_probe(height=0),
        ],
    )
    def test_a_file_without_a_picture_has_no_last_frame(
        self, video: Path, make_runner: MakeRunner, probe: object
    ) -> None:
        runner = make_runner()

        with pytest.raises(FrameError, match=r"'clip\.mp4' holds no picture"):
            extract_last_frame(video, probe, runner)  # type: ignore[arg-type]

        assert (names(video.parent), runner.calls) == (["clip.mp4"], [])

    @pytest.mark.parametrize("taken", [a_file, a_dangling_link, a_link_to_a_file, a_folder])
    @pytest.mark.parametrize("suffix", [".last.png", ".last.png.part"])
    def test_a_taken_name_is_refused_before_ffmpeg_is_run(
        self, video: Path, make_runner: MakeRunner, taken: Callable[[Path], None], suffix: str
    ) -> None:
        taken(video.with_name(f"clip{suffix}"))
        before = names(video.parent)
        runner = make_runner()

        with pytest.raises(PathTakenError, match="already exists and is never replaced"):
            extract_last_frame(video, CLIP_PROBE, runner)

        assert (names(video.parent), runner.calls) == (before, [])

    @pytest.mark.parametrize("suffix", [".last.png", ".last.png.part"])
    def test_what_is_in_the_way_is_not_touched(
        self, video: Path, make_runner: MakeRunner, suffix: str
    ) -> None:
        obstacle = video.with_name(f"clip{suffix}")
        a_file(obstacle)

        with pytest.raises(PathTakenError):
            extract_last_frame(video, CLIP_PROBE, make_runner())

        assert obstacle.read_bytes() == b"somebody else's picture"


class TestWhenFfmpegFails:
    def test_the_reason_is_given_and_nothing_is_left(
        self, video: Path, make_runner: MakeRunner
    ) -> None:
        runner = make_runner(picture=None, returncode=1, stderr="Invalid data found\nwhen reading")

        with pytest.raises(FrameError) as caught:
            extract_last_frame(video, CLIP_PROBE, runner)

        assert str(caught.value) == (
            "ffmpeg took no last frame from 'clip.mp4': Invalid data found when reading"
        )
        assert names(video.parent) == ["clip.mp4"]

    def test_a_failure_without_words_gives_the_exit_status(
        self, video: Path, make_runner: MakeRunner
    ) -> None:
        runner = make_runner(picture=None, returncode=234)

        with pytest.raises(FrameError, match=r"'clip\.mp4': exit status 234$"):
            extract_last_frame(video, CLIP_PROBE, runner)

    def test_a_long_explanation_is_cut_to_a_line(
        self, video: Path, make_runner: MakeRunner
    ) -> None:
        runner = make_runner(picture=None, returncode=1, stderr="word " * 500)

        with pytest.raises(FrameError) as caught:
            extract_last_frame(video, CLIP_PROBE, runner)

        assert len(str(caught.value)) < 300
        assert str(caught.value).endswith("...")

    def test_a_half_written_picture_is_removed(self, video: Path, make_runner: MakeRunner) -> None:
        runner = make_runner(picture=FRAME_PNG[:30], returncode=1, stderr="killed")

        with pytest.raises(FrameError):
            extract_last_frame(video, CLIP_PROBE, runner)

        assert names(video.parent) == ["clip.mp4"]

    @pytest.mark.parametrize(
        "failure",
        [
            ToolError("ffmpeg did not finish within 60 s"),
            ToolMissingError("ffmpeg is not installed"),
        ],
    )
    def test_a_tool_that_cannot_finish_is_passed_on_and_nothing_is_left(
        self, video: Path, make_runner: MakeRunner, failure: ToolError
    ) -> None:
        with pytest.raises(type(failure), match=str(failure)):
            extract_last_frame(video, CLIP_PROBE, make_runner(failure=failure))

        assert names(video.parent) == ["clip.mp4"]

    def test_an_interrupt_removes_the_part_and_goes_on(
        self, video: Path, make_runner: MakeRunner
    ) -> None:
        with pytest.raises(KeyboardInterrupt):
            extract_last_frame(video, CLIP_PROBE, make_runner(failure=KeyboardInterrupt()))

        assert names(video.parent) == ["clip.mp4"]

    def test_the_failure_is_logged_as_a_warning(
        self, video: Path, make_runner: MakeRunner, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.fetch_frame")
        runner = make_runner(picture=None, returncode=1, stderr="broken")

        with pytest.raises(FrameError):
            extract_last_frame(video, CLIP_PROBE, runner)

        assert log_messages(caplog) == ["ffmpeg took no last frame from 'clip.mp4': broken"]


class TestWhenTheOutputIsWrong:
    def test_an_empty_output_is_no_picture(self, video: Path, make_runner: MakeRunner) -> None:
        with pytest.raises(FrameError, match=r"ffmpeg finished but left no picture file$"):
            extract_last_frame(video, CLIP_PROBE, make_runner(picture=None))

        assert names(video.parent) == ["clip.mp4"]

    def test_an_output_that_vanished_is_no_picture(
        self, video: Path, make_runner: MakeRunner
    ) -> None:
        runner = make_runner(meanwhile=lambda output: output.unlink())

        with pytest.raises(FrameError, match=r"ffmpeg finished but left no picture$"):
            extract_last_frame(video, CLIP_PROBE, runner)

        assert names(video.parent) == ["clip.mp4"]

    @pytest.mark.parametrize(
        "junk",
        [
            b"this is not a picture at all",
            b"\x89PNG\r\n\x1a\n",
            FRAME_PNG[:23],
            b"\xff\xd8\xff\xe0" + b"\x00" * 40,
            FRAME_PNG[:1] + b"PNX" + FRAME_PNG[4:],
        ],
    )
    def test_an_output_that_is_not_a_png_is_refused(
        self, video: Path, make_runner: MakeRunner, junk: bytes
    ) -> None:
        with pytest.raises(FrameError, match=r"ffmpeg's output is not a PNG picture$"):
            extract_last_frame(video, CLIP_PROBE, make_runner(picture=junk))

        assert names(video.parent) == ["clip.mp4"]

    def test_an_output_without_the_header_chunk_first_is_refused(
        self, video: Path, make_runner: MakeRunner
    ) -> None:
        runner = make_runner(picture=FRAME_PNG[:12] + b"IDAT" + FRAME_PNG[16:])

        with pytest.raises(FrameError, match="its first chunk is not IHDR"):
            extract_last_frame(video, CLIP_PROBE, runner)

        assert names(video.parent) == ["clip.mp4"]

    @pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")
    def test_an_output_that_cannot_be_read_is_refused_with_the_reason(
        self, video: Path, make_runner: MakeRunner
    ) -> None:
        runner = make_runner(meanwhile=lambda output: output.chmod(0))

        with pytest.raises(FrameError, match="the last frame cannot be read: Permission denied"):
            extract_last_frame(video, CLIP_PROBE, runner)

        assert names(video.parent) == ["clip.mp4"]

    def test_the_check_reads_the_header_of_the_picture_and_no_more(
        self, video: Path, make_runner: MakeRunner
    ) -> None:
        frame = extract_last_frame(video, CLIP_PROBE, make_runner(picture=FRAME_PNG[:24]))

        assert frame.read_bytes() == FRAME_PNG[:24]

    def test_a_picture_of_another_size_is_refused(
        self, video: Path, make_runner: MakeRunner
    ) -> None:
        runner = make_runner(picture=png_bytes(64, 48))

        with pytest.raises(FrameError) as caught:
            extract_last_frame(video, CLIP_PROBE, runner)

        assert str(caught.value) == "the last frame is 64x48 but the video is 128x72"
        assert names(video.parent) == ["clip.mp4"]

    def test_a_picture_swapped_for_a_link_is_refused_and_its_target_kept(
        self, video: Path, make_runner: MakeRunner, tmp_path: Path
    ) -> None:
        target = tmp_path / "elsewhere.png"
        runner = make_runner(meanwhile=swapped_for_a_link(target))

        with pytest.raises(FrameError, match="left no picture file"):
            extract_last_frame(video, CLIP_PROBE, runner)

        assert target.read_bytes() == FRAME_PNG
        assert names(video.parent) == ["clip.mp4"]

    def test_a_name_taken_meanwhile_is_never_replaced(
        self, video: Path, make_runner: MakeRunner
    ) -> None:
        runner = make_runner(meanwhile=taking_the_final_name(b"a stranger's frame"))

        with pytest.raises(PathTakenError, match="already exists and is never replaced"):
            extract_last_frame(video, CLIP_PROBE, runner)

        assert names(video.parent) == ["clip.last.png", "clip.mp4"]
        assert video.with_name("clip.last.png").read_bytes() == b"a stranger's frame"


@requires_ffmpeg
class TestWithTheRealFfmpeg:
    @pytest.fixture
    def moving(self, tmp_path: Path) -> Path:
        return Path(shutil.copy(media().moving_clip, tmp_path / "moving.mp4"))

    def test_it_is_the_last_frame_and_not_the_one_before(
        self, moving: Path, tmp_path: Path
    ) -> None:
        runner = SubprocessRunner()
        probe = probe_file(moving, runner)
        last, before = tmp_path / "ref-last.png", tmp_path / "ref-before.png"
        real_frame(moving, MOVING_FRAMES - 1, last)
        real_frame(moving, MOVING_FRAMES - 2, before)

        frame = extract_last_frame(moving, probe, runner)

        assert probe.frames == MOVING_FRAMES
        assert sha256_of(frame) == sha256_of(last)
        assert sha256_of(frame) != sha256_of(before)

    def test_the_result_is_a_png_of_the_videos_size(self, moving: Path) -> None:
        runner = SubprocessRunner()

        frame = extract_last_frame(moving, probe_file(moving, runner), runner)

        picture = probe_file(frame, runner)
        assert (picture.format_name, picture.width, picture.height) == ("png_pipe", 96, 54)

    @pytest.mark.parametrize("which", ["clip", "silent_clip"])
    def test_a_clip_with_or_without_sound_gives_a_frame(self, tmp_path: Path, which: str) -> None:
        source = Path(shutil.copy(getattr(media(), which), tmp_path / "clip.mp4"))
        runner = SubprocessRunner()

        frame = extract_last_frame(source, probe_file(source, runner), runner)

        assert probe_file(frame, runner).width == 128

    def test_a_sound_file_has_no_last_frame(self, tmp_path: Path) -> None:
        tone = Path(shutil.copy(media().tone, tmp_path / "tone.wav"))
        runner = SubprocessRunner()

        with pytest.raises(FrameError, match="holds no picture"):
            extract_last_frame(tone, probe_file(tone, runner), runner)

        assert names(tmp_path) == ["tone.wav"]

    def test_a_second_run_is_refused_and_keeps_the_first_frame(self, moving: Path) -> None:
        runner = SubprocessRunner()
        probe = probe_file(moving, runner)
        first = extract_last_frame(moving, probe, runner)
        kept = first.read_bytes()

        with pytest.raises(PathTakenError):
            extract_last_frame(moving, probe, runner)

        assert first.read_bytes() == kept
        assert names(moving.parent) == ["moving.last.png", "moving.mp4"]
