"""The prior of a take: asked before the questions, checked in the answer, kept in the record."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from fal_judge_docs import everything_passes, still
from fal_motion_docs import clip_showing, motion, scan_of, sheet_for
from fal_plan_docs import Json
from falkit.judge_answer import check_answer
from falkit.judge_decision import Verdict
from falkit.judge_files import JudgedFile
from falkit.judge_prior import (
    PRIOR_FIELDS,
    FixedSize,
    FixedSizesError,
    Prior,
    load_fixed_sizes,
    prior_document,
    prior_lines,
    prior_notes,
    read_fixed_sizes,
    read_prior,
    shipped_fixed_sizes,
)
from falkit.judge_record import document_of
from falkit.judge_render import SheetView, sheet_document, sheet_text
from falkit.judge_sheet import Sheet
from falkit.ledger_cli_write import Refusal
from falkit.media_kinds import PICTURE, VIDEO

PLANNED = motion(
    start_state="the cup at the edge of the table",
    action="the cup tips over the edge and falls",
    end_state="the cup on the floor",
)
WRITTEN: Json = {
    "law": "the cup falls under its weight once it leaves the table",
    "sequence": ["her hand meets the cup", "the cup slides off the edge", "it lands and stops"],
    "failures": ["the cup moves before the hand meets it", "the cup floats"],
    "architecture": ["the table behind her, 0.75 m high, at her depth"],
}
SIZE: Json = {
    "name": "guard railing",
    "size": "its top 1.07 m above the floor it guards",
    "quote": "42 inches (107 cm)",
    "source": "a standard",
    "url": "https://example.org/railing",
    "fetched_on": "2026-11-04",
}


@pytest.fixture
def take() -> Sheet:
    return sheet_for(clip_showing(motion=PLANNED), scan=scan_of(48))


@pytest.fixture
def struck() -> Sheet:
    """A take whose action is a touch with an effect, so its sheet asks for the contact frame."""
    return sheet_for(
        clip_showing(motion=motion(action="she kicks the door open")), scan=scan_of(48)
    )


@pytest.fixture
def picture() -> Sheet:
    return sheet_for(still("scene"))


def view_of(sheet: Sheet) -> SheetView:
    kind = PICTURE if sheet.layout is None else VIDEO
    judged = JudgedFile(Path("/film/media/shot-t1.mp4"), "ab" * 32, kind, None, None)  # type: ignore[arg-type]
    return SheetView("demo", sheet.step, judged, sheet, "she knocks the cup over", ())


def problems_of(sheet: Sheet, raw: object) -> list[str]:
    return read_prior(sheet, raw)[1]


def sizes_file(*rows: Json, **changes: object) -> Json:
    return {
        "schema_version": 1,
        "decided_on": "2026-11-04",
        "what": "sizes",
        "sizes": list(rows),
    } | changes


class TestTheBlock:
    def test_a_take_is_asked_it_before_the_questions(self, take: Sheet) -> None:
        text = sheet_text(view_of(take))

        block = text.index("\nprior: before the questions, write what the take must show")
        assert text.index("prompt: ") < block < text.index("\nquestions:")
        assert '\n  for example "prior": {"law": ' in text

    def test_it_names_the_motion_the_plan_gives(self, take: Sheet) -> None:
        assert prior_lines(take)[1] == (
            "  the plan's motion: start: the cup at the edge of the table; "
            "action: the cup tips over the edge and falls; end: the cup on the floor"
        )

    def test_a_plan_with_no_motion_leaves_the_prompt_to_work_from(self) -> None:
        sheet = sheet_for(clip_showing(), scan=scan_of(48))

        assert prior_lines(sheet)[1] == (
            "  the plan gives no motion for the take: work from the prompt alone"
        )

    def test_a_picture_is_not_asked_it(self, picture: Sheet) -> None:
        assert "prior:" not in sheet_text(view_of(picture))
        assert sheet_document(view_of(picture))["prior"] is None

    def test_the_document_names_the_key_its_fields_and_the_motion(self, take: Sheet) -> None:
        assert sheet_document(view_of(take))["prior"] == prior_document(take)
        assert prior_document(take) == {
            "key": "prior",
            "fields": ["law", "sequence", "failures", "architecture"],
            "motion": {
                "start_state": "the cup at the edge of the table",
                "action": "the cup tips over the edge and falls",
                "end_state": "the cup on the floor",
            },
            "fixed_sizes": [size.as_document() for size in shipped_fixed_sizes()],
        }


class TestReadingIt:
    def test_what_the_judge_wrote_is_read_without_its_margins(self, take: Sheet) -> None:
        found, problems = read_prior(take, WRITTEN | {"law": "  the cup falls  "})

        assert problems == []
        assert found == Prior(
            "the cup falls",
            ("her hand meets the cup", "the cup slides off the edge", "it lands and stops"),
            ("the cup moves before the hand meets it", "the cup floats"),
            ("the table behind her, 0.75 m high, at her depth",),
        )

    def test_a_take_with_no_fixed_part_in_view_names_none(self, take: Sheet) -> None:
        found, problems = read_prior(take, WRITTEN | {"architecture": []})

        assert (problems, found and found.architecture) == ([], ())

    @pytest.mark.parametrize(
        ("change", "problem"),
        [
            ({"law": " "}, "prior.law is needed: one sentence"),
            ({"law": ["falls"]}, "prior.law is needed: one sentence"),
            ({"sequence": []}, "prior.sequence is needed: a list of the steps"),
            ({"sequence": "it falls"}, "prior.sequence is needed: a list of the steps"),
            ({"sequence": ["it falls", ""]}, "prior.sequence is needed: a list of the steps"),
            ({"failures": []}, "prior.failures is needed: a list of the faults"),
            ({"failures": [3]}, "prior.failures is needed: a list of the faults"),
            ({"architecture": "a railing"}, "prior.architecture is needed: a list of the fixed"),
            ({"architecture": [" "]}, "prior.architecture is needed: a list of the fixed"),
        ],
        ids=[
            "blank law",
            "law not a text",
            "no step",
            "steps not a list",
            "a blank step",
            "no failure",
            "a failure not a text",
            "architecture not a list",
            "a blank part",
        ],
    )
    def test_one_that_is_wrong_says_how(self, take: Sheet, change: Json, problem: str) -> None:
        [found] = problems_of(take, WRITTEN | change)

        assert found.startswith(problem)

    def test_a_field_nobody_reads_is_ignored_with_a_note(self, take: Sheet) -> None:
        raw = WRITTEN | {"contact": "frame 12"}

        found, problems = read_prior(take, raw)

        assert (problems, found and found.contact) == ([], None)
        assert prior_notes(take, raw) == ["prior has fields nobody reads, ignored: contact"]

    def test_a_complete_prior_has_no_note(self, take: Sheet) -> None:
        assert prior_notes(take, WRITTEN) == []

    def test_a_missing_field_is_named_with_the_others(self, take: Sheet) -> None:
        problems = problems_of(take, {"law": WRITTEN["law"]})

        assert [each.split(" is needed")[0] for each in problems] == [
            "prior.sequence",
            "prior.failures",
            "prior.architecture",
        ]

    def test_one_that_is_no_object_names_its_fields(self, take: Sheet) -> None:
        assert problems_of(take, "the cup falls") == [
            f"prior must be an object with {', '.join(PRIOR_FIELDS)}, got 'the cup falls'"
        ]

    def test_a_picture_has_none(self, picture: Sheet) -> None:
        assert problems_of(picture, WRITTEN) == [
            "prior is for a take: a picture has none, leave it out"
        ]


class TestTheFixedArchitecture:
    def test_the_block_lists_each_usual_size_with_its_standard(self, take: Sheet) -> None:
        lines = prior_lines(take)

        start = lines.index(next(line for line in lines if line.startswith("  architecture: ")))
        assert lines[start + 1] == (
            "    guard railing: its top 1.07 m above the floor it guards, within 0.08 m "
            "(OSHA 29 CFR 1910.29(b)(1))"
        )
        assert len(lines[start + 1 :]) == len(shipped_fixed_sizes()) + 2

    def test_each_shipped_size_was_read_at_an_address_on_a_day(self) -> None:
        sizes = shipped_fixed_sizes()

        assert {size.url.startswith("https://www.") for size in sizes} == {True}
        assert {size.fetched_on.isoformat() for size in sizes} == {"2026-11-04"}

    def test_a_row_is_read_with_its_source(self) -> None:
        assert read_fixed_sizes(sizes_file(SIZE)) == (
            FixedSize(
                "guard railing",
                "its top 1.07 m above the floor it guards",
                "a standard",
                "https://example.org/railing",
                date(2026, 11, 4),
            ),
        )

    @pytest.mark.parametrize(
        ("document", "problem"),
        [
            (sizes_file(), "sizes: must be a list of sizes"),
            (sizes_file(SIZE, schema_version=2), "schema_version: must be 1, got 2"),
            (sizes_file(SIZE | {"url": "example.org"}), "sizes[0]/url: must be an https"),
            (sizes_file(SIZE | {"fetched_on": "today"}), "sizes[0]/fetched_on: must be a date"),
            (sizes_file(SIZE | {"quote": ""}), "sizes[0]/quote: must be a non-empty text"),
            (sizes_file({k: v for k, v in SIZE.items() if k != "source"}), "lacks source"),
        ],
        ids=["no size", "another version", "no address", "no day", "no quote", "no source"],
    )
    def test_a_bad_file_is_refused_with_the_place(self, document: Json, problem: str) -> None:
        with pytest.raises(FixedSizesError) as caught:
            read_fixed_sizes(document)

        assert problem in str(caught.value)

    def test_a_file_that_is_missing_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(FixedSizesError):
            load_fixed_sizes(tmp_path / "fixed_sizes.json")


class TestTheContactFrame:
    def test_a_sheet_that_asks_about_a_touch_asks_the_prior_for_its_frame(
        self, struck: Sheet
    ) -> None:
        lines = prior_lines(struck)

        assert (
            "  contact: the frame where what strikes, pushes or throws first touches"
            in "\n".join(lines)
        )
        assert lines[-1].endswith('"contact": "I1.2"}')
        assert prior_document(struck)["fields"] == [  # type: ignore[index]
            "law",
            "sequence",
            "failures",
            "architecture",
            "contact",
        ]

    def test_a_sheet_with_no_touch_does_not(self, take: Sheet) -> None:
        assert not [line for line in prior_lines(take) if line.startswith("  contact:")]

    def test_the_frame_is_kept_with_the_rest(self, struck: Sheet) -> None:
        found, problems = read_prior(struck, WRITTEN | {"contact": "I1.2"})

        assert problems == []
        assert found is not None
        assert found.as_document() == WRITTEN | {"contact": "I1.2"}

    @pytest.mark.parametrize(
        "raw",
        [WRITTEN, WRITTEN | {"contact": " "}, WRITTEN | {"contact": 12}],
        ids=["left out", "blank", "not a text"],
    )
    def test_a_prior_without_it_is_read_with_no_contact_and_a_note(
        self, struck: Sheet, raw: Json
    ) -> None:
        found, problems = read_prior(struck, raw)

        assert (problems, found and found.contact) == ([], None)
        assert prior_notes(struck, raw) == [
            "prior.contact is left out, read as no frame where the touch is first seen"
        ]


class TestTheAnswerAndTheRecord:
    def test_a_prior_with_a_stray_or_missing_optional_field_is_filed_with_notes(
        self, struck: Sheet
    ) -> None:
        document = everything_passes(struck) | {"prior": WRITTEN | {"mood": "calm"}}

        answer = check_answer(struck, document, fixable=False)

        assert answer.prior is not None
        assert answer.prior.contact is None
        assert "prior has fields nobody reads, ignored: mood" in answer.notes

    def test_the_answer_keeps_it(self, take: Sheet) -> None:
        answer = check_answer(take, everything_passes(take) | {"prior": WRITTEN}, fixable=False)

        assert answer.prior is not None
        assert answer.prior.as_document() == WRITTEN

    def test_an_answer_without_it_is_checked_as_before(self, take: Sheet) -> None:
        assert check_answer(take, everything_passes(take), fixable=False).prior is None

    def test_its_faults_refuse_the_answer_with_the_others(self, take: Sheet) -> None:
        document = everything_passes(take) | {"prior": {"law": "x"}, "summary": " "}

        with pytest.raises(Refusal) as caught:
            check_answer(take, document, fixable=False)

        assert "prior.sequence is needed" in str(caught.value)
        assert "summary is needed" in str(caught.value)

    def test_the_record_keeps_it_as_written(self, take: Sheet) -> None:
        answer = check_answer(take, everything_passes(take) | {"prior": WRITTEN}, fixable=False)

        record = document_of(answer, view_of(take).judged, Verdict("pass", "all passed"))

        assert record["prior"] == WRITTEN

    def test_a_record_of_an_answer_without_it_has_none(self, take: Sheet) -> None:
        answer = check_answer(take, everything_passes(take), fixable=False)

        assert "prior" not in document_of(answer, view_of(take).judged, Verdict("pass", "ok"))
