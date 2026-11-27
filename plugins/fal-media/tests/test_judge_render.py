"""The sheet as the judge reads it, as text and as JSON."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from fal_judge_docs import a_clip_request, person, prop, sheet_of, shows, still
from fal_motion_docs import event, framed_clip, motion, scan_of, sheet_for, start_and_end
from falkit.judge_answer import ENTRY_KEYS
from falkit.judge_contact import ContactSheets
from falkit.judge_files import JudgedFile, ReferenceFile
from falkit.judge_layout import plan_layout
from falkit.judge_motion import TakeFacts
from falkit.judge_render import (
    ANSWER_EXAMPLE,
    ANSWER_RULES,
    FIRST_FRAME_RULE,
    NO_FIRST_FRAME_RULE,
    NOT_JUDGED,
    TAKE_ANSWER_EXAMPLE,
    TAKE_ANSWER_RULES,
    SheetView,
    answer_rules,
    question_document,
    sheet_document,
    sheet_notes,
    sheet_text,
)
from falkit.judge_scale import CRITICAL_OFF, MAJOR_OFF
from falkit.judge_sheet import Sheet
from falkit.media_kinds import PICTURE, VIDEO
from falkit.report_json import to_json

SHOWS = shows(people=[person(height_cm=160)], props=[prop("shard", 60)])


def view_of(
    sheet: Sheet,
    kind: str = PICTURE,
    prompt: str | None = "Mara on the pier",
    references: tuple[ReferenceFile, ...] = (),
    contact: ContactSheets | None = None,
) -> SheetView:
    judged = JudgedFile(Path("/film/media/scene-t1.png"), "ab" * 32, kind, None, None)  # type: ignore[arg-type]
    return SheetView("demo", sheet.step, judged, sheet, prompt, references, contact)


def contact_of(sheet: Sheet) -> ContactSheets:
    """Where the pictures of a take's sheet would lie, with no file drawn."""
    layout = sheet.layout
    assert layout is not None
    folder = Path("/tmp/pictures")
    paths = tuple(folder / f"picture-{each.number:02d}.png" for each in layout.pictures)
    large = tuple(folder / f"large-{each.ref}.png" for each in layout.large)
    return ContactSheets(folder, layout, paths, folder / "last-frame-large.png", large)


def ending(sheet: Sheet, ends: dict[str, float]) -> Sheet:
    """The take's sheet laid out with windows that end at the seconds given, by joint."""
    take = sheet.take
    assert take is not None
    return replace(sheet, take=TakeFacts(take.scan, plan_layout(take.scan, ends)))


def text_of(sheet: Sheet) -> str:
    return sheet_text(view_of(sheet, VIDEO, contact=contact_of(sheet)))


@pytest.fixture
def take_sheet() -> Sheet:
    shown = shows(people=[person(height_cm=160)], motion=motion(action="she turns"))
    scan = scan_of(60, event("cut", 30, 31), event("freeze", 40, 50))
    return sheet_for(a_clip_request("shot", shows=shown), scan=scan)


@pytest.fixture
def picture_sheet() -> Sheet:
    return sheet_of(still("scene", shows=SHOWS))


@pytest.fixture
def large_sheet() -> Sheet:
    """A take with an impact onset at frame 20 and a window that ends at 1 s, on frame 25."""
    sheet = sheet_for(a_clip_request("shot"), scan=scan_of(60, event("impact", 20)))
    return ending(sheet, {"j1": 1.0})


class TestTheAnswerExample:
    def test_it_is_json_the_judge_can_copy(self) -> None:
        example = json.loads(ANSWER_EXAMPLE)

        assert set(example) == {"sheet", "answers", "summary"}
        assert example["answers"]["Q2"]["result"] == "fail"
        assert "fix" in example["answers"]["Q2"]
        assert "observed_ratio" in example["answers"]["Q3"]
        assert example["answers"]["Q4"]["result"] == "unverified"

    def test_the_rules_name_the_cases_the_checker_enforces(self) -> None:
        rules = " ".join(ANSWER_RULES)

        for word in ("evidence", "fix", "observed_ratio", "unverified"):
            assert word in rules

    def test_a_fix_is_asked_for_a_take_too_since_a_redraw_puts_it_in_the_prompt(self) -> None:
        take = json.loads(TAKE_ANSWER_EXAMPLE)

        assert "fix" in take["answers"]["Q2"]
        assert "on a still" not in " ".join(ANSWER_RULES)


