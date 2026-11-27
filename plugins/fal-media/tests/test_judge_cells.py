"""Where in a take a fault is said to be: the cells an entry names, and the first-frame flag."""

from __future__ import annotations

import pytest
from fal_judge_docs import a_clip_request, still
from fal_motion_docs import clip_showing, framed_clip, motion, scan_of, sheet_for, start_and_end
from falkit.judge_cells import Placed, read_placed
from falkit.judge_sheet import Sheet, SheetQuestion

ACTION = motion(action="she turns to the door")


def asked(sheet: Sheet, key: str) -> SheetQuestion:
    [found] = [question for question in sheet.questions if question.key == key]
    return found


def place(
    sheet: Sheet, key: str, raw: dict[str, object], result: str = "fail"
) -> tuple[Placed, list[str]]:
    return read_placed(sheet, asked(sheet, key), raw, result)


@pytest.fixture
def take() -> Sheet:
    return sheet_for(clip_showing(motion=ACTION), scan=scan_of(48))


@pytest.fixture
def sent_a_first_frame() -> Sheet:
    plates = start_and_end()
    request = framed_clip("from", "to", motion=ACTION)
    return sheet_for(*plates, request, scan=scan_of(48))


@pytest.fixture
def picture() -> Sheet:
    return sheet_for(still("scene"))


class TestWhichSecondsACellLiesAt:
    def test_one_cell_is_one_moment(self, take: Sheet) -> None:
        placed, problems = place(take, "action", {"cells": ["1.5"]})

        assert problems == []
        assert (placed.cells, placed.from_s, placed.to_s) == (("1.5",), 1.0, None)

    def test_several_cells_span_from_the_first_moment_to_the_last(self, take: Sheet) -> None:
        placed, _ = place(take, "action", {"cells": ["1.8", "1.2", "1.5"]})

        assert (placed.from_s, placed.to_s) == (0.25, 1.75)

    def test_a_cell_named_twice_counts_once(self, take: Sheet) -> None:
        placed, _ = place(take, "action", {"cells": ["1.3", "1.3"]})

        assert (placed.cells, placed.to_s) == (("1.3",), None)

    def test_the_large_last_frame_lies_at_the_end_of_the_take(self, take: Sheet) -> None:
        placed, problems = place(take, "action", {"cells": ["L"]})

        assert problems == []
        assert placed.from_s == pytest.approx(47 / 24)

    def test_a_span_may_run_from_a_cell_to_the_last_frame(self, take: Sheet) -> None:
        placed, _ = place(take, "action", {"cells": ["1.6", "L"]})

        assert placed.from_s == 1.25
        assert placed.to_s == pytest.approx(47 / 24)


class TestWhatIsWrongWithCells:
    @pytest.mark.parametrize("value", ["1.5", [], [5], [None], ["1.5", 2], {"1.5": 1}, 7])
    def test_cells_that_are_not_a_list_of_texts_say_what_to_write(
        self, take: Sheet, value: object
    ) -> None:
        _, problems = place(take, "action", {"cells": value})

        [problem] = problems
        assert problem.startswith("Q")
        assert 'a non-empty list of texts like "2.5"' in problem

    def test_a_cell_the_sheet_has_not_is_named_with_the_range_it_has(self, take: Sheet) -> None:
        _, problems = place(take, "action", {"cells": ["1.2", "3.1", "1.40"]})

        [problem] = problems
        assert "'3.1', '1.40'" in problem
        assert "not a cell of this sheet" in problem
        assert "pictures 1 to 1" in problem
        assert "or L for the large last frame" in problem

    def test_a_question_about_movement_that_fails_without_cells_is_no_fault_of_the_reading(
        self, take: Sheet
    ) -> None:
        placed, problems = place(take, "action", {})

        assert (placed, problems) == (Placed(), [])

    def test_a_question_about_movement_that_passes_need_name_none(self, take: Sheet) -> None:
        placed, problems = place(take, "action", {}, "pass")

        assert problems == []
        assert placed == Placed()

    def test_an_unverified_question_about_movement_need_name_none_either(self, take: Sheet) -> None:
        _, problems = place(take, "action", {}, "unverified")

        assert problems == []

    def test_a_question_that_is_not_about_movement_may_fail_without_cells(
        self, take: Sheet
    ) -> None:
        placed, problems = place(take, "anatomy", {})

        assert problems == []
        assert placed.cells == ()

    def test_a_question_that_is_not_about_movement_may_name_cells_too(self, take: Sheet) -> None:
        placed, problems = place(take, "anatomy", {"cells": ["1.4"]})

        assert problems == []
        assert placed.from_s == 0.75

    def test_a_picture_has_no_cells_to_name(self, picture: Sheet) -> None:
        _, problems = place(picture, "anatomy", {"cells": ["1.1"]})

        [problem] = problems
        assert "only the sheet of a take has them" in problem


