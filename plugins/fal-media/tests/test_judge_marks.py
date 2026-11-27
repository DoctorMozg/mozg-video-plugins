"""Scale by marked points: the judge marks, the code measures the person against the prop."""

from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy

import pytest
from fal_judge_docs import a_clip_request, answered, person, prop, sheet_in, shows, still, toy_plan
from fal_judge_rig import JudgeRig, Laid
from fal_motion_docs import scan_of
from fal_motion_docs import sheet_for as take_sheet
from fal_plan_docs import Json
from falkit.command import EXIT_OK
from falkit.judge_answer import check_answer
from falkit.judge_decision import Faults
from falkit.judge_marks import read_marks
from falkit.judge_sheet import Sheet
from falkit.ledger_cli_write import Refusal

MakeJudge = Callable[..., JudgeRig]


def point(x: float, y: float) -> Json:
    return {"x": x, "y": y}


# A 107 cm railing beside a 155 cm person cut at the knee: the railing is 0.2 of the picture tall,
# so the person's head to knee is 0.2117 of it.
RIGHT: Json = {
    "prop_top": point(0.8, 0.5),
    "prop_base": point(0.8, 0.7),
    "head_top": point(0.3, 0.05),
    "part": "knee",
    "part_point": point(0.3, 0.2617),
}
# The same railing and a head to knee of 0.7: a person about five metres tall.
TOO_TALL: Json = RIGHT | {"part_point": point(0.3, 0.75)}


def scene() -> Json:
    return still(
        "scene",
        shows=shows(people=[person(height_cm=155)], props=[prop("The railing", 107)]),
    )


def scene_sheet() -> Sheet:
    return sheet_in(toy_plan(scene()), "scene")


def take_of() -> Sheet:
    clip = a_clip_request(
        "shot", shows=shows(people=[person(height_cm=155)], props=[prop("The railing", 107)])
    )
    return take_sheet(clip, scan=scan_of(48))


def marked(sheet: Sheet, marks: Json) -> Json:
    return answered(sheet) | {"scale_marks": marks}


class TestTheSheetAsksForMarks:
    def test_a_person_beside_a_sized_prop_is_asked_for_points(self, make_judge: MakeJudge) -> None:
        rig = make_judge(scene())
        rig.lay(Laid("scene"))

        out = rig.sheet("scene").out

        assert "scale marks:" in out
        assert '"scale_marks": {"prop_top"' in out

    def test_a_picture_with_no_prop_of_planned_size_is_not(self, make_judge: MakeJudge) -> None:
        rig = make_judge(still("scene", shows=shows(people=[person(height_cm=155)])))
        rig.lay(Laid("scene"))

        assert "scale marks:" not in rig.sheet("scene").out

    def test_a_prop_sized_by_its_length_is_not_asked(self, make_judge: MakeJudge) -> None:
        bat = still(
            "scene",
            shows=shows(people=[person(height_cm=155)], props=[prop("Bat", 84, "length")]),
        )
        rig = make_judge(bat)
        rig.lay(Laid("scene"))

        assert "scale marks:" not in rig.sheet("scene").out

    def test_the_document_names_the_pair_and_the_parts(self, make_judge: MakeJudge) -> None:
        rig = make_judge(scene())
        rig.lay(Laid("scene"))

        marks = rig.sheet_json("scene")["scale_marks"]

        assert isinstance(marks, dict)
        assert marks["prop"] == "The railing"
        assert "knee" in marks["parts"]


class TestTheRepairResizesThePerson:
    def test_a_person_too_tall_is_told_to_be_shorter_against_the_prop(self) -> None:
        sheet = scene_sheet()

        [fault] = check_answer(sheet, marked(sheet, TOO_TALL), fixable=True).acting

        text = str(fault.sentence())
        assert "too tall against the railing" in text
        assert "shorter" in text
        assert "the railing's top reaches" in text
        assert "make the railing" not in text.lower()
        assert "drawn too small" not in text

    def test_a_person_too_short_is_told_to_be_taller(self) -> None:
        sheet = scene_sheet()
        # A head to knee of 0.05: a person well under a metre beside the same railing.
        small = RIGHT | {"part_point": point(0.3, 0.1)}

        [fault] = check_answer(sheet, marked(sheet, small), fixable=True).acting

        text = str(fault.sentence())
        assert "too short against the railing" in text
        assert "taller" in text

    def test_the_prop_is_kept_as_drawn_and_no_pronoun_is_gendered(self) -> None:
        sheet = scene_sheet()

        [fault] = check_answer(sheet, marked(sheet, TOO_TALL), fixable=True).acting

        text = str(fault.sentence())
        assert "railing as drawn" in text
        assert not {"he", "she", "his", "her"} & set(text.lower().replace(",", "").split())

    def test_the_judges_own_size_answer_still_repairs_the_prop(self) -> None:
        sheet = scene_sheet()
        [question] = [q for q in sheet.questions if q.scale is not None]
        document = answered(sheet)
        body = deepcopy(document["answers"])
        assert isinstance(body, dict)
        body[question.id] = {
            "result": "fail",
            "evidence": "the railing is tiny",
            "observed_ratio": 0.2,
            "fix": "x",
        }
        document["answers"] = body

        [fault] = check_answer(sheet, document, fixable=True).acting

        assert "The railing is drawn too small" in str(fault.sentence())


