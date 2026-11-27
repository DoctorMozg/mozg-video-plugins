"""The answer to the sheet of a take: cells, seconds, the first frame, the scan's findings."""

from __future__ import annotations

import pytest
from fal_judge_docs import SUMMARY, answered, everything_passes, failed, id_of, still
from fal_motion_docs import (
    clip_showing,
    event,
    framed_clip,
    motion,
    scan_of,
    sheet_for,
    start_and_end,
)
from fal_plan_docs import Json
from falkit.judge_answer import Answer, check_answer
from falkit.judge_sheet import Sheet
from falkit.ledger_cli_write import Refusal

PLANNED = motion(action="she turns to the door", end_state="facing the door")


def seen(cells: list[str], **more: object) -> Json:
    """A failed entry that names its cells."""
    return failed("a second person stands at the door") | {"cells": cells} | more


def check(sheet: Sheet, document: Json) -> Answer:
    return check_answer(sheet, document, fixable=False)


def refused(sheet: Sheet, document: Json) -> str:
    with pytest.raises(Refusal) as caught:
        check(sheet, document)
    return str(caught.value)


@pytest.fixture
def take() -> Sheet:
    return sheet_for(clip_showing(motion=PLANNED), scan=scan_of(48))


@pytest.fixture
def frozen() -> Sheet:
    return sheet_for(clip_showing(motion=PLANNED), scan=scan_of(60, event("freeze", 40, 50)))


@pytest.fixture
def sent() -> Sheet:
    return sheet_for(*start_and_end(), framed_clip("from", "to", motion=PLANNED), scan=scan_of(48))


class TestACellsAnswer:
    def test_the_cells_the_judge_names_are_kept_with_their_seconds(self, take: Sheet) -> None:
        answer = check(take, answered(take, person_pops=seen(["1.3", "1.6"])))

        [fault] = answer.acting
        assert fault.cells == ("1.3", "1.6")
        assert (fault.from_s, fault.to_s) == (0.5, 1.25)

    def test_one_cell_is_one_moment_with_no_end(self, take: Sheet) -> None:
        [fault] = check(take, answered(take, person_pops=seen(["1.3"]))).acting

        assert (fault.from_s, fault.to_s) == (0.5, None)

    def test_the_brief_of_a_fault_says_where_in_the_take_it_lies(self, take: Sheet) -> None:
        [fault] = check(take, answered(take, person_pops=seen(["1.3", "1.6"]))).acting

        assert fault.brief() == (
            "Q7 person_pops: a second person stands at the door; at 0.50 s to 1.25 s"
        )

    def test_the_document_keeps_the_cells_and_the_seconds(self, take: Sheet) -> None:
        answer = check(take, answered(take, person_pops=seen(["1.3", "1.6"])))

        entry = answer.as_document()[id_of(take, "person_pops")]
        assert entry == {
            "result": "fail",
            "severity": "critical",
            "evidence": "a second person stands at the door",
            "cells": ["1.3", "1.6"],
            "from_s": 0.5,
            "to_s": 1.25,
        }

    def test_a_pass_may_name_cells_too(self, take: Sheet) -> None:
        document = answered(take, person_pops={"result": "pass", "cells": ["1.2"]})

        assert check(take, document).acting == ()

    def test_a_pass_needs_no_cells(self, take: Sheet) -> None:
        assert check(take, everything_passes(take)).acting == ()


class TestACellsAnswerThatIsRefused:
    def test_a_fail_about_movement_without_cells_is_kept_without_its_seconds_and_noted(
        self, take: Sheet
    ) -> None:
        answer = check(take, answered(take, person_pops=failed("a second person")))

        [fault] = answer.acting
        assert (fault.cells, fault.from_s, fault.to_s) == ((), None, None)
        [note] = answer.notes
        assert "Q7 fails a question about movement but names no cells" in note
        assert '["2.5", "2.9"]' in note

    def test_a_cell_that_is_not_on_the_sheet_is_named(self, take: Sheet) -> None:
        message = refused(take, answered(take, person_pops=seen(["4.2"])))

        assert "'4.2'" in message
        assert "not a cell of this sheet" in message

    def test_the_seconds_are_not_for_the_judge_to_write_and_are_ignored_with_a_note(
        self, take: Sheet
    ) -> None:
        answer = check(take, answered(take, person_pops=seen(["1.2"], from_s=9.0)))

        [fault] = answer.acting
        assert fault.from_s == 0.25
        assert answer.notes == ("Q7 has fields nobody reads, ignored: from_s",)

    def test_a_picture_is_refused_cells(self) -> None:
        sheet = sheet_for(still("scene"))
        document = answered(sheet, anatomy=failed("six fingers") | {"cells": ["1.1"]})

        with pytest.raises(Refusal, match="only the sheet of a take has them"):
            check_answer(sheet, document, fixable=True)

    def test_every_fault_is_named_together(self, take: Sheet) -> None:
        document = answered(
            take,
            person_pops=failed("a second person"),
            people_count=seen(["9.9"]),
            limbs_merge=seen(["1.2"], in_first_frame="yes"),
        )

        message = refused(take, document)

        assert "'9.9'" in message
        assert "in_first_frame must be true or false" in message