class TestTheText:
    def test_a_picture_is_to_be_opened_and_has_no_frames(self, picture_sheet: Sheet) -> None:
        text = sheet_text(view_of(picture_sheet))

        assert "judge sheet: scene (picture), plan demo" in text
        assert f"sheet code: {picture_sheet.fingerprint}" in text
        assert "open the picture with Read" in text
        assert "frames of the take" not in text
        assert NOT_JUDGED not in text

    def test_a_take_lists_its_pictures_in_order_and_the_large_last_frame(
        self, take_sheet: Sheet
    ) -> None:
        text = sheet_text(view_of(take_sheet, VIDEO, contact=contact_of(take_sheet)))

        assert "judge sheet: shot (video take), plan demo" in text
        assert text.index("picture-01.png") < text.index("picture-02.png")
        assert (
            "large last frame, cited as L: frame 60, 2.46 s  /tmp/pictures/last-frame-large.png"
            in text
        )
        assert NOT_JUDGED in text

    def test_each_picture_says_what_it_is_and_which_frames_it_holds(
        self, take_sheet: Sheet
    ) -> None:
        text = sheet_text(view_of(take_sheet, VIDEO, contact=contact_of(take_sheet)))

        assert "Picture 1  contact sheet, 10 cells, frames 1 to 55 (0.00 s to 2.25 s)" in text
        assert (
            "Picture 2  window around the cut at frames 30 to 31 (1.21 s to 1.25 s), "
            "frames 25 to 36 (1.00 s to 1.46 s) at the take's own rate" in text
        )

    def test_the_legend_maps_every_cell_to_its_frame_and_second(self, take_sheet: Sheet) -> None:
        text = sheet_text(view_of(take_sheet, VIDEO, contact=contact_of(take_sheet)))

        assert "legend of the cells:" in text
        assert "  Picture 1, cell 5 (row 2, col 1): frame 25, 1.00 s" in text
        assert "  Picture 2, cell 12 (row 3, col 4): frame 36, 1.46 s" in text

    def test_the_scan_is_told_with_its_events(self, take_sheet: Sheet) -> None:
        text = sheet_text(view_of(take_sheet, VIDEO, contact=contact_of(take_sheet)))

        assert "scan of the take: 60 frames, 24.000 fps, 2.50 s" in text
        assert "  cut between frames 30 and 31" in text

    def test_a_freeze_is_told_and_takes_no_answer(self, take_sheet: Sheet) -> None:
        text = sheet_text(view_of(take_sheet, VIDEO, contact=contact_of(take_sheet)))

        assert "found by a measure, told here and not asked (they take no answer):" in text
        assert "  S1  [major]  freeze: freeze: the same picture over frames 40 to 50" in text
        assert "S1  [major]" not in text.split("questions:")[1]

    def test_a_calm_take_says_that_the_scan_found_nothing(self) -> None:
        sheet = sheet_for(a_clip_request("shot"), scan=scan_of(48))

        text = sheet_text(view_of(sheet, VIDEO, contact=contact_of(sheet)))

        assert "no event: no cut, flash, black frames, freeze or bad start" in text
        assert "told here and not asked" not in text

    def test_the_questions_about_movement_say_that_a_fail_names_cells(
        self, take_sheet: Sheet
    ) -> None:
        text = sheet_text(view_of(take_sheet, VIDEO, contact=contact_of(take_sheet)))

        assert "a fail names the cells where it shows (cells: picture.cell)" in text

    def test_a_question_that_wants_evidence_for_a_pass_says_so_on_its_own_lines(self) -> None:
        sheet = sheet_of(
            still("scene", shows=shows(people=[], place={"name": "roof", "spec": "x"}))
        )

        lines = sheet_text(view_of(sheet)).splitlines()

        wanted = "  evidence is wanted for a pass too: what was seen, and where"
        [asked] = [i for i, line in enumerate(lines) if line.endswith("  location")]
        assert lines[asked + 3] == wanted
        assert lines.count(wanted) == 1

    def test_a_take_is_given_the_answer_form_with_cells(self, take_sheet: Sheet) -> None:
        text = sheet_text(view_of(take_sheet, VIDEO, contact=contact_of(take_sheet)))

        assert TAKE_ANSWER_EXAMPLE in text
        assert ANSWER_EXAMPLE not in text
        for rule in answer_rules(take_sheet):
            assert rule in text

    def test_the_first_and_last_frame_the_take_was_sent_are_told(self) -> None:
        sheet = sheet_for(*start_and_end(), framed_clip("from", "to"), scan=scan_of(48))

        text = sheet_text(view_of(sheet, VIDEO, contact=contact_of(sheet)))

        assert "first frame the take was sent: R1" in text
        assert "last frame the take was sent: R2" in text

    def test_every_question_is_there_with_its_severity_and_what_to_look_for(
        self, picture_sheet: Sheet
    ) -> None:
        text = sheet_text(view_of(picture_sheet))

        for question in picture_sheet.questions:
            assert f"{question.id}  [" in text
            assert question.ask in text
            assert question.look_for in text

    def test_a_size_question_says_how_the_ratio_decides(self, picture_sheet: Sheet) -> None:
        text = sheet_text(view_of(picture_sheet))

        assert (
            f"decided from observed_ratio: {MAJOR_OFF:g} times off is major, "
            f"{CRITICAL_OFF:g} times off is critical"
        ) in text

    def test_a_size_question_is_marked_and_says_how_it_is_answered(
        self, picture_sheet: Sheet
    ) -> None:
        text = sheet_text(view_of(picture_sheet))
        [pair] = [q for q in picture_sheet.questions if q.scale is not None]
        header = next(line for line in text.splitlines() if line.startswith(f"{pair.id}  ["))

        assert header.startswith(f"{pair.id}  [size question")
        assert '  answer: {"observed_ratio": 0.62, "evidence": "what was measured"}' in text
        assert (
            '  cannot be measured: {"result": "unverified", "evidence": "why"}, with no '
            'observed_ratio key at all, never "observed_ratio": null'
        ) in text

    def test_no_other_question_is_marked_a_size_question(self, picture_sheet: Sheet) -> None:
        text = sheet_text(view_of(picture_sheet))

        marked = [line for line in text.splitlines() if "size question" in line and "  [" in line]
        assert len(marked) == sum(q.scale is not None for q in picture_sheet.questions)

    def test_the_rules_leave_observed_ratio_to_the_questions_marked_so(self) -> None:
        rules = " ".join(ANSWER_RULES)

        assert "only a question marked size question below is answered with observed_ratio" in rules
        assert "every other question, scale_everyday included, takes a result" in rules

    def test_scale_everyday_is_told_to_take_a_result(self, picture_sheet: Sheet) -> None:
        [everyday] = [q for q in picture_sheet.questions if q.key == "scale_everyday"]

        assert "answer it with a result" in everyday.look_for
        assert "nothing to compare" in everyday.look_for

    def test_the_prompt_is_given_on_one_line(self, picture_sheet: Sheet) -> None:
        text = sheet_text(view_of(picture_sheet, prompt="Mara\non the\n\npier"))

        assert "prompt: Mara on the pier" in text

    def test_a_request_without_a_prompt_says_so(self, picture_sheet: Sheet) -> None:
        assert "prompt: the request has none" in sheet_text(view_of(picture_sheet, prompt=None))

    def test_no_references_is_said(self, picture_sheet: Sheet) -> None:
        assert "references: none among the inputs" in sheet_text(view_of(picture_sheet))

    def test_a_reference_that_cannot_be_found_is_marked(self, picture_sheet: Sheet) -> None:
        missing = ReferenceFile("R1", "@ref:sheet", "sheet", None, "sheet has no fetched file")

        text = sheet_text(view_of(picture_sheet, references=(missing,)))

        assert "R1  @ref:sheet  (request sheet)  NOT FOUND: sheet has no fetched file" in text
        assert "R1 @ref:sheet: sheet has no fetched file" in text

    def test_the_answer_format_closes_the_sheet(self, picture_sheet: Sheet) -> None:
        text = sheet_text(view_of(picture_sheet))

        assert text.endswith("\n")
        assert text.index("questions:") < text.index(ANSWER_EXAMPLE) < text.index("rules:")


