"""The contact sheets of a take: what ffmpeg is asked, what stops it, and what the pictures hold."""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest
from fal_fetch_docs import requires_ffmpeg
from fal_motion_docs import event, scan_of
from fal_scan_docs import HIGH, WIDE, Clips, clips, encode, scenes
from falkit.config import SCAN_TIMEOUT_SECONDS
from falkit.fetch_process import ProcessResult, ProcessRunner, SubprocessRunner
from falkit.judge_contact import (
    CELL_WIDTH,
    LAST_NAME,
    LAST_WIDTH,
    ContactError,
    ContactSheets,
    prepare_folder,
    render_contact,
    render_windows,
)
from falkit.judge_layout import Cell, Layout, Picture, plan_layout
from falkit.ledger_cli_write import Refusal

PROBE = ["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x"]
PADDING = 3


class DrawingRunner:
    """A runner that draws every picture ffmpeg is asked for, so the call can be read."""

    def __init__(
        self, returncode: int = 0, stderr: str = "", draw: bool = True, skip: str | None = None
    ) -> None:
        self.calls: list[tuple[tuple[str, ...], float]] = []
        self._result = ProcessResult(returncode, "", stderr)
        self._draw = draw
        # Pictures whose name starts with this are left undrawn, as a failing filter would.
        self._skip = skip

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        self.calls.append((tuple(args), timeout))
        if self._draw:
            for each in args:
                skipped = self._skip is not None and Path(each).name.startswith(self._skip)
                if each.endswith(".png") and not skipped:
                    Path(each).write_bytes(b"png")
        return self._result


@pytest.fixture
def clip(tmp_path: Path) -> Path:
    path = tmp_path / "take.mp4"
    path.write_bytes(b"video")
    return path


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "pictures"
    path.mkdir()
    return path


@pytest.fixture
def layout() -> Layout:
    return plan_layout(scan_of(60, event("cut", 30, 31)))


@pytest.fixture
def with_large() -> Layout:
    """A cut, an impact onset at frame 45 and a window that ends at 1 s, on frame 25."""
    return plan_layout(scan_of(60, event("cut", 30, 31), event("impact", 45)), {"cut-1": 1.0})


def graph_of(runner: DrawingRunner) -> str:
    args = runner.calls[0][0]
    return args[args.index("-filter_complex") + 1]


def draw(clip: Path, layout: Layout, folder: Path) -> tuple[ContactSheets, DrawingRunner]:
    runner = DrawingRunner()
    return render_contact(clip, layout, folder, runner), runner


class TestTheFolder:
    def test_a_new_folder_is_made_where_asked(self, tmp_path: Path) -> None:
        target = tmp_path / "deep" / "pictures"

        assert prepare_folder(target) == target
        assert target.is_dir()

    def test_a_folder_that_exists_is_refused_so_old_pictures_are_not_mixed_in(
        self, folder: Path
    ) -> None:
        with pytest.raises(Refusal, match="already exists; the pictures go into a new folder"):
            prepare_folder(folder)

    def test_without_a_name_a_temporary_folder_is_made(self) -> None:
        made = prepare_folder(None)
        try:
            assert made.is_dir()
            assert made.name.startswith("falkit-judge-")
        finally:
            made.rmdir()