class TestTheFirstFrameFlag:
    def test_a_failed_question_may_say_that_the_first_frame_shows_the_fault(
        self, sent_a_first_frame: Sheet
    ) -> None:
        placed, problems = place(
            sent_a_first_frame, "action", {"cells": ["1.2"], "in_first_frame": True}
        )

        assert problems == []
        assert placed.in_first_frame is True

    def test_it_is_false_when_left_out_or_said_false(self, sent_a_first_frame: Sheet) -> None:
        left_out, _ = place(sent_a_first_frame, "action", {"cells": ["1.2"]})
        said, problems = place(
            sent_a_first_frame, "action", {"cells": ["1.2"], "in_first_frame": False}
        )

        assert left_out.in_first_frame is said.in_first_frame is False
        assert problems == []

    def test_false_is_harmless_where_no_first_frame_was_sent(self, take: Sheet) -> None:
        placed, problems = place(take, "action", {"cells": ["1.2"], "in_first_frame": False})

        assert problems == []
        assert placed.in_first_frame is False

    @pytest.mark.parametrize("flag", ["yes", 1, 0, [], {}])
    def test_it_must_be_true_or_false(self, sent_a_first_frame: Sheet, flag: object) -> None:
        _, problems = place(
            sent_a_first_frame, "action", {"cells": ["1.2"], "in_first_frame": flag}
        )

        [problem] = problems
        assert "in_first_frame must be true or false" in problem

    @pytest.mark.parametrize("result", ["pass", "unverified"])
    def test_it_goes_only_with_a_failed_question(
        self, sent_a_first_frame: Sheet, result: str
    ) -> None:
        _, problems = place(sent_a_first_frame, "action", {"in_first_frame": True}, result)

        [problem] = problems
        assert f"goes only with a failed question; this one is {result}" in problem

    def test_it_needs_a_first_frame_that_was_sent(self, take: Sheet) -> None:
        _, problems = place(take, "action", {"cells": ["1.2"], "in_first_frame": True})

        [problem] = problems
        assert "no first frame was sent with this take" in problem
        assert "write false or leave it out" in problem

    def test_a_picture_has_no_first_frame(self, picture: Sheet) -> None:
        _, problems = place(picture, "anatomy", {"in_first_frame": True})

        [problem] = problems
        assert "a picture has no first frame" in problem

    def test_every_fault_of_one_entry_is_told_together(self, take: Sheet) -> None:
        _, problems = place(take, "action", {"cells": ["9.9"], "in_first_frame": "yes"})

        assert len(problems) == 2


def test_a_take_asked_nothing_about_movement_has_still_cells_to_cite() -> None:
    sheet = sheet_for(a_clip_request("shot"), scan=scan_of(48))

    placed, problems = place(sheet, "morphing", {"cells": ["1.2", "1.6"]})

    assert problems == []
    assert (placed.from_s, placed.to_s) == (0.25, 1.25)