class TestTheLargeFrames:
    @pytest.mark.parametrize(
        "line",
        [
            "  large frame, cited as I1.1: before the impact onset at frame 20, frame 17, 0.67 s  "
            "/tmp/pictures/large-I1.1.png",
            "  large frame, cited as I1.2: the onset of an impact the scan found, frame 20, "
            "0.79 s  /tmp/pictures/large-I1.2.png",
            "  large frame, cited as I1.3: after the impact onset at frame 20, frame 23, 0.92 s  "
            "/tmp/pictures/large-I1.3.png",
            "  large frame, cited as E1: the out point of the window at joint j1, frame 25, "
            "1.00 s  /tmp/pictures/large-E1.png",
        ],
        ids=["before", "onset", "after", "out point"],
    )
    def test_each_says_what_it_is_where_it_lies_and_where_its_file_is(
        self, large_sheet: Sheet, line: str
    ) -> None:
        assert f"\n{line}\n" in text_of(large_sheet)

    def test_they_follow_the_large_last_frame_and_come_before_the_legend(
        self, large_sheet: Sheet
    ) -> None:
        text = text_of(large_sheet)

        assert text.index("cited as L:") < text.index("cited as I1.1:") < text.index("cited as E1:")
        assert text.index("cited as E1:") < text.index("legend of the cells:")

    def test_an_out_point_on_the_last_frame_is_named_beside_it(self, take_sheet: Sheet) -> None:
        text = text_of(ending(take_sheet, {"j1": 2.5}))

        assert "  the out point of the window at joint j1 is the large last frame, L\n" in text
        assert "large frame, cited as" not in text

    def test_joints_that_end_on_one_frame_are_named_together(self, take_sheet: Sheet) -> None:
        text = text_of(ending(take_sheet, {"j1": 1.0, "j2": 1.01}))

        assert "cited as E1: the out point of the window at joints j1, j2, frame 25" in text

    def test_a_take_without_them_shows_none(self, take_sheet: Sheet) -> None:
        text = text_of(take_sheet)

        assert "large frame, cited as" not in text
        assert "out point" not in text

    def test_the_document_lists_them_and_the_out_points(self, large_sheet: Sheet) -> None:
        document = sheet_document(view_of(large_sheet, VIDEO, contact=contact_of(large_sheet)))

        assert document["large_frames"] == [
            {
                "ref": "I1.1",
                "kind": "onset",
                "frame": 17,
                "seconds": pytest.approx(16 / 24),
                "onset_frame": 20,
                "path": "/tmp/pictures/large-I1.1.png",
            },
            {
                "ref": "I1.2",
                "kind": "onset",
                "frame": 20,
                "seconds": pytest.approx(19 / 24),
                "onset_frame": 20,
                "path": "/tmp/pictures/large-I1.2.png",
            },
            {
                "ref": "I1.3",
                "kind": "onset",
                "frame": 23,
                "seconds": pytest.approx(22 / 24),
                "onset_frame": 20,
                "path": "/tmp/pictures/large-I1.3.png",
            },
            {
                "ref": "E1",
                "kind": "out_point",
                "frame": 25,
                "seconds": 1.0,
                "onset_frame": None,
                "path": "/tmp/pictures/large-E1.png",
            },
        ]
        assert document["out_points"] == [{"join": "j1", "at_s": 1.0, "ref": "E1", "frame": 25}]

    def test_the_document_of_a_take_without_them_has_empty_lists(self, take_sheet: Sheet) -> None:
        document = sheet_document(view_of(take_sheet, VIDEO, contact=contact_of(take_sheet)))

        assert (document["large_frames"], document["out_points"]) == ([], [])

    def test_the_document_of_a_picture_has_none(self, picture_sheet: Sheet) -> None:
        document = sheet_document(view_of(picture_sheet))

        assert (document["large_frames"], document["out_points"]) == (None, None)


