"""The answer skeleton a sheet prints: every field its questions need, with the sheet's own code."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fal_judge_docs import person, prop, sheet_of, shows, still
from fal_motion_docs import clip_showing, motion, scan_of, sheet_for
from falkit.judge_files import JudgedFile
from falkit.judge_prior import fields_of
from falkit.judge_render import SheetView, sheet_document, sheet_text
from falkit.judge_sheet import Sheet
from falkit.judge_skeleton import answer_skeleton
from falkit.media_kinds import PICTURE, VIDEO

SHOWS = shows(people=[person("Mara", height_cm=160)], props=[prop("shard", 80)])


@pytest.fixture
def picture() -> Sheet:
    return sheet_of(still("scene", shows=SHOWS))


@pytest.fixture
def take() -> Sheet:
    return sheet_for(
        clip_showing(motion=motion(action="she kicks the door open")), scan=scan_of(48)
    )


def view_of(sheet: Sheet) -> SheetView:
    kind = PICTURE if sheet.layout is None else VIDEO
    judged = JudgedFile(Path("/film/media/shot-t1.mp4"), "ab" * 32, kind, None, None)  # type: ignore[arg-type]
    return SheetView("demo", sheet.step, judged, sheet, "she knocks the cup over", ())


class TestThePicture:
    def test_it_is_json_with_the_sheets_code_and_one_entry_for_each_question(
        self, picture: Sheet
    ) -> None:
        skeleton = json.loads(answer_skeleton(picture))

        assert skeleton["sheet"] == picture.fingerprint
        assert list(skeleton["answers"]) == [each.id for each in picture.questions]
        assert "prior" not in skeleton

    def test_a_size_question_asks_for_a_ratio_and_a_plain_one_for_a_result(
        self, picture: Sheet
    ) -> None:
        answers = json.loads(answer_skeleton(picture))["answers"]

        for question in picture.questions:
            fields = set(answers[question.id])
            if question.scale is not None:
                assert fields == {"observed_ratio", "evidence"}
            else:
                assert fields == {"result", "evidence", "fix"}


class TestTheTake:
    def test_it_gives_the_prior_the_sheet_asks_including_the_contact_frame(
        self, take: Sheet
    ) -> None:
        skeleton = json.loads(answer_skeleton(take))

        assert list(skeleton)[:2] == ["sheet", "prior"]
        assert list(skeleton["prior"]) == list(fields_of(take))
        assert "contact" in skeleton["prior"]

    def test_each_question_may_name_cells(self, take: Sheet) -> None:
        answers = json.loads(answer_skeleton(take))["answers"]

        assert all("cells" in entry for entry in answers.values() if "result" in entry)


class TestOnTheSheet:
    def test_the_text_prints_it_after_the_example(self, take: Sheet) -> None:
        text = sheet_text(view_of(take))

        assert answer_skeleton(take) in text
        assert "every required field" in text

    def test_the_document_carries_it(self, picture: Sheet) -> None:
        assert sheet_document(view_of(picture))["answer_skeleton"] == json.loads(
            answer_skeleton(picture)
        )

    def test_a_sheet_that_is_no_sheet_is_refused(self) -> None:
        with pytest.raises(ValueError, match="sheet must be a Sheet"):
            answer_skeleton("x")  # type: ignore[arg-type]
