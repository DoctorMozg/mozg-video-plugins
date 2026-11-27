"""Which frames of a take go into which picture of the sheet, and how a cell is cited."""

from __future__ import annotations

import pytest
from fal_motion_docs import event, scan_at, scan_of
from falkit.judge_layout import (
    CELLS,
    LAST_REF,
    MAX_ONSETS,
    MAX_SHEETS,
    MAX_WINDOWS,
    SHEET_STEP_S,
    Cell,
    LargeFrame,
    LastFrame,
    Layout,
    OutPoint,
    plan_layout,
)


def frames_of(layout: Layout, number: int) -> list[int]:
    return [cell.frame for cell in layout.pictures[number - 1].cells]


@pytest.fixture
def two_seconds() -> Layout:
    return plan_layout(scan_of(48))


@pytest.fixture
def with_a_cut() -> Layout:
    return plan_layout(scan_of(60, event("cut", 30, 31)))


@pytest.fixture
def with_an_impact() -> Layout:
    """Two seconds at 24 fps with an impact onset at frame 20 and a window ending at 1 s."""
    return plan_layout(scan_of(48, event("impact", 20)), {"cut-1": 1.0})


def large_of(layout: Layout) -> list[tuple[str, int]]:
    return [(each.ref, each.frame) for each in layout.large]


class TestTheSheetPictures:
    def test_a_take_is_read_at_four_frames_a_second(self, two_seconds: Layout) -> None:
        assert two_seconds.step_s == SHEET_STEP_S == 0.25
        assert frames_of(two_seconds, 1) == [1, 7, 13, 19, 25, 31, 37, 43]

    def test_a_cell_knows_its_frame_and_its_second(self, two_seconds: Layout) -> None:
        cell = two_seconds.pictures[0].cells[4]

        assert (cell.frame, cell.seconds) == (25, 1.0)

    def test_twelve_cells_fill_a_picture_and_the_rest_start_the_next(self) -> None:
        layout = plan_layout(scan_of(120))

        assert [len(each.cells) for each in layout.sheets] == [12, 8]
        assert [each.number for each in layout.pictures] == [1, 2]
        assert layout.pictures[1].cells[0].cell == 1

    def test_the_cells_are_read_row_by_row_from_the_top_left(self, two_seconds: Layout) -> None:
        places = [(cell.row, cell.col) for cell in two_seconds.pictures[0].cells]

        assert places == [(1, 1), (1, 2), (1, 3), (1, 4), (2, 1), (2, 2), (2, 3), (2, 4)]

    def test_a_cell_is_cited_by_picture_and_place(self, two_seconds: Layout) -> None:
        assert two_seconds.pictures[0].cells[4].ref == "1.5"

    def test_the_legend_says_where_each_cell_lies(self, two_seconds: Layout) -> None:
        legend = two_seconds.legend()

        assert legend[4] == "Picture 1, cell 5 (row 2, col 1): frame 25, 1.00 s"
        assert len(legend) == 8

    def test_the_large_last_frame_is_the_last_frame_of_the_take(self, two_seconds: Layout) -> None:
        assert isinstance(two_seconds.last, LastFrame)
        assert two_seconds.last.frame == 48
        assert two_seconds.last.seconds == pytest.approx(47 / 24)

    def test_a_take_of_one_frame_has_one_cell(self) -> None:
        layout = plan_layout(scan_of(1))

        assert frames_of(layout, 1) == [1]
        assert layout.last.frame == 1

    def test_two_frames_far_apart_give_two_cells_and_not_five(self) -> None:
        layout = plan_layout(scan_at((0.0, 1.0)))

        assert frames_of(layout, 1) == [1, 2]

    def test_a_take_of_uneven_rate_is_sampled_by_time_and_not_by_frame_number(self) -> None:
        # Frame 2 lies at 0.1 s, and the mark at 0.25 s is nearer to frame 3 at 0.2 s.
        layout = plan_layout(scan_at((0.0, 0.1, 0.2, 1.0, 1.1, 2.0)))

        assert frames_of(layout, 1) == [1, 3, 4, 5, 6]

    def test_the_same_scan_always_gives_the_same_layout(self) -> None:
        scan = scan_of(60, event("cut", 30, 31))

        assert plan_layout(scan) == plan_layout(scan)