class TestTheEndState:
    def test_a_take_asks_it_after_the_questions_and_before_the_answer_form(
        self, take_sheet: Sheet
    ) -> None:
        text = text_of(ending(take_sheet, {"j1": 1.0}))

        block = text.index("\nend state: what each frame below shows")
        assert text.index("questions:") < block < text.index("answer with one JSON object")
        assert "\n  E1  frame 25, 1.00 s: where the window at joint j1 ends\n" in text

    def test_a_picture_is_not_asked_it(self, picture_sheet: Sheet) -> None:
        text = sheet_text(view_of(picture_sheet))

        assert "end state:" not in text
        assert sheet_document(view_of(picture_sheet))["end_state"] is None

    def test_the_document_names_the_answer_key_and_the_frames(self, take_sheet: Sheet) -> None:
        document = sheet_document(view_of(take_sheet, VIDEO, contact=contact_of(take_sheet)))

        end_state = document["end_state"]
        assert isinstance(end_state, dict)
        assert end_state["key"] == "observed"
        assert [each["ref"] for each in end_state["frames"]] == ["L"]

    def test_a_large_frame_is_cited_by_its_own_name_in_the_rules(self) -> None:
        assert "(a large frame by the name it is cited as, such as L)" in " ".join(
            TAKE_ANSWER_RULES
        )