class TestTheMeasuredFinding:
    def test_points_that_agree_with_the_plan_add_no_fault(self) -> None:
        sheet = scene_sheet()

        answer = check_answer(sheet, marked(sheet, RIGHT), fixable=True)

        assert not answer.acting
        assert answer.marks is not None
        assert any("scale marks" in note for note in answer.notes)

    def test_a_person_five_metres_tall_is_a_critical_scale_fault(self) -> None:
        sheet = scene_sheet()

        answer = check_answer(sheet, marked(sheet, TOO_TALL), fixable=True)

        [fault] = answer.acting
        assert fault.severity == "critical"
        assert fault.observed_ratio == pytest.approx(0.2085, abs=1e-3)
        assert fault.off_by is not None
        assert fault.off_by > 3
        assert fault.sentence() is not None

    def test_the_judges_own_scale_answer_stays_beside_it(self) -> None:
        sheet = scene_sheet()
        [question] = [q for q in sheet.questions if q.scale is not None]

        answer = check_answer(sheet, marked(sheet, TOO_TALL), fixable=True)

        own = [e for e in answer.entries if e.question is question]
        assert [e.result for e in own] == ["pass"]

    def test_the_finding_cannot_be_cleared_by_the_judges_word(self) -> None:
        sheet = scene_sheet()
        document = marked(sheet, TOO_TALL)

        answer = check_answer(sheet, document, fixable=True)

        assert Faults.of(answer).critical == 1

    def test_the_finding_is_filed_in_the_record_by_its_own_id(self) -> None:
        sheet = scene_sheet()

        answer = check_answer(sheet, marked(sheet, TOO_TALL), fixable=True)

        body = answer.as_document()
        [found] = [value for key, value in body.items() if str(key).startswith("M")]
        assert isinstance(found, dict)
        assert found["result"] == "fail"
        assert found["severity"] == "critical"

    def test_a_person_whose_feet_show_is_measured_from_the_floor(self) -> None:
        sheet = scene_sheet()
        # 0.2 of the picture for 107 cm: 155 cm is 0.2897 tall.
        feet = RIGHT | {"part": "feet", "part_point": point(0.3, 0.3397)}

        assert not check_answer(sheet, marked(sheet, feet), fixable=True).acting

    def test_a_take_names_the_frame_the_points_are_in(self) -> None:
        sheet = take_of()

        answer = check_answer(sheet, marked(sheet, TOO_TALK_IN_L), fixable=False)

        assert [e.severity for e in answer.acting] == ["critical"]
        assert answer.marks is not None
        assert answer.marks.frame == "L"


TOO_TALK_IN_L: Json = TOO_TALL | {"in": "L"}


# Legs only beside a 100 cm railing and a 165 cm person: the railing is 0.2 of the picture tall,
# so the person is 0.33 of it, and knee to feet is 0.27 of that.
LEGS: Json = {
    "prop_top": point(0.8, 0.5),
    "prop_base": point(0.8, 0.7),
    "top_part": "knee",
    "top_point": point(0.3, 0.55),
    "part": "feet",
    "part_point": point(0.3, 0.639),
}
# The same knee and feet 0.6 apart: a person over two metres tall at the railing's depth.
LEGS_TOO_LONG: Json = LEGS | {"part_point": point(0.3, 0.95)}


def legs_sheet() -> Sheet:
    legs = still(
        "scene", shows=shows(people=[person(height_cm=165)], props=[prop("The railing", 100)])
    )
    return sheet_in(toy_plan(legs), "scene")


