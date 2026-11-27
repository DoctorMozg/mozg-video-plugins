"""Held props of a take: the block that asks where each one is, and the track read from it."""

from __future__ import annotations

import pytest
from fal_judge_docs import answered, person, still
from fal_judge_docs import sheet_of as picture_sheet
from fal_motion_docs import clip_showing, scan_of, sheet_for
from fal_plan_docs import Json
from falkit.judge_answer import check_answer
from falkit.judge_held import (
    HELD_KEY,
    HeldTrack,
    held_document,
    held_lines,
    read_held,
    tracked_refs,
)
from falkit.judge_sheet import Sheet
from falkit.ledger_cli_write import Refusal

BILLS = "stack of banknotes"


def take(*props: Json) -> Sheet:
    """A take of 2 s at 24 fps that shows Ella with the props given."""
    return sheet_for(
        clip_showing("shot", people=[person("Ella")], props=list(props)), scan=scan_of(48)
    )


def held(name: str = BILLS) -> Json:
    return {"name": name, "held_by": "Ella"}


def refs_of(sheet: Sheet) -> tuple[str, ...]:
    assert sheet.layout is not None
    return tracked_refs(sheet.layout)


def every_cell(sheet: Sheet, state: str = "held", **changed: str) -> dict[str, str]:
    """A state for every cell asked, with some cells, written as `c1_3` for 1.3 or `L`, changed."""
    found = dict.fromkeys(refs_of(sheet), state)
    for key, value in changed.items():
        found[key if key == "L" else key[1:].replace("_", ".")] = value
    return found


def problems_of(sheet: Sheet, raw: object) -> list[str]:
    return read_held(sheet, raw)[1]


class TestTheBlock:
    def test_a_take_with_a_held_prop_asks_every_cell_and_the_last_frame(self) -> None:
        sheet = take(held(), {"name": "chandelier"})

        lines = held_lines(sheet)

        refs = refs_of(sheet)
        assert refs[0] == "1.1"
        assert refs[-1] == "L"
        assert lines[1] == f"  {BILLS}, held by Ella"
        assert f"({refs[0]} to {refs[-2]}) and L" in lines[2]
        assert [line.split(":")[0].strip() for line in lines[3:7]] == [
            "held",
            "empty",
            "let_go",
            "unseen",
        ]
        assert held_document(sheet) == {
            "key": HELD_KEY,
            "props": [{"name": BILLS, "held_by": "Ella"}],
            "cells": list(refs),
            "states": ["held", "empty", "let_go", "unseen"],
        }

    @pytest.mark.parametrize(
        "sheet",
        [
            pytest.param(lambda: take({"name": "chandelier"}), id="a take with no held prop"),
            pytest.param(
                lambda: picture_sheet(still(shows={"people": [person("Ella")], "props": [held()]})),
                id="a still, which has no cells",
            ),
        ],
    )
    def test_a_sheet_without_a_held_prop_in_a_take_asks_nothing(self, sheet: object) -> None:
        built: Sheet = sheet()  # type: ignore[operator]

        assert held_lines(built) == []
        assert held_document(built) is None


class TestReadingTheTrack:
    def test_a_full_track_is_read_in_the_order_of_the_take(self) -> None:
        sheet = take(held())
        raw = every_cell(sheet, c1_3="unseen", c1_4="empty", L="unseen")

        tracks, problems = read_held(sheet, {BILLS: raw})

        assert problems == []
        assert tracks == (HeldTrack(BILLS, "Ella", tuple(raw.items())),)  # type: ignore[arg-type]
        assert tracks[0].as_document() == {"prop": BILLS, "held_by": "Ella", "cells": raw}

    def test_every_fault_of_a_track_is_named(self) -> None:
        sheet = take(held())
        raw = every_cell(sheet)
        del raw["1.2"]
        raw["9.9"] = "held"
        raw["1.3"] = "dropped"

        assert problems_of(sheet, {BILLS: raw, "hat": {}}) == [
            f"{HELD_KEY} names hat; the held props are {BILLS}",
            f"{HELD_KEY} {BILLS} names 9.9, which the block does not ask",
            f"{HELD_KEY} {BILLS} has no state for 1.2",
            f"{HELD_KEY} {BILLS} 1.3 must be one of held, empty, let_go, unseen, got 'dropped'",
        ]

    @pytest.mark.parametrize(
        ("raw", "wanted"),
        [
            pytest.param({}, f"{HELD_KEY} has no entry for {BILLS}", id="a held prop left out"),
            pytest.param([], f"{HELD_KEY} must be an object with one entry", id="a list"),
            pytest.param(
                {BILLS: "held"}, f"{HELD_KEY} {BILLS} must be an object of places", id="a word"
            ),
        ],
    )
    def test_a_track_of_the_wrong_shape_is_refused(self, raw: object, wanted: str) -> None:
        [problem] = problems_of(take(held()), raw)

        assert problem.startswith(wanted)

    def test_a_long_list_of_missing_cells_is_cut_short(self) -> None:
        sheet = take(held())

        [problem] = problems_of(sheet, {BILLS: {"L": "unseen"}})

        assert problem.endswith(f"and {len(refs_of(sheet)) - 7} more")


class TestTheTrackInAnAnswer:
    def test_the_answer_keeps_the_track(self) -> None:
        sheet = take(held())
        document = answered(sheet) | {HELD_KEY: {BILLS: every_cell(sheet)}}

        answer = check_answer(sheet, document, fixable=False)

        assert [track.prop for track in answer.held] == [BILLS]

    def test_an_answer_without_the_track_the_sheet_asks_is_refused(self) -> None:
        with pytest.raises(Refusal, match=f"{HELD_KEY} is needed: the plan says {BILLS} is held"):
            check_answer(take(held()), answered(take(held())), fixable=False)

    def test_a_track_on_a_sheet_that_asks_none_is_refused(self) -> None:
        sheet = take({"name": "chandelier"})

        with pytest.raises(Refusal, match="this sheet has none"):
            check_answer(sheet, answered(sheet) | {HELD_KEY: {}}, fixable=False)