class TestTheNotes:
    def test_a_picture_has_the_notes_of_its_sheet_only(self) -> None:
        sheet = sheet_of(still("scene", shows=shows(people=[person()])))

        assert sheet_notes(view_of(sheet)) == sheet.notes

    def test_a_take_adds_that_motion_physics_and_lip_sync_are_not_judged(self) -> None:
        sheet = sheet_of(a_clip_request("shot", shows=SHOWS))

        assert sheet_notes(view_of(sheet, VIDEO)) == (*sheet.notes, NOT_JUDGED)
        assert "lip-sync" in NOT_JUDGED
        assert "motion physics" in NOT_JUDGED

    def test_a_reference_with_a_fault_adds_its_line(self, picture_sheet: Sheet) -> None:
        broken = ReferenceFile("R2", "@file:/x.png", None, None, "does not exist")

        notes = sheet_notes(view_of(picture_sheet, references=(broken,)))

        assert notes[-1] == "R2 @file:/x.png: does not exist"


class TestTheDocument:
    def test_it_holds_the_request_the_file_the_sheet_and_the_questions(
        self, picture_sheet: Sheet
    ) -> None:
        document = sheet_document(view_of(picture_sheet))

        assert document["request"] == "scene"
        assert document["kind"] == PICTURE
        assert document["sha256"] == "ab" * 32
        assert document["sheet"] == picture_sheet.fingerprint
        assert document["pictures"] is None
        assert document["scan"] is None
        assert document["last_frame_large"] is None
        questions = document["questions"]
        assert isinstance(questions, list)
        assert [q["id"] for q in questions] == [q.id for q in picture_sheet.questions]
        assert document["answer_rules"] == list(ANSWER_RULES)

    def test_a_take_has_its_pictures_and_cells_with_their_frames_and_seconds(
        self, take_sheet: Sheet
    ) -> None:
        document = sheet_document(view_of(take_sheet, VIDEO, contact=contact_of(take_sheet)))

        pictures = document["pictures"]
        assert isinstance(pictures, list)
        assert [(each["number"], each["kind"]) for each in pictures] == [
            (1, "sheet"),
            (2, "window"),
        ]
        assert pictures[0]["path"] == "/tmp/pictures/picture-01.png"
        assert pictures[0]["cells"][4] == {
            "cell": 5,
            "row": 2,
            "col": 1,
            "frame": 25,
            "seconds": 1.0,
        }
        assert pictures[0]["event"] is None
        assert pictures[1]["event"]["kind"] == "cut"
        assert document["last_frame_large"] == "/tmp/pictures/last-frame-large.png"
        assert document["last_frame"] == {
            "ref": "L",
            "frame": 60,
            "seconds": pytest.approx(59 / 24),
        }

    def test_a_take_carries_its_scan_without_the_time_of_every_frame(
        self, take_sheet: Sheet
    ) -> None:
        document = sheet_document(view_of(take_sheet, VIDEO, contact=contact_of(take_sheet)))

        scan = document["scan"]
        assert isinstance(scan, dict)
        assert scan["frames"] == 60
        assert [each["kind"] for each in scan["events"]] == ["cut", "freeze"]
        assert "times" not in scan

    def test_what_the_scan_found_by_itself_is_apart_from_the_questions(
        self, take_sheet: Sheet
    ) -> None:
        document = sheet_document(view_of(take_sheet, VIDEO, contact=contact_of(take_sheet)))

        found = document["found_by_scan"]
        assert isinstance(found, list)
        assert [(each["id"], each["key"], each["severity"]) for each in found] == [
            ("S1", "freeze", "major")
        ]
        assert found[0]["scan_event"]["kind"] == "freeze"
        assert all(not str(each["id"]).startswith("S") for each in document["questions"])  # type: ignore[attr-defined]

    def test_a_question_about_movement_is_marked_timed(self, take_sheet: Sheet) -> None:
        document = sheet_document(view_of(take_sheet, VIDEO, contact=contact_of(take_sheet)))

        by_key = {each["key"]: each for each in document["questions"]}  # type: ignore[attr-defined]
        assert by_key["action"]["timed"] is True
        assert "timed" not in by_key["anatomy"]

    def test_the_frames_the_take_was_sent_are_named(self) -> None:
        sheet = sheet_for(*start_and_end(), framed_clip("from", "to"), scan=scan_of(48))

        document = sheet_document(view_of(sheet, VIDEO, contact=contact_of(sheet)))

        assert document["sent_frames"] == {"first": "R1", "last": "R2"}

    def test_the_rules_of_a_take_include_the_ones_about_cells(self, take_sheet: Sheet) -> None:
        document = sheet_document(view_of(take_sheet, VIDEO, contact=contact_of(take_sheet)))

        assert document["answer_rules"] == list(answer_rules(take_sheet))
        assert set(TAKE_ANSWER_RULES) - {FIRST_FRAME_RULE} <= set(document["answer_rules"])

    def test_it_is_plain_json(self, picture_sheet: Sheet) -> None:
        text = to_json(sheet_document(view_of(picture_sheet)))

        assert json.loads(text)["request"] == "scene"

    def test_a_size_question_carries_both_sizes_and_the_expected_ratio(
        self, picture_sheet: Sheet
    ) -> None:
        [pair] = [q for q in picture_sheet.questions if q.scale is not None]

        document = question_document(pair)

        assert document["severity"] is None
        assert document["scale"] == {
            "target": "shard",
            "target_cm": 60,
            "target_axis": "height",
            "anchor": "Mara",
            "anchor_cm": 160,
            "anchor_axis": "height",
            "expected_ratio": pytest.approx(0.375),
        }

    def test_a_plain_question_has_no_size_part(self, picture_sheet: Sheet) -> None:
        [first] = picture_sheet.questions[:1]

        assert "scale" not in question_document(first)


