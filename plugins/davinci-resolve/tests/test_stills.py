"""Stills of a timeline: the right frame in the right file, never over one, never missing."""

from __future__ import annotations

import inspect
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest
from conftest import Studio
from dvrkit import stills
from dvrkit.errors import ResolveError
from dvrkit.stills import StillGrabber
from dvrkit.timecode import to_timecode
from PIL import Image
from resolve_fakes import FakeItem, FakeProject, FakeTimeline, as_api

LENGTH = 100
ODD_LABELS = ["", "../escape", "a/b", "a\\b", "x" * 81, "tab\there", "trailing\n", "nul\x00"]


def tint_by_frame(timeline: FakeTimeline, frame: int) -> Image.Image:
    """A still whose red channel says which frame it is of, so a test can tell what was exported."""
    return Image.new("RGB", (8, 8), (frame % 256, 0, 0))


def errors_logged(caplog: pytest.LogCaptureFixture) -> list[str]:
    """The messages logged as an error or worse, in order."""
    return [record.getMessage() for record in caplog.records if record.levelno >= logging.ERROR]


def add_timeline(project: FakeProject, name: str, length: int) -> FakeTimeline:
    timeline = project.pool.CreateEmptyTimeline(name)
    start = timeline.GetStartFrame()
    timeline.add(FakeItem(timeline, "video", 1, start, start + length, (0, length), "clip"))
    return timeline


@dataclass
class Shots:
    """A studio with a timeline to take stills of, a folder for them and a log of the pauses."""

    studio: Studio
    timeline: FakeTimeline
    folder: Path
    fps: int
    pauses: list[float]

    @property
    def project(self) -> FakeProject:
        return self.studio.project

    def new_grabber(
        self, folder: Path | None = None, pause: Callable[[float], None] | None = None
    ) -> StillGrabber:
        return StillGrabber(
            self.studio.session,
            as_api(self.timeline),
            folder or self.folder,
            self.fps,
            pause=pause or self.pauses.append,
        )

    def still(self, name: str) -> Path:
        return self.folder / name


@pytest.fixture
def make_shots(make_studio: Callable[..., Studio], tmp_path: Path) -> Callable[..., Shots]:
    def make(rate: float = 30.0, length: int = LENGTH) -> Shots:
        studio = make_studio(rate)
        timeline = add_timeline(studio.project, "shots", length)
        studio.project.render = tint_by_frame
        return Shots(studio, timeline, tmp_path / "stills", round(rate), [])

    return make


@pytest.fixture
def shots(make_shots: Callable[..., Shots]) -> Shots:
    return make_shots()


@pytest.fixture
def grabber(shots: Shots) -> StillGrabber:
    return shots.new_grabber()


def pixel(path: Path) -> tuple[int, ...]:
    with Image.open(path) as picture:
        corner = picture.convert("RGB").getpixel((0, 0))
    assert isinstance(corner, tuple)
    return corner