class TestWhatFfmpegIsAsked:
    def test_the_take_is_decoded_once_for_every_picture_and_the_large_last_frame(
        self, clip: Path, layout: Layout, folder: Path
    ) -> None:
        _, runner = draw(clip, layout, folder)

        assert len(runner.calls) == 1
        args = runner.calls[0][0]
        assert args.count("-map") == len(layout.pictures) + 1

    def test_the_pictures_are_named_in_order_by_what_they_hold(
        self, clip: Path, layout: Layout, folder: Path
    ) -> None:
        found, _ = draw(clip, layout, folder)

        assert [path.name for path in found.pictures] == [
            "picture-01-sheet-t0.00s.png",
            "picture-02-window-f025-f036.png",
        ]
        assert found.last_large == folder / LAST_NAME
        assert found.folder == folder
        assert found.layout is layout

    def test_the_frames_are_picked_by_their_number_and_never_by_their_time(
        self, clip: Path, layout: Layout, folder: Path
    ) -> None:
        _, runner = draw(clip, layout, folder)
        graph = runner.calls[0][0][runner.calls[0][0].index("-filter_complex") + 1]

        assert "select=eq(n\\,0)+eq(n\\,6)+eq(n\\,12)" in graph
        assert "eq(n\\,24)+eq(n\\,25)" in graph
        assert f"select=eq(n\\,{layout.last.frame - 1})" in graph
        assert "-ss" not in runner.calls[0][0]

    def test_the_cells_are_scaled_down_to_the_cell_width_and_the_last_frame_to_its_own(
        self, clip: Path, layout: Layout, folder: Path
    ) -> None:
        _, runner = draw(clip, layout, folder)
        graph = runner.calls[0][0][runner.calls[0][0].index("-filter_complex") + 1]

        assert f"scale=min({CELL_WIDTH}\\,iw):-2,tile=4x3:padding={PADDING}" in graph
        assert f"scale=min({LAST_WIDTH}\\,iw):-2[olast]" in graph

    def test_ffmpeg_reads_files_only_has_no_sound_and_is_given_a_time_limit(
        self, clip: Path, layout: Layout, folder: Path
    ) -> None:
        _, runner = draw(clip, layout, folder)
        args, timeout = runner.calls[0]

        assert args[args.index("-protocol_whitelist") + 1] == "file"
        assert timeout == SCAN_TIMEOUT_SECONDS
        assert "-an" in args
        assert args[args.index("-i") + 1] == str(clip)


class TestTheLargeFrames:
    def test_each_is_drawn_in_the_same_pass_into_a_file_named_by_its_reference(
        self, clip: Path, with_large: Layout, folder: Path
    ) -> None:
        found, runner = draw(clip, with_large, folder)

        assert [path.name for path in found.large] == [
            "large-I1.1-f042.png",
            "large-I1.2-f045.png",
            "large-I1.3-f048.png",
            "large-E1-f025.png",
        ]
        assert len(runner.calls) == 1
        assert runner.calls[0][0].count("-map") == len(with_large.pictures) + 1 + 4

    def test_each_is_picked_by_its_number_and_drawn_as_wide_as_the_last_frame(
        self, clip: Path, with_large: Layout, folder: Path
    ) -> None:
        _, runner = draw(clip, with_large, folder)

        assert f"select=eq(n\\,44),scale=min({LAST_WIDTH}\\,iw):-2[ox2]" in graph_of(runner)
        assert f"select=eq(n\\,24),scale=min({LAST_WIDTH}\\,iw):-2[ox4]" in graph_of(runner)

    def test_a_take_without_them_is_asked_for_nothing_more(
        self, clip: Path, layout: Layout, folder: Path
    ) -> None:
        found, runner = draw(clip, layout, folder)

        assert found.large == ()
        assert "[ox" not in graph_of(runner)

    def test_one_left_undrawn_is_named(self, clip: Path, with_large: Layout, folder: Path) -> None:
        with pytest.raises(ContactError, match=r"left no picture at large-I1\.1-f042\.png"):
            render_contact(clip, with_large, folder, DrawingRunner(skip="large-"))

    def test_the_files_must_be_as_many_as_the_large_frames_of_the_layout(
        self, with_large: Layout, folder: Path
    ) -> None:
        with pytest.raises(ValueError, match=r"draws 4 large frame\(s\), and 0 file\(s\)"):
            ContactSheets(folder, with_large, (), folder / LAST_NAME)


class TestWhatStopsTheDrawing:
    def test_ffmpeg_failing_is_named_with_what_it_said(
        self, clip: Path, layout: Layout, folder: Path
    ) -> None:
        runner = DrawingRunner(returncode=1, stderr="Invalid data found", draw=False)

        with pytest.raises(ContactError, match=r"no contact sheet of 'take.mp4': Invalid data"):
            render_contact(clip, layout, folder, runner)

    def test_ffmpeg_failing_without_a_word_is_named_by_its_exit_status(
        self, clip: Path, layout: Layout, folder: Path
    ) -> None:
        with pytest.raises(ContactError, match="exit status 7"):
            render_contact(clip, layout, folder, DrawingRunner(returncode=7, draw=False))

    def test_ffmpeg_leaving_no_picture_is_named(
        self, clip: Path, layout: Layout, folder: Path
    ) -> None:
        with pytest.raises(ContactError, match=r"left no picture at picture-01-sheet"):
            render_contact(clip, layout, folder, DrawingRunner(draw=False))

    def test_an_empty_picture_is_no_picture(self, clip: Path, layout: Layout, folder: Path) -> None:
        class Empty:
            def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
                for each in args:
                    if each.endswith(".png"):
                        Path(each).write_bytes(b"")
                return ProcessResult(0, "", "")

        with pytest.raises(ContactError, match="left no picture"):
            render_contact(clip, layout, folder, Empty())

    def test_a_video_that_is_not_a_file_is_refused(
        self, tmp_path: Path, layout: Layout, folder: Path
    ) -> None:
        with pytest.raises(ValueError, match="video must be a file"):
            render_contact(tmp_path / "gone.mp4", layout, folder, DrawingRunner())

    def test_a_layout_that_is_none_is_refused(self, clip: Path, folder: Path) -> None:
        with pytest.raises(ValueError, match="layout must be a Layout"):
            render_contact(clip, None, folder, DrawingRunner())  # type: ignore[arg-type]

    def test_a_folder_that_does_not_exist_is_refused(
        self, clip: Path, layout: Layout, tmp_path: Path
    ) -> None:
        with pytest.raises(ValueError, match="folder must be an existing folder"):
            render_contact(clip, layout, tmp_path / "nowhere", DrawingRunner())


