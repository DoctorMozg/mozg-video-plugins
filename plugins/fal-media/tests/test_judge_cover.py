"""The sheet of a cover: its questions, the subject box the judge may give, and the record."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from fal_judge_docs import (
    answered,
    failed,
    person,
    sheet_in,
    shows,
    still,
    toy_plan,
)
from fal_judge_rig import JudgeRig, Laid
from fal_plan_docs import plate
from falkit.command import EXIT_OK
from falkit.judge_answer import check_answer
from falkit.judge_cover import SubjectBox, read_subject_box
from falkit.ledger_cli_write import Refusal

MakeJudge = Callable[..., JudgeRig]
BOX = {"x": 0.25, "y": 0.25, "w": 0.5, "h": 0.5}


def cover_step(**cover: object) -> dict[str, object]:
    return still(
        "cover-1",
        shows=shows(people=[person()], cover=dict(cover)),
    )


def keys(document: dict[str, object], step: str = "cover-1") -> list[str]:
    return [question.key for question in sheet_in(toy_plan(document), step).questions]


class TestTheQuestions:
    def test_a_cover_is_asked_about_the_band_and_the_faces(self) -> None:
        asked = keys(cover_step())

        assert "cover_band" in asked
        assert "cover_faces" in asked

    def test_a_cover_with_no_title_is_asked_to_carry_no_text(self) -> None:
        asked = keys(cover_step())

        assert "cover_no_text" in asked
        assert "cover_title" not in asked

    def test_a_title_is_asked_as_written_and_a_pass_has_to_show_the_letters(self) -> None:
        sheet = sheet_in(toy_plan(cover_step(title="Night Market")), "cover-1")
        [title] = [q for q in sheet.questions if q.key == "cover_title"]

        assert "'Night Market'" in title.ask
        assert title.evidence_required
        assert "cover_no_text" not in [q.key for q in sheet.questions]

    def test_a_plain_picture_is_asked_none_of_them(self) -> None:
        plain = still("scene", shows=shows(people=[person()]))

        assert not [key for key in keys(plain, "scene") if key.startswith("cover")]

    def test_the_cover_of_a_person_with_a_plate_is_asked_if_the_face_matches_it(self) -> None:
        plate_step = plate(
            id="mara-plate",
            input={"prompt": "Mara"},
            shows={"people": [{"name": "Mara"}]},
        )
        cover = still(
            "cover-1",
            input={"prompt": "cover", "image_urls": ["@ref:mara-plate"]},
            depends_on=["mara-plate"],
            shows=shows(people=[{"name": "Mara", "references": ["@ref:mara-plate"]}], cover={}),
        )

        asked = [q.key for q in sheet_in(toy_plan(plate_step, cover), "cover-1").questions]

        assert any("face" in key and key != "cover_faces" for key in asked)


class TestTheSubjectBox:
    def test_the_judge_gives_it_in_fractions_of_the_picture(self) -> None:
        sheet = sheet_in(toy_plan(cover_step()), "cover-1")

        answer = check_answer(sheet, answered(sheet) | {"subject_box": BOX}, fixable=True)

        assert answer.subject_box == SubjectBox(0.25, 0.25, 0.5, 0.5)

    def test_leaving_it_out_is_allowed(self) -> None:
        sheet = sheet_in(toy_plan(cover_step()), "cover-1")

        assert check_answer(sheet, answered(sheet), fixable=True).subject_box is None

    def test_a_picture_that_is_no_cover_takes_none(self) -> None:
        sheet = sheet_in(toy_plan(still("scene", shows=shows(people=[person()]))), "scene")

        with pytest.raises(Refusal, match="scene is no cover"):
            check_answer(sheet, answered(sheet) | {"subject_box": BOX}, fixable=True)

    @pytest.mark.parametrize(
        ("raw", "said"),
        [
            ("middle", "must be an object"),
            ({"x": 0.1, "y": 0.1, "w": 0.5}, "needs h"),
            ({**BOX, "z": 1}, "nobody reads: z"),
            ({**BOX, "w": 0}, "fractions of the picture"),
            ({**BOX, "x": -0.1}, "fractions of the picture"),
            ({**BOX, "x": 0.6}, "past the edge"),
            ({**BOX, "y": 0.6}, "past the edge"),
            ({**BOX, "x": "0.1"}, "needs x"),
        ],
    )
    def test_a_box_that_is_not_in_the_picture_is_refused(self, raw: object, said: str) -> None:
        box, problems = read_subject_box(raw)

        assert box is None
        assert said in " ".join(problems)

    def test_the_box_turns_into_pixels_that_stay_inside(self) -> None:
        box = SubjectBox(0.25, 0.25, 0.75, 0.75).in_pixels(64, 48)

        assert (box.x, box.y, box.x + box.w, box.y + box.h) == (16, 12, 64, 48)

    def test_the_sheet_asks_for_it_on_a_cover_only(self, make_judge: MakeJudge) -> None:
        rig = make_judge(cover_step())
        rig.lay(Laid("cover-1"))

        sheet = rig.sheet("cover-1")

        assert "subject box:" in sheet.out
        assert '"subject_box": {"x"' in sheet.out


class TestTheRecord:
    def test_the_box_is_filed_in_pixels_of_the_file(self, make_judge: MakeJudge) -> None:
        rig = make_judge(cover_step())
        rig.lay(Laid("cover-1"))
        sheet = sheet_in(rig.plan_now(), "cover-1")
        answer = rig.write_answer(answered(sheet) | {"subject_box": BOX})

        done = rig.record("cover-1", answer)

        assert done.status == EXIT_OK, done.err
        record = rig.record_of(rig.files["cover-1#1"])
        # The probe of the rig sees pictures of 64 by 48.
        assert record["subject_box"] == {"x": 16, "y": 12, "w": 32, "h": 24}

    def test_a_cover_judged_without_a_box_files_none(self, make_judge: MakeJudge) -> None:
        rig = make_judge(cover_step())
        rig.lay(Laid("cover-1"))
        answer = rig.write_answer(answered(sheet_in(rig.plan_now(), "cover-1")))

        rig.record("cover-1", answer)

        assert "subject_box" not in rig.record_of(rig.files["cover-1#1"])

    def test_a_fault_in_the_band_is_a_failed_record(self, make_judge: MakeJudge) -> None:
        rig = make_judge(cover_step())
        rig.lay(Laid("cover-1"))
        sheet = sheet_in(rig.plan_now(), "cover-1")
        answer = rig.write_answer(
            answered(
                sheet,
                cover_band=failed(
                    "the head crosses the top edge of the band", "Lower the subject into the band."
                ),
            )
        )

        done = rig.record("cover-1", answer)

        assert done.status == EXIT_OK, done.err
        assert rig.record_of(rig.files["cover-1#1"])["decision"] != "pass"