class TestGrab:
    def test_the_file_is_named_after_the_label_and_the_frame(
        self, grabber: StillGrabber, shots: Shots
    ) -> None:
        assert grabber.grab(7, "title") == shots.still("title_0007.png")

    def test_the_frame_asked_for_is_the_frame_exported(self, grabber: StillGrabber) -> None:
        assert pixel(grabber.grab(42, "check")) == (42, 0, 0)

    def test_the_playhead_goes_to_that_frame_of_the_timeline(
        self, grabber: StillGrabber, shots: Shots
    ) -> None:
        grabber.grab(61, "check")

        assert shots.timeline.timecode == "01:00:02:01"

    def test_resolve_gets_a_moment_to_settle_before_the_export(
        self, grabber: StillGrabber, shots: Shots
    ) -> None:
        grabber.grab(1, "check")

        assert shots.pauses[0] == pytest.approx(0.4)

    def test_a_still_that_is_there_at_once_needs_no_waiting_beyond_the_settle(
        self, grabber: StillGrabber, shots: Shots
    ) -> None:
        grabber.grab(1, "check")

        assert shots.pauses == [stills.SETTLE_S]

    @pytest.mark.parametrize("frame", [0, LENGTH - 1])
    def test_the_first_and_the_last_frame_can_be_taken(
        self, grabber: StillGrabber, shots: Shots, frame: int
    ) -> None:
        assert pixel(grabber.grab(frame, "edge")) == (frame, 0, 0)

    @pytest.mark.parametrize(
        "label",
        ["a", "x" * 80, "two words", "v1.2", "dash-ed", "under_score", "AZaz09", ".", "..", "-"],
    )
    def test_every_kind_of_label_character_and_the_longest_label_are_accepted(
        self, grabber: StillGrabber, shots: Shots, label: str
    ) -> None:
        assert grabber.grab(2, label) == shots.still(f"{label}_0002.png")

    def test_the_folder_is_made_when_it_is_missing(self, shots: Shots, tmp_path: Path) -> None:
        deep = tmp_path / "a" / "b"

        shots.new_grabber(deep).grab(3, "x")

        assert (deep / "x_0003.png").is_file()

    def test_a_folder_that_is_there_already_is_used_as_it_is(self, shots: Shots) -> None:
        shots.folder.mkdir()
        (shots.folder / "keep.txt").write_text("mine")

        shots.new_grabber().grab(3, "x")

        assert (shots.folder / "keep.txt").read_text() == "mine"

    def test_frames_can_be_taken_in_any_order_and_the_same_frame_under_other_labels(
        self, grabber: StillGrabber, shots: Shots
    ) -> None:
        taken = [grabber.grab(9, "a"), grabber.grab(3, "b"), grabber.grab(9, "c")]

        assert [pixel(path)[0] for path in taken] == [9, 3, 9]
        assert sorted(path.name for path in shots.folder.iterdir()) == [
            "a_0009.png",
            "b_0003.png",
            "c_0009.png",
        ]

    def test_a_frame_number_longer_than_four_digits_is_written_in_full(
        self, make_shots: Callable[..., Shots]
    ) -> None:
        long_cut = make_shots(length=10_001)

        path = long_cut.new_grabber().grab(10_000, "long")

        assert path == long_cut.still("long_10000.png")