class Seen:
    """A picture decoded to grey levels, so that a cell can be told from the others by its look."""

    def __init__(self, path: Path) -> None:
        probe = subprocess.run(
            [*PROBE, str(path)], capture_output=True, text=True, check=True, timeout=30
        )
        width, height = probe.stdout.strip().split("x")
        self.size = (int(width), int(height))
        done = subprocess.run(
            [
                *["ffmpeg", "-nostdin", "-v", "error", "-i", str(path)],
                *["-f", "rawvideo", "-pix_fmt", "gray", "-"],
            ],
            capture_output=True,
            check=True,
            timeout=30,
        )
        self._grey = done.stdout

    def _at(self, x: int, y: int) -> int:
        return self._grey[y * self.size[0] + x]

    def kind_of(self, cell: int) -> str:
        """`across` for a shot ramping left to right, `down` for one ramping top to bottom."""
        row, col = divmod(cell - 1, 4)
        left = col * (WIDE + PADDING)
        top = row * (HIGH + PADDING)
        y = top + HIGH // 2
        # The moving bar stays in the first half, so the right of the cell is bare ramp.
        edge = abs(self._at(left + 150, y) - self._at(left + 120, y))
        return "across" if edge > 20 else "down"


@pytest.fixture(scope="module")
def real() -> Clips:
    return clips()


@pytest.fixture
def real_runner() -> ProcessRunner:
    return SubprocessRunner()