class TestALongTake:
    def test_the_longest_take_that_fits_is_still_read_at_four_frames_a_second(self) -> None:
        most = MAX_SHEETS * CELLS
        scan = scan_of(int(17.75 * 24) + 1)

        layout = plan_layout(scan)

        assert layout.step_s == SHEET_STEP_S
        assert sum(len(each.cells) for each in layout.sheets) == most

    def test_a_longer_take_is_read_at_a_wider_step_and_not_refused(self) -> None:
        layout = plan_layout(scan_of(24 * 60))

        assert layout.step_s > SHEET_STEP_S
        assert len(layout.sheets) == MAX_SHEETS
        assert sum(len(each.cells) for each in layout.sheets) <= MAX_SHEETS * CELLS

    def test_the_wider_step_still_starts_at_the_first_frame_and_reaches_near_the_end(self) -> None:
        layout = plan_layout(scan_of(24 * 60))
        cells = [cell for each in layout.sheets for cell in each.cells]

        assert cells[0].frame == 1
        assert layout.last.seconds - cells[-1].seconds <= layout.step_s


class TestTheWindows:
    def test_a_cut_gets_a_picture_of_twelve_frames_at_the_takes_own_rate(
        self, with_a_cut: Layout
    ) -> None:
        [window] = with_a_cut.windows

        assert window.kind == "window"
        assert [cell.frame for cell in window.cells] == list(range(25, 37))
        assert window.event == event("cut", 30, 31)

    def test_the_windows_come_after_the_sheets_in_the_numbering(self, with_a_cut: Layout) -> None:
        assert [each.kind for each in with_a_cut.pictures] == ["sheet", "window"]
        assert with_a_cut.windows[0].number == len(with_a_cut.sheets) + 1

    def test_the_window_sits_on_the_event_whichever_place_the_cell_has(
        self, with_a_cut: Layout
    ) -> None:
        [window] = with_a_cut.windows

        assert with_a_cut.window_for(event("cut", 30, 31)) is window

    def test_a_window_at_the_start_of_the_take_begins_with_its_first_frame(self) -> None:
        layout = plan_layout(scan_of(60, event("flash", 2)))

        assert layout.windows[0].cells[0].frame == 1

    def test_a_window_at_the_end_of_the_take_ends_with_its_last_frame(self) -> None:
        layout = plan_layout(scan_of(60, event("black", 59, 60)))

        assert layout.windows[0].cells[-1].frame == 60
        assert len(layout.windows[0].cells) == CELLS

    def test_a_take_shorter_than_a_window_is_shown_whole(self) -> None:
        layout = plan_layout(scan_of(8, event("cut", 4, 5)))

        assert [cell.frame for cell in layout.windows[0].cells] == list(range(1, 9))

    def test_a_long_run_of_black_is_shown_from_just_before_it_begins(self) -> None:
        layout = plan_layout(scan_of(90, event("black", 31, 50)))

        assert layout.windows[0].cells[0].frame == 28

    @pytest.mark.parametrize("kind", ["freeze", "bad_start"])
    def test_a_freeze_and_a_bad_start_are_told_in_words_and_get_no_window(self, kind: str) -> None:
        layout = plan_layout(scan_of(60, event(kind, 1, 8)))  # type: ignore[arg-type]

        assert layout.windows == ()

    def test_two_events_in_one_window_share_it(self) -> None:
        near = (event("cut", 30, 31), event("flash", 33))

        layout = plan_layout(scan_of(60, *near))

        assert len(layout.windows) == 1
        assert layout.window_for(near[0]) is layout.window_for(near[1])
        assert layout.window_for(near[1]) is not None

    def test_no_more_windows_than_the_sheet_holds_and_the_rest_are_found_by_cell(self) -> None:
        events = tuple(event("cut", 20 + 20 * place, 21 + 20 * place) for place in range(10))

        layout = plan_layout(scan_of(260, *events))

        assert len(layout.windows) == MAX_WINDOWS
        assert layout.window_for(events[-1]) is None
        assert layout.nearest(events[-1].from_frame).ref in {
            cell.ref for each in layout.sheets for cell in each.cells
        }

    def test_a_take_with_no_event_has_no_window(self, two_seconds: Layout) -> None:
        assert two_seconds.windows == ()


