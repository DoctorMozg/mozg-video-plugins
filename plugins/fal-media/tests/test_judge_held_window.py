"""The frames between the cells where a held prop was lost, and the pops read from them."""

from __future__ import annotations

import pytest
from fal_judge_docs import answered, person
from fal_motion_docs import clip_showing, scan_of, sheet_for
from falkit.judge_answer import check_answer
from falkit.judge_held import HELD_KEY, HeldTrack, tracked_refs
from falkit.judge_held_window import (
    POP_KEY,
    WINDOW_KEY,
    HeldWindows,
    held_gaps,
    held_pops,
    plan_windows,
    read_window,
    with_window,
)
from falkit.judge_sheet import Sheet
from falkit.ledger_cli_write import Refusal

BILLS = "stack of banknotes"
# The probe takes of the field report: 5 s at 30 fps, cells every 0.25 s.
FRAMES, RATE = 150, 30.0


@pytest.fixture(scope="module")
def sheet() -> Sheet:
    shown = {"people": [person("Ella")], "props": [{"name": BILLS, "held_by": "Ella"}]}
    return sheet_for(clip_showing("shot", **shown), scan=scan_of(FRAMES, rate=RATE))


def track(sheet: Sheet, held: tuple[str, ...], lost: str = "unseen") -> HeldTrack:
    """The bills held in the cells named and `lost` in every other."""
    assert sheet.layout is not None
    states = tuple((ref, "held" if ref in held else lost) for ref in tracked_refs(sheet.layout))
    return HeldTrack(BILLS, "Ella", states)  # type: ignore[arg-type]


def window_answer(windows: HeldWindows, *states: list[str]) -> dict[str, object]:
    """The answer to the window sheet: the states of each window's frames, in order."""
    cells: dict[str, str] = {}
    for each, seen in zip(windows.windows, states, strict=True):
        cells |= {cell.ref: state for cell, state in zip(each.picture.cells, seen, strict=True)}
    return {"sheet": windows.code, WINDOW_KEY: cells, "summary": "looked at every frame"}


# The tracks four judges gave on the probe windows, and two on a hand leaving the frame.
VANISHED = ["held", "held", "unseen", "unseen", "unseen", "empty", "empty", "empty", "empty"]
BLURRED_THEN_EMPTY = ["unseen", "unseen", "empty", "empty", "empty", "empty", "empty", "empty"]
LEFT_THE_FRAME = ["held"] * 7 + ["unseen"] * 2
PUT_DOWN = ["held", "held", "let_go", "empty", "empty", "empty", "empty", "empty", "empty"]


class TestTheGaps:
    def test_each_cell_held_before_one_lost_is_a_gap(self, sheet: Sheet) -> None:
        tracks = [track(sheet, ("1.1", "1.2", "1.9", "2.5", "2.6"))]

        gaps = held_gaps(tracks, sheet.take.layout)  # type: ignore[union-attr]

        assert [(gap.held_ref, gap.lost_ref) for gap in gaps] == [
            ("1.2", "1.3"),
            ("1.9", "1.10"),
            ("2.6", "2.7"),
        ]
        assert (gaps[0].held_frame, gaps[0].lost_frame) == (8, 16)

    def test_a_prop_seen_let_go_or_never_held_leaves_no_gap(self, sheet: Sheet) -> None:
        assert held_gaps([track(sheet, ())], sheet.take.layout) == ()  # type: ignore[union-attr]

    def test_a_window_holds_every_frame_between_and_follows_the_sheets_pictures(
        self, sheet: Sheet
    ) -> None:
        windows = plan_windows(sheet, [track(sheet, ("1.1", "1.2"))])

        [window] = windows.windows
        assert window.picture.number == len(sheet.take.layout.pictures) + 1  # type: ignore[union-attr]
        assert [cell.frame for cell in window.picture.cells] == list(range(8, 17))
        assert window.picture.cells[0].seconds == pytest.approx(7 / RATE, abs=1e-6)

    def test_a_long_gap_is_spread_over_one_grid_with_both_ends(self) -> None:
        # A 40 s take spreads its cells about 17 frames apart, more than one grid holds.
        shown = {"people": [person("Ella")], "props": [{"name": BILLS, "held_by": "Ella"}]}
        long_take = sheet_for(clip_showing("shot", **shown), scan=scan_of(1200, rate=RATE))

        [window] = plan_windows(long_take, [track(long_take, ("1.1",))]).windows

        frames = [cell.frame for cell in window.picture.cells]
        assert len(frames) == 12
        assert frames[0] == 1
        assert frames[-1] == long_take.take.layout.sheets[0].cells[1].frame  # type: ignore[union-attr]