class TestAHeadOutOfFrame:
    def test_the_sheet_offers_a_named_part_in_place_of_the_head(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(scene())
        rig.lay(Laid("scene"))

        out = rig.sheet("scene").out
        document = rig.sheet_json("scene")["scale_marks"]
        assert isinstance(document, dict)
        fields = document["fields"]

        assert "head is out of frame, leave head_top out and give top_part" in out
        assert {"top_part", "top_point"} <= set(fields)

    def test_legs_far_too_long_for_the_railing_are_a_measured_critical_fault(self) -> None:
        sheet = legs_sheet()

        answer = check_answer(sheet, marked(sheet, LEGS_TOO_LONG), fixable=True)

        [fault] = answer.acting
        assert fault.severity == "critical"
        assert fault.off_by is not None
        assert fault.off_by > 3
        assert answer.marks is not None
        assert answer.marks.top_part == "knee"

    def test_legs_that_fit_the_railing_add_no_fault(self) -> None:
        sheet = legs_sheet()

        answer = check_answer(sheet, marked(sheet, LEGS), fixable=True)

        assert not answer.acting
        assert answer.marks is not None

    def test_a_hip_measures_from_its_known_height(self) -> None:
        sheet = legs_sheet()
        # Hip to feet is 0.52 of 0.33, 0.1716.
        hip = LEGS | {
            "top_part": "hip",
            "top_point": point(0.3, 0.45),
            "part_point": point(0.3, 0.6216),
        }

        assert not check_answer(sheet, marked(sheet, hip), fixable=True).acting

    def test_the_marks_are_filed_with_the_part_that_stood_in_for_the_head(self) -> None:
        sheet = legs_sheet()

        answer = check_answer(sheet, marked(sheet, LEGS_TOO_LONG), fixable=True)

        assert answer.marks is not None
        body = answer.marks.as_document()
        assert body["top_part"] == "knee"
        assert body["top_point"] == point(0.3, 0.55)
        assert "head_top" not in body

    @pytest.mark.parametrize(
        ("changes", "said"),
        [
            ({"head_top": point(0.3, 0.05)}, "gives head_top and top_part"),
            ({"top_part": "elbow"}, "top_part must be one of"),
            ({"top_part": "feet"}, "top_part feet must be higher on the body than feet"),
            ({"top_point": {"x": 0.3}}, "top_point needs x and y"),
            ({"top_point": point(0.3, 0.9)}, "top_point must be above part_point"),
        ],
    )
    def test_marks_that_cannot_be_measured_are_refused_by_name(
        self, changes: Json, said: str
    ) -> None:
        sheet = legs_sheet()

        with pytest.raises(Refusal, match=said):
            check_answer(sheet, marked(sheet, LEGS | changes), fixable=True)

    def test_a_part_with_no_point_is_refused(self) -> None:
        sheet = legs_sheet()
        without = {key: value for key, value in LEGS.items() if key != "top_point"}

        with pytest.raises(Refusal, match="top_point needs x and y"):
            check_answer(sheet, marked(sheet, without), fixable=True)


class TestRefusals:
    @pytest.mark.parametrize(
        ("changes", "said"),
        [
            ({"part": "elbow"}, "part must be one of"),
            ({"part_point": point(0.3, 0.01)}, "head_top must be above"),
            ({"prop_top": point(0.8, 0.9)}, "prop_top must be above"),
            ({"head_top": point(1.2, 0.05)}, "between 0 and 1"),
            ({"head_top": {"x": 0.3}}, "needs x and y"),
            ({"prop_top": point(0.8, 0.695)}, "too short to measure"),
            ({"in": "L"}, "a picture has no frames"),
            ({"stray": 1}, "nobody reads: stray"),
        ],
    )
    def test_marks_that_cannot_be_measured_are_refused_by_name(
        self, changes: Json, said: str
    ) -> None:
        sheet = scene_sheet()

        with pytest.raises(Refusal, match=said):
            check_answer(sheet, marked(sheet, RIGHT | changes), fixable=True)

    def test_a_take_must_say_which_frame(self) -> None:
        sheet = take_of()

        with pytest.raises(Refusal, match="needs in"):
            check_answer(sheet, marked(sheet, RIGHT), fixable=False)

    def test_a_frame_that_is_not_on_the_sheet_is_refused(self) -> None:
        sheet = take_of()

        with pytest.raises(Refusal, match="not a frame of this sheet"):
            check_answer(sheet, marked(sheet, RIGHT | {"in": "9.9"}), fixable=False)

    def test_marks_on_a_sheet_with_no_pair_are_refused(self) -> None:
        plain = still("scene", shows=shows(people=[person(height_cm=155)]))
        sheet = sheet_in(toy_plan(plain), "scene")

        with pytest.raises(Refusal, match="no person beside a prop"):
            check_answer(sheet, marked(sheet, RIGHT), fixable=True)

    def test_leaving_the_marks_out_is_allowed(self) -> None:
        sheet = scene_sheet()

        answer = check_answer(sheet, answered(sheet), fixable=True)

        assert answer.marks is None
        assert not answer.acting

    def test_a_read_of_marks_that_are_not_an_object_names_the_form(self) -> None:
        marks, problems = read_marks(scene_sheet(), "tall")

        assert marks is None
        assert "must be an object" in " ".join(problems)

    def test_the_document_given_is_not_changed(self) -> None:
        sheet = scene_sheet()
        document = marked(sheet, TOO_TALL)
        before = deepcopy(document)

        check_answer(sheet, document, fixable=True)

        assert document == before


class TestTheRecord:
    def test_the_marks_and_the_finding_are_filed(self, make_judge: MakeJudge) -> None:
        rig = make_judge(scene())
        rig.lay(Laid("scene"))
        sheet = sheet_in(rig.plan_now(), "scene")
        answer = rig.write_answer(marked(sheet, TOO_TALL))

        done = rig.record("scene", answer)

        assert done.status == EXIT_OK, done.err
        record = rig.record_of(rig.files["scene#1"])
        assert record["scale_marks"]["part"] == "knee"
        assert record["decision"] != "pass"
        assert any(q["key"].endswith(":marked") for q in record["questions"])