@requires_ffmpeg
class TestWithTheRealFfmpeg:
    def test_every_cell_holds_the_frame_the_layout_names(
        self, real: Clips, real_runner: ProcessRunner, folder: Path
    ) -> None:
        layout = plan_layout(scan_of(60, event("cut", 30, 31)))

        found = render_contact(real.cut, layout, folder, real_runner)

        sheet = Seen(found.pictures[0])
        # Frames 1, 7, ..., 25 are the first shot, frames 31, 37, ..., 55 the second.
        assert [sheet.kind_of(cell) for cell in range(1, 11)] == ["across"] * 5 + ["down"] * 5

    def test_a_window_shows_the_cut_between_two_consecutive_cells(
        self, real: Clips, real_runner: ProcessRunner, folder: Path
    ) -> None:
        layout = plan_layout(scan_of(60, event("cut", 30, 31)))

        found = render_contact(real.cut, layout, folder, real_runner)

        window = Seen(found.pictures[1])
        # Frames 25 to 36: the cut falls between the sixth cell (frame 30) and the seventh.
        assert [window.kind_of(cell) for cell in range(1, 13)] == ["across"] * 6 + ["down"] * 6

    def test_the_large_last_frame_is_the_last_frame_of_the_take(
        self, real: Clips, real_runner: ProcessRunner, folder: Path
    ) -> None:
        layout = plan_layout(scan_of(60, event("cut", 30, 31)))

        found = render_contact(real.cut, layout, folder, real_runner)

        assert Seen(found.last_large).size == (WIDE, HIGH)
        assert Seen(found.last_large).kind_of(1) == "down"

    def test_the_large_frames_are_the_frames_around_the_onset_and_at_the_out_point(
        self, real: Clips, real_runner: ProcessRunner, folder: Path
    ) -> None:
        layout = plan_layout(scan_of(60, event("impact", 30)), {"cut-1": 2.0})

        found = render_contact(real.cut, layout, folder, real_runner)

        # Frames 27 and 30 are the first shot; 33 and the out point's frame 49 the second.
        assert [Seen(path).kind_of(1) for path in found.large] == [
            "across",
            "across",
            "down",
            "down",
        ]
        assert {Seen(path).size for path in found.large} == {(WIDE, HIGH)}

    def test_a_take_smaller_than_a_cell_is_not_enlarged(
        self, real: Clips, real_runner: ProcessRunner, folder: Path
    ) -> None:
        layout = plan_layout(scan_of(60))

        found = render_contact(real.cut, layout, folder, real_runner)

        width = 4 * WIDE + 3 * PADDING
        height = 3 * HIGH + 2 * PADDING
        assert Seen(found.pictures[0]).size == (width, height)

    def test_a_take_wider_than_a_cell_is_made_smaller_and_the_last_frame_larger(
        self, tmp_path: Path, real_runner: ProcessRunner
    ) -> None:
        big = tmp_path / "big.mp4"
        make = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi"]
        source = "testsrc=s=1920x1080:d=2:r=12"
        subprocess.run(
            [*make, "-i", source, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(big)],
            check=True,
            timeout=60,
        )
        folder = tmp_path / "pictures"
        folder.mkdir()

        found = render_contact(big, plan_layout(scan_of(24, rate=12.0)), folder, real_runner)

        assert Seen(found.pictures[0]).size == (4 * CELL_WIDTH + 3 * PADDING, 3 * 216 + 2 * PADDING)
        assert Seen(found.last_large).size == (LAST_WIDTH, 576)

    def test_a_take_of_two_sheets_and_a_window_is_drawn_in_one_run(
        self, tmp_path: Path, real_runner: ProcessRunner
    ) -> None:
        long = encode(tmp_path / "long.mp4", scenes("across", 100))
        layout = plan_layout(scan_of(100, event("flash", 50)))
        calls: list[Sequence[str]] = []

        class Counting:
            def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
                calls.append(args)
                return real_runner.run(args, timeout)

        folder = tmp_path / "pictures"
        folder.mkdir()
        found = render_contact(long, layout, folder, Counting())

        assert [each.kind for each in layout.pictures] == ["sheet", "sheet", "window"]
        assert len(calls) == 1
        assert all(path.stat().st_size > 0 for path in (*found.pictures, found.last_large))


def window_of(number: int, first: int, last: int) -> Picture:
    """A picture of every frame from `first` to `last`, as a held prop's window draws them."""
    cells = tuple(
        Cell(number, place, frame, (frame - 1) / 30)
        for place, frame in enumerate(range(first, last + 1), start=1)
    )
    return Picture(number, "window", cells)


class TestWindowsOfFramesBetweenCells:
    def test_every_window_is_drawn_in_one_decode_and_named_by_its_frames(
        self, clip: Path, folder: Path
    ) -> None:
        runner = DrawingRunner()

        found = render_windows(clip, [window_of(4, 8, 16), window_of(5, 40, 44)], folder, runner)

        assert [path.name for path in found] == [
            "picture-04-window-f008-f016.png",
            "picture-05-window-f040-f044.png",
        ]
        assert len(runner.calls) == 1
        assert "select=eq(n\\,7)+eq(n\\,8)" in graph_of(runner)

    def test_ffmpeg_failing_is_named_with_what_it_said(self, clip: Path, folder: Path) -> None:
        with pytest.raises(ContactError, match=r"drew no window of 'take\.mp4': bad filter"):
            render_windows(clip, [window_of(4, 8, 16)], folder, DrawingRunner(1, "bad filter"))

    def test_ffmpeg_leaving_no_picture_is_named(self, clip: Path, folder: Path) -> None:
        with pytest.raises(ContactError, match="left no picture at picture-04"):
            render_windows(clip, [window_of(4, 8, 16)], folder, DrawingRunner(draw=False))

    def test_no_window_to_draw_is_refused(self, clip: Path, folder: Path) -> None:
        with pytest.raises(ValueError, match="at least one picture"):
            render_windows(clip, [], folder, DrawingRunner())

    @requires_ffmpeg
    def test_each_cell_holds_the_frame_it_names(
        self, real: Clips, real_runner: ProcessRunner, folder: Path
    ) -> None:
        [found] = render_windows(real.cut, [window_of(4, 28, 33)], folder, real_runner)

        # The cut falls after frame 30, so three frames of each shot.
        assert [Seen(found).kind_of(cell) for cell in range(1, 7)] == ["across"] * 3 + ["down"] * 3