class TestTheFirstFrame:
    def test_a_fault_the_first_frame_shows_too_is_remembered(self, sent: Sheet) -> None:
        answer = check(sent, answered(sent, action=seen(["1.2"], in_first_frame=True)))

        [fault] = answer.acting
        assert fault.in_first_frame
        assert "the first frame it was sent shows it too" in fault.brief()
        assert answer.as_document()[id_of(sent, "action")]["in_first_frame"] is True  # type: ignore[index]

    def test_false_leaves_no_trace_in_the_document(self, sent: Sheet) -> None:
        answer = check(sent, answered(sent, action=seen(["1.2"], in_first_frame=False)))

        assert "in_first_frame" not in answer.as_document()[id_of(sent, "action")]  # type: ignore[operator]

    def test_it_is_refused_where_no_first_frame_was_sent(self, take: Sheet) -> None:
        message = refused(take, answered(take, action=seen(["1.2"], in_first_frame=True)))

        assert "no first frame was sent with this take" in message


class TestWhatTheScanFoundByItself:
    def test_a_freeze_is_a_major_fault_the_judge_cannot_clear(self, frozen: Sheet) -> None:
        answer = check(frozen, everything_passes(frozen))

        [fault] = answer.acting
        assert (fault.question.id, fault.question.key, fault.severity) == ("S1", "freeze", "major")
        assert fault.result == "fail"

    def test_the_fault_carries_the_seconds_of_the_event(self, frozen: Sheet) -> None:
        [fault] = check(frozen, everything_passes(frozen)).acting

        assert (fault.from_s, fault.to_s) == pytest.approx((39 / 24, 49 / 24))
        assert fault.cells == ()

    def test_it_is_told_in_the_words_of_the_scan(self, frozen: Sheet) -> None:
        [fault] = check(frozen, everything_passes(frozen)).acting

        assert fault.evidence is not None
        assert fault.evidence.startswith("freeze: the same picture over frames 40 to 50")

    def test_it_brings_its_tag_into_the_answer(self, frozen: Sheet) -> None:
        assert check(frozen, everything_passes(frozen)).tags() == ("artefact",)

    def test_it_stands_after_the_asked_questions_in_the_document(self, frozen: Sheet) -> None:
        document = check(frozen, everything_passes(frozen)).as_document()

        assert list(document)[-1] == "S1"
        assert document["S1"]["result"] == "fail"  # type: ignore[index]

    def test_an_answer_to_it_is_refused_because_it_takes_none(self, frozen: Sheet) -> None:
        document = everything_passes(frozen)
        document["answers"]["S1"] = {"result": "pass"}  # type: ignore[index]

        assert "S1 was found by a measure, and takes no answer" in refused(frozen, document)

    def test_a_calm_take_has_no_such_fault(self, take: Sheet) -> None:
        entries = check(take, everything_passes(take)).entries

        assert all(entry.question.id.startswith("Q") for entry in entries)

    def test_a_bad_start_has_a_key_of_its_own(self) -> None:
        sheet = sheet_for(clip_showing(motion=PLANNED), scan=scan_of(60, event("bad_start", 1, 8)))

        [fault] = check(sheet, everything_passes(sheet)).acting

        assert fault.question.key == "bad_start"
        assert fault.severity == "major"


class TestTheSheetCodeBindsTheCells:
    def test_an_answer_for_a_take_of_another_length_is_refused(self, take: Sheet) -> None:
        longer = sheet_for(clip_showing(motion=PLANNED), scan=scan_of(72))
        document = answered(take, person_pops=seen(["1.3"])) | {"sheet": take.fingerprint}

        assert f"is for sheet '{take.fingerprint}'" in refused(longer, document)

    def test_an_answer_written_before_a_cut_was_found_is_refused(self, take: Sheet) -> None:
        cut = sheet_for(clip_showing(motion=PLANNED), scan=scan_of(48, event("cut", 20, 21)))

        assert "ask for the sheet again" in refused(
            cut, {"sheet": take.fingerprint, "answers": {}, "summary": SUMMARY}
        )


class TestTheEndState:
    def test_it_is_kept_on_the_answer_placed_at_the_last_frame(self, take: Sheet) -> None:
        document = everything_passes(take) | {"observed": {"L": {"light": "low sun"}}}

        [found] = check(take, document).observed

        assert (found.ref, found.source, found.seen.light) == ("L", "last_frame", "low sun")

    def test_an_answer_without_it_is_checked_as_before(self, take: Sheet) -> None:
        assert check(take, everything_passes(take)).observed == ()

    def test_its_faults_are_named_with_those_of_the_questions(self, take: Sheet) -> None:
        document = answered(take, person_pops=failed("someone")) | {"observed": {"E1": {}}}

        problem = refused(take, document)

        assert "observed names 'E1', which is no frame of the end-state block (L)" in problem
        assert "observed has no entry for L" in problem

    def test_a_picture_is_refused_it(self) -> None:
        sheet = sheet_for(still("scene"))
        document = everything_passes(sheet) | {"observed": {"L": {"light": "day"}}}

        with pytest.raises(Refusal, match="a picture has none: leave it out"):
            check_answer(sheet, document, fixable=True)