class TestRatesAndStarts:
    @pytest.mark.parametrize(
        ("rate", "start", "timecode"),
        [
            (24.0, 86400, "01:00:02:13"),
            (25.0, 90000, "01:00:02:11"),
            (30.0, 108000, "01:00:02:01"),
            (23.976, 86400, "01:00:02:13"),
        ],
    )
    def test_the_playhead_goes_where_the_timeline_counts_that_frame(
        self, make_shots: Callable[..., Shots], rate: float, start: int, timecode: str
    ) -> None:
        shots = make_shots(rate)

        shots.new_grabber().grab(61, "x")

        assert shots.timeline.GetStartFrame() == start
        assert shots.timeline.timecode == timecode

    @pytest.mark.parametrize("rate", [24.0, 25.0, 30.0, 23.976])
    @pytest.mark.parametrize("frame", [0, 1, 37, LENGTH - 1])
    def test_the_frame_asked_for_is_the_frame_exported_at_any_rate(
        self, make_shots: Callable[..., Shots], rate: float, frame: int
    ) -> None:
        shots = make_shots(rate)

        assert pixel(shots.new_grabber().grab(frame, "x")) == (frame, 0, 0)

    def test_the_start_is_the_one_the_timeline_reports(
        self, make_shots: Callable[..., Shots], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        shots = make_shots(25.0)
        start = 10 * 3600 * 25
        (item,) = shots.timeline.items
        item.start, item.end = start, start + LENGTH
        monkeypatch.setattr(shots.timeline, "GetStartTimecode", lambda: "10:00:00:00")
        monkeypatch.setattr(shots.timeline, "GetStartFrame", lambda: start)

        path = shots.new_grabber().grab(5, "x")

        assert shots.timeline.timecode == "10:00:00:05"
        assert pixel(path) == (5, 0, 0)


class TestBuildingTheGrabber:
    def test_the_timeline_is_opened_first_even_if_another_one_is_showing(
        self, shots: Shots
    ) -> None:
        other = add_timeline(shots.project, "other", LENGTH)
        assert shots.project.current is other

        shots.new_grabber()

        assert shots.project.current is shots.timeline

    def test_a_timeline_resolve_will_not_open_stops_the_build(self, shots: Shots) -> None:
        shots.project.accepts_timeline = False

        with pytest.raises(ResolveError, match="could not open timeline 'shots'"):
            shots.new_grabber()

    @pytest.mark.parametrize("folder", [Path("stills"), Path("../stills"), Path()])
    def test_a_relative_folder_is_refused(self, shots: Shots, folder: Path) -> None:
        with pytest.raises(ValueError, match="the still folder must be an absolute path"):
            shots.new_grabber(folder)

    def test_a_folder_given_as_text_is_refused(self, shots: Shots) -> None:
        with pytest.raises(ValueError, match="absolute path"):
            shots.new_grabber(str(shots.folder))  # type: ignore[arg-type]

    @pytest.mark.parametrize("below", [False, True])
    def test_a_folder_that_cannot_be_made_is_named(
        self, shots: Shots, tmp_path: Path, below: bool
    ) -> None:
        plain = tmp_path / "plain"
        plain.write_text("x")
        folder = plain / "stills" if below else plain

        with pytest.raises(ValueError, match="cannot be created") as raised:
            shots.new_grabber(folder)

        assert isinstance(raised.value.__cause__, OSError)

    def test_a_missing_timeline_is_refused_before_the_folder_is_made(self, shots: Shots) -> None:
        with pytest.raises(ValueError, match="a timeline is needed for stills, got None"):
            StillGrabber(
                shots.studio.session,
                None,  # type: ignore[arg-type]
                shots.folder,
                shots.fps,
                pause=shots.pauses.append,
            )

        assert not shots.folder.exists()

    @pytest.mark.parametrize("pause", [None, 0.4, "0.4"])
    def test_a_pause_that_cannot_be_called_is_refused_before_anything_is_touched(
        self, shots: Shots, pause: object
    ) -> None:
        other = add_timeline(shots.project, "other", LENGTH)

        message = re.escape(f"the pause must be a function taking seconds, got {pause!r}")

        with pytest.raises(ValueError, match=message):
            StillGrabber(
                shots.studio.session,
                as_api(shots.timeline),
                shots.folder,
                shots.fps,
                pause=pause,  # type: ignore[arg-type]
            )

        assert shots.project.current is other
        assert not shots.folder.exists()

    def test_a_refused_folder_leaves_resolve_alone(self, shots: Shots) -> None:
        other = add_timeline(shots.project, "other", LENGTH)
        shots.project.ui.page = "color"

        with pytest.raises(ValueError, match="absolute path"):
            shots.new_grabber(Path("stills"))

        assert shots.project.current is other
        assert shots.studio.resolve.GetCurrentPage() == "color"

    @pytest.mark.parametrize("fps", [0, -1, 29.97, 23.976, "30", None])
    def test_a_frame_rate_that_is_not_whole_is_refused_before_anything_is_touched(
        self, shots: Shots, fps: object
    ) -> None:
        other = add_timeline(shots.project, "other", LENGTH)

        with pytest.raises(ValueError, match="fps must be a whole number"):
            StillGrabber(
                shots.studio.session,
                as_api(shots.timeline),
                shots.folder,
                fps,  # type: ignore[arg-type]
                pause=shots.pauses.append,
            )

        assert shots.project.current is other
        assert not shots.folder.exists()

    def test_a_drop_frame_start_is_refused_in_plain_words(
        self, shots: Shots, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(shots.timeline, "GetStartTimecode", lambda: "01:00:00;00")

        with pytest.raises(ValueError, match="drop-frame timecodes are not supported"):
            shots.new_grabber()

    def test_a_start_that_is_no_timecode_is_refused(
        self, shots: Shots, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(shots.timeline, "GetStartTimecode", lambda: "not a timecode")

        with pytest.raises(ValueError, match="timecode must look like"):
            shots.new_grabber()

    def test_the_pause_is_the_real_sleep_unless_another_is_given(self) -> None:
        assert inspect.signature(StillGrabber).parameters["pause"].default is time.sleep


class TestThePage:
    @pytest.mark.parametrize("page", ["deliver", "color", "edit"])
    def test_a_still_is_taken_whatever_page_resolve_was_left_on(
        self, shots: Shots, page: str
    ) -> None:
        shots.project.ui.page = page

        grabber = shots.new_grabber()

        assert grabber.grab(3, "x").is_file()
        assert shots.studio.session.resolve.GetCurrentPage() == "edit"

    def test_a_page_that_will_not_open_stops_before_anything_is_exported(
        self, shots: Shots, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(shots.studio.resolve, "OpenPage", lambda page: False)

        with pytest.raises(ResolveError, match="open the edit page"):
            shots.new_grabber()

        assert shots.project.stills == []

    def test_a_page_that_opens_but_reads_back_wrong_stops_the_build(
        self, shots: Shots, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(shots.studio.resolve, "GetCurrentPage", lambda: "deliver")

        with pytest.raises(ResolveError, match="shows the 'deliver' page, not 'edit'"):
            shots.new_grabber()

    def test_a_render_after_the_build_makes_the_old_grabber_refuse_not_export_nothing(
        self, grabber: StillGrabber, shots: Shots
    ) -> None:
        shots.project.ui.page = "deliver"

        with pytest.raises(
            ResolveError, match=r"'deliver' page, where a still is refused: make a new StillGrabber"
        ):
            grabber.grab(3, "x")

        assert shots.project.stills == []
        assert shots.timeline.timecode == ""

    def test_a_new_grabber_after_a_render_works_again(
        self, grabber: StillGrabber, shots: Shots
    ) -> None:
        shots.project.ui.page = "deliver"

        assert shots.new_grabber(shots.folder / "again").grab(3, "x").is_file()


class TestTheTimelineIsTheOneOpen:
    def test_another_timeline_opened_after_the_build_stops_the_still(
        self, grabber: StillGrabber, shots: Shots
    ) -> None:
        add_timeline(shots.project, "other", LENGTH)

        with pytest.raises(
            ResolveError,
            match="shows timeline 'other', not 'shots': the still would be of another timeline",
        ):
            grabber.grab(3, "x")

        assert shots.project.stills == []

    def test_no_timeline_open_stops_the_still(self, grabber: StillGrabber, shots: Shots) -> None:
        shots.project.current = None

        with pytest.raises(ResolveError, match="shows timeline None, not 'shots'"):
            grabber.grab(3, "x")

        assert shots.project.stills == []

    def test_another_project_open_stops_the_still(
        self, grabber: StillGrabber, shots: Shots
    ) -> None:
        shots.studio.resolve.manager.projects["other"] = FakeProject("other")
        shots.studio.resolve.manager.LoadProject("other")

        with pytest.raises(ResolveError, match="not 'studio'"):
            grabber.grab(3, "x")

        assert shots.timeline.timecode == ""


class TestWhatIsRefused:
    @pytest.mark.parametrize("frame", [-1, LENGTH, LENGTH + 50, 10**9])
    def test_a_frame_outside_the_timeline_is_refused_before_anything_is_exported(
        self, grabber: StillGrabber, shots: Shots, frame: int
    ) -> None:
        with pytest.raises(ValueError, match=f"frame {frame} is outside the 100 frames of 'shots'"):
            grabber.grab(frame, "x")

        assert shots.project.stills == []
        assert shots.timeline.timecode == ""

    @pytest.mark.parametrize("frame", [3.0, 2.5, True, False, "3", None])
    def test_a_frame_that_is_not_a_whole_number_is_refused(
        self, grabber: StillGrabber, shots: Shots, frame: object
    ) -> None:
        with pytest.raises(ValueError, match="a frame is a whole number counted from the start"):
            grabber.grab(frame, "x")  # type: ignore[arg-type]

        assert shots.project.stills == []

    def test_a_timeline_with_no_frames_has_no_frame_to_take(
        self, make_shots: Callable[..., Shots]
    ) -> None:
        empty = make_shots(length=0)

        with pytest.raises(ValueError, match="frame 0 is outside the 0 frames"):
            empty.new_grabber().grab(0, "x")

    def test_a_one_frame_timeline_has_only_frame_zero(
        self, make_shots: Callable[..., Shots]
    ) -> None:
        single = make_shots(length=1)
        grabber = single.new_grabber()

        assert grabber.grab(0, "x").is_file()
        with pytest.raises(ValueError, match="frame 1 is outside the 1 frames"):
            grabber.grab(1, "x")

    @pytest.mark.parametrize(
        "label", [*ODD_LABELS, "\u043a\u043b\u044e\u0447", "caf\u00e9", "q?", "*"]
    )
    def test_a_label_that_could_leave_the_folder_or_name_nothing_is_refused(
        self, grabber: StillGrabber, shots: Shots, label: str
    ) -> None:
        with pytest.raises(ValueError, match="a still label is 1-80 letters"):
            grabber.grab(1, label)

        assert shots.project.stills == []
        assert list(shots.folder.iterdir()) == []

    @pytest.mark.parametrize("label", [None, 5, b"x"])
    def test_a_label_that_is_not_text_is_refused(
        self, grabber: StillGrabber, label: object
    ) -> None:
        with pytest.raises(ValueError, match="a still label is 1-80 letters"):
            grabber.grab(1, label)  # type: ignore[arg-type]

    def test_the_offending_label_is_in_the_message(self, grabber: StillGrabber) -> None:
        with pytest.raises(ValueError, match=r"got 'a/b'"):
            grabber.grab(1, "a/b")

    def test_a_playhead_that_will_not_move_is_named(
        self, grabber: StillGrabber, shots: Shots, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(shots.timeline, "SetCurrentTimecode", lambda timecode: False)

        with pytest.raises(ResolveError, match="move the playhead to frame 9"):
            grabber.grab(9, "x")

        assert shots.project.stills == []

    def test_a_playhead_the_setter_said_it_moved_but_did_not_is_named_before_the_export(
        self, grabber: StillGrabber, shots: Shots, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Resolve answers True to a move it did not make; the export would be of the previous frame.
        grabber.grab(3, "first")
        monkeypatch.setattr(shots.timeline, "SetCurrentTimecode", lambda timecode: True)

        with pytest.raises(
            ResolveError,
            match=(
                r"playhead is at 01:00:00:03, not at 01:00:00:09 \(frame 9\): "
                "the still would show another frame"
            ),
        ):
            grabber.grab(9, "second")

        assert [shot.name for shot in shots.project.stills] == ["first_0003.png"]

    @pytest.mark.parametrize("offset", [-1, 1, 30])
    def test_a_playhead_one_frame_or_one_second_away_is_not_good_enough(
        self, grabber: StillGrabber, shots: Shots, monkeypatch: pytest.MonkeyPatch, offset: int
    ) -> None:
        landed = to_timecode(108000 + 9 + offset, 30)
        monkeypatch.setattr(shots.timeline, "GetCurrentTimecode", lambda: landed)

        with pytest.raises(ResolveError, match=f"playhead is at {landed}, not at 01:00:00:09"):
            grabber.grab(9, "x")

        assert shots.project.stills == []

    def test_a_refused_export_is_named(self, grabber: StillGrabber, shots: Shots) -> None:
        shots.project.still_refused = True

        with pytest.raises(ResolveError, match="export the still of frame 9"):
            grabber.grab(9, "x")


class TestExistingStills:
    def test_an_existing_still_is_never_overwritten(
        self, grabber: StillGrabber, shots: Shots
    ) -> None:
        mine = shots.still("x_0005.png")
        mine.write_text("mine")

        with pytest.raises(ResolveError, match="not overwriting"):
            grabber.grab(5, "x")

        assert mine.read_text() == "mine"
        assert shots.project.stills == []

    def test_an_empty_file_of_that_name_is_in_the_way_too(
        self, grabber: StillGrabber, shots: Shots
    ) -> None:
        shots.still("x_0005.png").write_bytes(b"")

        with pytest.raises(ResolveError, match="not overwriting"):
            grabber.grab(5, "x")

    def test_a_folder_of_that_name_is_in_the_way_too(
        self, grabber: StillGrabber, shots: Shots
    ) -> None:
        shots.still("x_0005.png").mkdir()

        with pytest.raises(ResolveError, match="not overwriting"):
            grabber.grab(5, "x")

    def test_a_link_to_nowhere_is_in_the_way_too(self, grabber: StillGrabber, shots: Shots) -> None:
        link = shots.still("x_0005.png")
        link.symlink_to(shots.folder / "nowhere.png")

        with pytest.raises(ResolveError, match="not overwriting"):
            grabber.grab(5, "x")

        assert link.is_symlink()
        assert not (shots.folder / "nowhere.png").exists()

    def test_a_link_to_a_file_is_in_the_way_too(
        self, grabber: StillGrabber, shots: Shots, tmp_path: Path
    ) -> None:
        other = tmp_path / "other.png"
        other.write_text("mine")
        shots.still("x_0005.png").symlink_to(other)

        with pytest.raises(ResolveError, match="not overwriting"):
            grabber.grab(5, "x")

        assert other.read_text() == "mine"

    def test_the_same_frame_twice_under_one_label_is_refused_the_second_time(
        self, grabber: StillGrabber, shots: Shots
    ) -> None:
        first = grabber.grab(5, "x")
        before = first.read_bytes()

        with pytest.raises(ResolveError, match="not overwriting"):
            grabber.grab(5, "x")

        assert first.read_bytes() == before
        assert len(shots.project.stills) == 1

    def test_a_second_grabber_on_the_same_folder_cannot_overwrite_the_first_ones_stills(
        self, grabber: StillGrabber, shots: Shots
    ) -> None:
        grabber.grab(5, "x")

        with pytest.raises(ResolveError, match="not overwriting"):
            shots.new_grabber().grab(5, "x")

    def test_other_frames_and_labels_beside_an_existing_still_are_fine(
        self, grabber: StillGrabber, shots: Shots
    ) -> None:
        shots.still("x_0005.png").write_text("mine")

        assert grabber.grab(6, "x").is_file()
        assert grabber.grab(5, "y").is_file()


class TestWhenTheFileNeverComes:
    @pytest.mark.parametrize("mode", ["nothing", "empty"])
    def test_an_export_that_wrote_nothing_usable_is_an_error_after_a_bounded_wait(
        self, grabber: StillGrabber, shots: Shots, mode: str
    ) -> None:
        shots.project.still_writes = mode

        with pytest.raises(ResolveError, match=r"wrote no still to .*x_0009\.png"):
            grabber.grab(9, "x")

        assert sum(shots.pauses[1:]) == pytest.approx(4.0)
        assert shots.pauses.count(stills.WRITE_POLL_S) == stills.WRITE_POLLS
        assert shots.pauses == [stills.SETTLE_S] + [stills.WRITE_POLL_S] * stills.WRITE_POLLS

    def test_a_file_that_appears_late_is_waited_for(self, shots: Shots) -> None:
        target = shots.still("late_0009.png")
        polls: list[float] = []

        def pause(seconds: float) -> None:
            polls.append(seconds)
            if len(polls) == 3:
                Image.new("RGB", (4, 4)).save(target)

        shots.project.still_writes = "nothing"

        assert shots.new_grabber(pause=pause).grab(9, "late") == target
        assert len(polls) == 3

    def test_a_file_that_appears_during_the_very_last_pause_is_found(self, shots: Shots) -> None:
        target = shots.still("late_0009.png")
        polls: list[float] = []

        def pause(seconds: float) -> None:
            polls.append(seconds)
            if len(polls) == 1 + stills.WRITE_POLLS:
                Image.new("RGB", (4, 4)).save(target)

        shots.project.still_writes = "nothing"

        assert shots.new_grabber(pause=pause).grab(9, "late") == target

    def test_a_file_that_is_empty_at_first_is_waited_for_until_it_holds_data(
        self, shots: Shots
    ) -> None:
        target = shots.still("slow_0009.png")
        polls: list[float] = []

        def pause(seconds: float) -> None:
            polls.append(seconds)
            if len(polls) == 4:
                Image.new("RGB", (4, 4)).save(target)

        shots.project.still_writes = "empty"

        assert shots.new_grabber(pause=pause).grab(9, "slow") == target
        assert target.stat().st_size > 0
        assert len(polls) == 4

    def test_a_folder_where_the_still_should_be_does_not_count_as_a_picture(
        self, shots: Shots
    ) -> None:
        target = shots.still("odd_0009.png")
        polls: list[float] = []

        def pause(seconds: float) -> None:
            polls.append(seconds)
            if len(polls) == 2:
                target.mkdir()

        shots.project.still_writes = "nothing"

        with pytest.raises(ResolveError, match="wrote no still"):
            shots.new_grabber(pause=pause).grab(9, "odd")


class TestWhatIsLogged:
    @pytest.fixture(autouse=True)
    def capture_info(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.INFO, logger="dvrkit.stills")

    def test_the_build_is_logged(self, shots: Shots, caplog: pytest.LogCaptureFixture) -> None:
        shots.new_grabber()

        assert f"taking stills of timeline 'shots' into {shots.folder}" in caplog.text
        assert errors_logged(caplog) == []

    def test_a_still_is_logged_with_its_frame_and_path(
        self, grabber: StillGrabber, caplog: pytest.LogCaptureFixture
    ) -> None:
        path = grabber.grab(5, "x")

        assert f"still of frame 5 written to {path}" in caplog.text
        assert errors_logged(caplog) == []

    def test_a_timeline_that_will_not_open_is_logged_as_an_error(
        self, shots: Shots, caplog: pytest.LogCaptureFixture
    ) -> None:
        shots.project.accepts_timeline = False

        with pytest.raises(ResolveError):
            shots.new_grabber()

        assert errors_logged(caplog) == [
            "stills of timeline 'shots' cannot start: could not open timeline 'shots'"
        ]

    def test_a_page_that_will_not_open_is_logged_as_an_error(
        self, shots: Shots, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        monkeypatch.setattr(shots.studio.resolve, "OpenPage", lambda page: False)

        with pytest.raises(ResolveError):
            shots.new_grabber()

        assert errors_logged(caplog) == [
            "stills of timeline 'shots' cannot start: Resolve refused to open the edit page"
        ]

    def test_a_failure_that_is_no_refusal_keeps_its_own_traceback_and_is_not_logged(
        self, shots: Shots, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        def broken(page: str) -> bool:
            raise RuntimeError("connection lost")

        monkeypatch.setattr(shots.studio.resolve, "OpenPage", broken)

        with pytest.raises(RuntimeError, match="connection lost"):
            shots.new_grabber()

        assert errors_logged(caplog) == []

    def test_a_refused_export_is_logged_as_an_error(
        self, grabber: StillGrabber, shots: Shots, caplog: pytest.LogCaptureFixture
    ) -> None:
        shots.project.still_refused = True

        with pytest.raises(ResolveError):
            grabber.grab(9, "x")

        assert errors_logged(caplog) == [
            "still of frame 9 failed: Resolve refused to export the still of frame 9"
        ]

    def test_a_still_that_never_comes_is_logged_as_an_error(
        self, grabber: StillGrabber, shots: Shots, caplog: pytest.LogCaptureFixture
    ) -> None:
        shots.project.still_writes = "nothing"

        with pytest.raises(ResolveError):
            grabber.grab(9, "x")

        assert errors_logged(caplog) == [
            "still of frame 9 failed: Resolve answered the export but wrote no still to "
            f"{shots.still('x_0009.png')}"
        ]

    def test_a_still_that_is_in_the_way_is_logged_as_an_error(
        self, grabber: StillGrabber, shots: Shots, caplog: pytest.LogCaptureFixture
    ) -> None:
        taken = grabber.grab(5, "x")
        caplog.clear()

        with pytest.raises(ResolveError):
            grabber.grab(5, "x")

        assert errors_logged(caplog) == [
            f"still of frame 5 failed: a still is already there, not overwriting it: {taken}"
        ]

    @pytest.mark.parametrize(
        ("frame", "label", "fragment"),
        [
            (LENGTH, "x", "is outside the"),
            (-1, "x", "is outside the"),
            (1.5, "x", "a whole number"),
            (1, "a/b", "a still label is"),
        ],
    )
    def test_a_bad_argument_is_the_callers_to_fix_and_not_logged_as_a_failure(
        self,
        grabber: StillGrabber,
        caplog: pytest.LogCaptureFixture,
        frame: object,
        label: str,
        fragment: str,
    ) -> None:
        with pytest.raises(ValueError, match=fragment):
            grabber.grab(frame, label)  # type: ignore[arg-type]

        assert errors_logged(caplog) == []