class TestTheTakeAnswerForm:
    def test_the_example_is_json_whose_fields_the_checker_reads(self) -> None:
        example = json.loads(TAKE_ANSWER_EXAMPLE)

        assert set(example) == {"sheet", "answers", "summary"}
        for entry in example["answers"].values():
            assert set(entry) <= set(ENTRY_KEYS)
        assert example["answers"]["Q2"]["cells"] == ["2.5", "2.9"]
        assert example["answers"]["Q2"]["in_first_frame"] is False

    def test_a_picture_is_given_the_rules_of_a_picture_and_a_take_those_and_more(
        self, picture_sheet: Sheet, take_sheet: Sheet
    ) -> None:
        sent_a_frame = sheet_for(*start_and_end(), framed_clip("from", "to"), scan=scan_of(48))

        assert answer_rules(picture_sheet) == ANSWER_RULES
        assert answer_rules(sent_a_frame) == (*ANSWER_RULES, *TAKE_ANSWER_RULES)

    def test_a_take_sent_no_first_frame_is_told_to_mark_none(self, take_sheet: Sheet) -> None:
        rules = answer_rules(take_sheet)

        assert NO_FIRST_FRAME_RULE in rules
        assert FIRST_FRAME_RULE not in rules
        assert NO_FIRST_FRAME_RULE in text_of(take_sheet)

    def test_the_take_rules_say_how_cells_and_the_first_frame_are_written(self) -> None:
        rules = " ".join(TAKE_ANSWER_RULES)

        for word in ("cells", "picture.cell", "legend", "in_first_frame", "S ids"):
            assert word in rules