class TestTheWindowAnswer:
    @pytest.mark.parametrize(
        ("seen", "popped"),
        [
            pytest.param(VANISHED, "frame 13", id="held, a blur, then an empty hand"),
            pytest.param(
                [*BLURRED_THEN_EMPTY, "unseen"], "frame 10", id="the first frames blurred"
            ),
            pytest.param(LEFT_THE_FRAME, None, id="a hand that leaves the frame"),
            pytest.param(PUT_DOWN, None, id="a prop seen let go"),
        ],
    )
    def test_only_an_empty_hand_with_no_letting_go_before_it_pops(
        self, sheet: Sheet, seen: list[str], popped: str | None
    ) -> None:
        windows = plan_windows(sheet, [track(sheet, ("1.1", "1.2"))])

        pops = held_pops(windows, read_window(windows, window_answer(windows, seen)))

        assert [f"frame {pop.cell.frame}" for pop in pops] == ([] if popped is None else [popped])

    @pytest.mark.parametrize(
        ("change", "wanted"),
        [
            pytest.param({"sheet": "0" * 12}, "and this window sheet is", id="another sheet"),
            pytest.param({WINDOW_KEY: []}, f"{WINDOW_KEY} must be an object", id="a list"),
            pytest.param({"cells": {}}, "fields nobody reads: cells", id="a stray field"),
        ],
    )
    def test_an_answer_of_the_wrong_shape_is_refused(
        self, sheet: Sheet, change: dict[str, object], wanted: str
    ) -> None:
        windows = plan_windows(sheet, [track(sheet, ("1.1", "1.2"))])

        with pytest.raises(Refusal, match=wanted):
            read_window(windows, window_answer(windows, VANISHED) | change)

    def test_a_frame_left_out_or_named_wrong_is_refused(self, sheet: Sheet) -> None:
        windows = plan_windows(sheet, [track(sheet, ("1.1", "1.2"))])
        document = window_answer(windows, VANISHED)
        cells = document[WINDOW_KEY]
        assert isinstance(cells, dict)
        first = windows.refs[0]
        del cells[first]
        cells["1.1"] = "held"

        with pytest.raises(Refusal) as refusal:
            read_window(windows, document)

        assert f"{WINDOW_KEY} names 1.1, which no window shows" in str(refusal.value)
        assert f"has no state for {first}" in str(refusal.value)


class TestThePopInTheAnswer:
    def test_a_pop_is_a_failed_major_entry_placed_at_its_frame(self, sheet: Sheet) -> None:
        held = track(sheet, ("1.1", "1.2"))
        document = answered(sheet) | {HELD_KEY: {BILLS: dict(held.states)}}
        answer = check_answer(sheet, document, fixable=False)
        windows = plan_windows(sheet, answer.held)
        states = read_window(windows, window_answer(windows, VANISHED))

        popped = with_window(answer, windows, states)

        [entry] = [each for each in popped.entries if each.question.key == POP_KEY]
        assert (entry.result, entry.severity, entry.question.tag) == ("fail", "major", "artefact")
        assert entry.cells == (windows.refs[5],)
        assert entry.from_s == pytest.approx(12 / RATE, abs=1e-6)
        assert entry.fix == f"Keep the {BILLS} in Ella's hand from the first frame to the last."
        assert entry in popped.acting
        assert popped.held_window == states[0]

    def test_a_window_with_no_pop_keeps_its_states_and_adds_no_fault(self, sheet: Sheet) -> None:
        held = track(sheet, ("1.1", "1.2"))
        document = answered(sheet) | {HELD_KEY: {BILLS: dict(held.states)}}
        answer = check_answer(sheet, document, fixable=False)
        windows = plan_windows(sheet, answer.held)
        states = read_window(windows, window_answer(windows, LEFT_THE_FRAME))

        kept = with_window(answer, windows, states)

        assert kept.entries == answer.entries
        assert [state for _, state in kept.held_window] == LEFT_THE_FRAME