class TestTheOnsetFrames:
    def test_an_impact_onset_and_three_frames_either_side_go_large(
        self, with_an_impact: Layout
    ) -> None:
        onsets = [each for each in with_an_impact.large if each.kind == "onset"]

        assert [(each.ref, each.frame) for each in onsets] == [
            ("I1.1", 17),
            ("I1.2", 20),
            ("I1.3", 23),
        ]
        assert {each.onset for each in onsets} == {20}
        assert onsets[1].seconds == pytest.approx(19 / 24)

    @pytest.mark.parametrize(
        ("onset", "frames"),
        [(2, [1, 2, 5]), (1, [1, 4]), (47, [44, 47, 48]), (48, [45, 48])],
        ids=["near the start", "at the first frame", "near the end", "at the last frame"],
    )
    def test_the_frames_stop_at_the_ends_of_the_take(self, onset: int, frames: list[int]) -> None:
        layout = plan_layout(scan_of(48, event("impact", onset)))

        assert [each.frame for each in layout.large] == frames
        assert [each.ref for each in layout.large][-1] == f"I1.{len(frames)}"

    def test_each_onset_is_numbered_in_the_order_of_the_take(self) -> None:
        layout = plan_layout(scan_of(96, event("impact", 20), event("impact", 70)))

        assert large_of(layout) == [
            ("I1.1", 17),
            ("I1.2", 20),
            ("I1.3", 23),
            ("I2.1", 67),
            ("I2.2", 70),
            ("I2.3", 73),
        ]

    def test_no_more_onsets_go_large_than_the_cap(self) -> None:
        impacts = tuple(event("impact", 10 + 10 * place) for place in range(MAX_ONSETS + 1))

        layout = plan_layout(scan_of(96, *impacts))

        assert len(layout.large) == 3 * MAX_ONSETS
        assert layout.large[-1].ref == f"I{MAX_ONSETS}.3"

    def test_an_impact_gets_no_window_and_other_events_no_large_frame(self) -> None:
        layout = plan_layout(scan_of(60, event("impact", 20), event("cut", 40, 41)))

        assert [each.event for each in layout.windows] == [event("cut", 40, 41)]
        assert {each.onset for each in layout.large} == {20}


class TestTheOutPoints:
    def test_the_frame_of_an_out_point_goes_large_as_e1(self, with_an_impact: Layout) -> None:
        assert with_an_impact.large[-1] == LargeFrame("E1", "out_point", 25, 1.0)
        assert with_an_impact.out_points == (OutPoint("cut-1", 1.0, "E1", 25),)

    def test_an_out_point_at_the_end_of_the_take_is_the_large_last_frame(self) -> None:
        layout = plan_layout(scan_of(48), {"cut-1": 2.0})

        assert layout.large == ()
        assert layout.out_points == (OutPoint("cut-1", 2.0, LAST_REF, 48),)

    def test_joints_that_end_on_one_frame_share_its_picture(self) -> None:
        layout = plan_layout(scan_of(48), {"cut-1": 1.0, "cut-2": 1.01})

        assert large_of(layout) == [("E1", 25)]
        assert [each.ref for each in layout.out_points] == ["E1", "E1"]

    def test_out_points_are_numbered_in_the_order_of_the_take(self) -> None:
        layout = plan_layout(scan_of(48), {"late": 1.5, "early": 0.5})

        assert large_of(layout) == [("E1", 13), ("E2", 37)]
        assert [(each.join, each.ref) for each in layout.out_points] == [
            ("early", "E1"),
            ("late", "E2"),
        ]

    def test_an_out_point_past_the_end_of_a_short_take_is_its_last_frame(self) -> None:
        layout = plan_layout(scan_of(48), {"cut-1": 4.0})

        assert layout.out_points == (OutPoint("cut-1", 4.0, LAST_REF, 48),)

    def test_the_onset_frames_come_before_the_out_points(self, with_an_impact: Layout) -> None:
        assert [each.kind for each in with_an_impact.large] == ["onset"] * 3 + ["out_point"]

    def test_a_take_without_joints_or_impacts_has_no_large_frame(self, two_seconds: Layout) -> None:
        assert (two_seconds.large, two_seconds.out_points) == ((), ())


class TestFindingACell:
    def test_a_reference_names_a_picture_and_a_place_in_it(self, two_seconds: Layout) -> None:
        found = two_seconds.locate("1.5")

        assert isinstance(found, Cell)
        assert found.frame == 25

    def test_a_window_cell_is_found_like_any_other(self, with_a_cut: Layout) -> None:
        found = with_a_cut.locate(f"{with_a_cut.windows[0].number}.6")

        assert isinstance(found, Cell)
        assert found.frame == 30

    def test_l_is_the_large_last_frame(self, two_seconds: Layout) -> None:
        assert two_seconds.locate(LAST_REF) is two_seconds.last

    @pytest.mark.parametrize(("ref", "frame"), [("I1.1", 17), ("I1.3", 23), ("E1", 25)])
    def test_a_large_frame_is_found_by_its_own_reference(
        self, with_an_impact: Layout, ref: str, frame: int
    ) -> None:
        found = with_an_impact.locate(ref)

        assert isinstance(found, LargeFrame)
        assert found.frame == frame

    @pytest.mark.parametrize("ref", ["I1.4", "I2.1", "E2", "I1", "e1", "i1.1"])
    def test_a_large_frame_the_layout_does_not_draw_is_nothing(
        self, with_an_impact: Layout, ref: str
    ) -> None:
        assert with_an_impact.locate(ref) is None

    @pytest.mark.parametrize(
        "ref",
        ["1.9", "2.1", "0.1", "1.0", "1", "1.", ".5", "01.1", "1.01", " 1.1", "1.1 ", "l", "1,5"],
    )
    def test_a_reference_that_is_no_cell_of_the_sheet_is_nothing(
        self, two_seconds: Layout, ref: str
    ) -> None:
        assert two_seconds.locate(ref) is None

    @pytest.mark.parametrize("ref", [5, None, 1.5, ["1.1"], True])
    def test_what_is_not_text_is_nothing(self, two_seconds: Layout, ref: object) -> None:
        assert two_seconds.locate(ref) is None

    def test_the_nearest_cell_is_one_of_a_contact_sheet_and_never_of_a_window(
        self, with_a_cut: Layout
    ) -> None:
        cell = with_a_cut.nearest(30)

        assert cell.picture in {each.number for each in with_a_cut.sheets}
        assert cell.frame == 31


class TestTheKey:
    def test_it_is_the_same_for_the_same_pictures(self) -> None:
        assert plan_layout(scan_of(60)).key == plan_layout(scan_of(60)).key

    def test_it_changes_with_the_length_of_the_take(self) -> None:
        assert plan_layout(scan_of(60)).key != plan_layout(scan_of(61)).key

    def test_it_changes_when_an_event_adds_a_window(self) -> None:
        assert plan_layout(scan_of(60)).key != plan_layout(scan_of(60, event("cut", 30, 31))).key

    def test_a_layout_without_large_frames_keeps_the_key_it_had_before_them(self) -> None:
        # The key of this layout in 0.10.0, so answers filed then still match their sheet.
        assert plan_layout(scan_of(48)).key == "824aa172a9c4"

    @pytest.mark.parametrize(
        "changed",
        [
            plan_layout(scan_of(48, event("impact", 20))),
            plan_layout(scan_of(48), {"cut-1": 1.0}),
        ],
        ids=["an onset", "an out point"],
    )
    def test_it_changes_with_a_large_frame(self, changed: Layout) -> None:
        assert changed.key != plan_layout(scan_of(48)).key

    def test_an_out_point_on_the_last_frame_draws_nothing_and_keeps_it(self) -> None:
        assert plan_layout(scan_of(48), {"cut-1": 2.0}).key == plan_layout(scan_of(48)).key


class TestWhatIsRefused:
    def test_something_that_is_no_scan(self) -> None:
        with pytest.raises(ValueError, match="scan must be a TakeScan"):
            plan_layout("scan")  # type: ignore[arg-type]

    def test_a_scan_that_saw_no_frame(self) -> None:
        with pytest.raises(ValueError, match="no frame times"):
            plan_layout(scan_at(()))

    @pytest.mark.parametrize(
        "out_points",
        [{"cut-1": -0.5}, {"": 1.0}, {"cut-1": "1"}, {"cut-1": True}, ["cut-1"], {1: 1.0}],
        ids=["negative", "empty id", "text", "bool", "list", "id not text"],
    )
    def test_out_points_that_are_not_join_ids_to_seconds(self, out_points: object) -> None:
        with pytest.raises(ValueError, match="out_points must map join ids to seconds"):
            plan_layout(scan_of(48), out_points)  # type: ignore[arg-type]
