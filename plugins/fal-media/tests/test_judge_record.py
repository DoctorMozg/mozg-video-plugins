"""The record of a judgement: its path, its document and the reason line of the journal row."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fal_judge_docs import (
    answer_of,
    failed,
    fixable,
    person,
    sheet_of,
    shows,
    still,
)
from falkit.journal_store import Journal
from falkit.judge_answer import Answer
from falkit.judge_decision import Verdict
from falkit.judge_files import JudgedFile
from falkit.judge_record import (
    SCHEMA_VERSION,
    SUFFIX,
    FiledRecord,
    Written,
    document_of,
    filed_record,
    reason_of,
    record_path,
    require_matching_record,
    write_record,
)
from falkit.judge_render import NOT_JUDGED
from falkit.ledger_cli_write import Refusal
from falkit.media_kinds import PICTURE, VIDEO

DIGEST = "cd" * 32
# Critical and major questions every picture is asked.
HEAVY = ("anatomy", "support", "interpenetration", "duplicate", "text", "debris", "scale_everyday")


def judged(path: Path, kind: str = PICTURE) -> JudgedFile:
    return JudgedFile(path, DIGEST, kind, None, None)  # type: ignore[arg-type]


def never_called() -> Journal:
    raise AssertionError("the journal must not be touched for a file outside the ledger")


@pytest.fixture
def answer() -> Answer:
    sheet = sheet_of(still("scene", shows=shows(people=[person()])))
    return answer_of(
        sheet,
        extra_person=fixable("frame 2: a second person"),
        shadows=failed("no shadow under the cup"),
        **{"wardrobe:Mara": {"result": "unverified", "evidence": "her back is turned"}},
    )


class TestThePath:
    def test_the_record_lies_beside_the_file_with_the_suffix_added(self) -> None:
        assert record_path(Path("/m/plate-t1.png")) == Path("/m/plate-t1.png" + SUFFIX)

    def test_a_file_with_no_extension_gets_it_too(self) -> None:
        assert record_path(Path("/m/plate")) == Path("/m/plate.judge.json")


class TestTheReason:
    def test_heavy_faults_come_first_then_minor_ones_then_what_went_unchecked(
        self, answer: Answer
    ) -> None:
        reason = reason_of(answer, judged(Path("/m/a.png")))

        assert reason is not None
        parts = reason.split(" | ")
        assert len(parts) == 3
        assert "extra_person" in parts[0]
        assert parts[1].startswith("minor: ")
        assert "shadows" in parts[1]
        assert "extra_person" not in parts[1]
        assert parts[2].startswith("unverified: Q")

    def test_a_take_ends_with_the_note_that_motion_went_unseen(self, answer: Answer) -> None:
        reason = reason_of(answer, judged(Path("/m/a.mp4"), VIDEO))

        assert reason is not None
        assert reason.endswith(NOT_JUDGED)

    def test_a_clean_picture_has_no_reason(self) -> None:
        sheet = sheet_of(still("scene"))

        assert reason_of(answer_of(sheet), judged(Path("/m/a.png"))) is None

    def test_a_clean_take_still_says_that_motion_went_unseen(self) -> None:
        sheet = sheet_of(still("scene"))

        assert reason_of(answer_of(sheet), judged(Path("/m/a.mp4"), VIDEO)) == NOT_JUDGED

    def test_a_very_long_reason_is_cut(self) -> None:
        sheet = sheet_of(still("scene"))
        long = fixable("x" * 600)
        # Each fault is cut to 160 characters in the line, so it takes several to pass 900.
        answer = answer_of(sheet, **dict.fromkeys(HEAVY, long))

        reason = reason_of(answer, judged(Path("/m/a.png")))

        assert reason is not None
        assert len(reason) == 900
        assert reason.endswith("...")


class TestTheDocument:
    def test_it_names_what_was_judged_and_what_was_decided(self, answer: Answer) -> None:
        verdict = Verdict("fix", "a still with a critical or major fault and a fix to spend")

        document = document_of(answer, judged(Path("/m/scene-t1.png")), verdict)

        assert document["schema_version"] == SCHEMA_VERSION
        assert document["request"] == "scene"
        assert document["file"] == "scene-t1.png"
        assert document["sha256"] == DIGEST
        assert document["sheet"] == answer.sheet.fingerprint
        assert document["decision"] == "fix"
        assert document["why"] == verdict.why
        assert document["tags"] == ["extra_person"]
        assert document["summary"] == answer.summary

    def test_it_keeps_the_questions_as_asked_and_the_answers_by_id(self, answer: Answer) -> None:
        document = document_of(answer, judged(Path("/m/a.png")), Verdict("pass", "ok"))

        questions = document["questions"]
        answers = document["answers"]
        assert isinstance(questions, list)
        assert isinstance(answers, dict)
        assert [q["id"] for q in questions] == list(answers)


class TestWriting:
    def test_a_file_outside_the_ledger_gets_its_record_and_the_journal_is_left_alone(
        self, answer: Answer, tmp_path: Path
    ) -> None:
        picture = tmp_path / "retouched.png"
        picture.write_bytes(b"png")

        written = write_record(answer, judged(picture), Verdict("pass", "ok"), never_called)

        assert written == Written(tmp_path / "retouched.png.judge.json", journaled=False)
        assert json.loads(written.path.read_text(encoding="utf-8"))["decision"] == "pass"

    def test_a_second_record_of_the_same_file_is_refused_and_the_first_stays(
        self, answer: Answer, tmp_path: Path
    ) -> None:
        picture = tmp_path / "retouched.png"
        picture.write_bytes(b"png")
        first = write_record(answer, judged(picture), Verdict("pass", "ok"), never_called)
        kept = first.path.read_text(encoding="utf-8")

        with pytest.raises(Refusal, match="already exists and is never replaced"):
            write_record(answer, judged(picture), Verdict("flag", "later"), never_called)

        assert first.path.read_text(encoding="utf-8") == kept

    def test_a_folder_that_is_gone_is_named(self, answer: Answer, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="does not exist"):
            write_record(
                answer, judged(tmp_path / "gone" / "a.png"), Verdict("pass", "ok"), never_called
            )


def lay_record(file: Path, document: object) -> None:
    record_path(file).write_text(json.dumps(document), encoding="utf-8")


class TestWhatAFiledRecordSays:
    def test_a_file_with_no_record_has_none(self, tmp_path: Path) -> None:
        assert filed_record(tmp_path / "a.png", DIGEST) is None

    def test_a_record_names_the_sheet_it_answered(self, tmp_path: Path) -> None:
        lay_record(tmp_path / "a.png", {"sha256": DIGEST, "sheet": "f00d"})

        assert filed_record(tmp_path / "a.png", DIGEST) == FiledRecord("f00d", scanned=False)

    def test_a_record_of_a_take_says_that_it_holds_a_scan(self, tmp_path: Path) -> None:
        lay_record(tmp_path / "a.mp4", {"sha256": DIGEST, "sheet": "f00d", "scan": {}})

        assert filed_record(tmp_path / "a.mp4", DIGEST) == FiledRecord("f00d", scanned=True)

    @pytest.mark.parametrize("sheet", [None, 7, ["f00d"]], ids=["absent", "a number", "a list"])
    def test_a_sheet_that_is_no_text_is_none(self, tmp_path: Path, sheet: object) -> None:
        document = {"sha256": DIGEST} | ({} if sheet is None else {"sheet": sheet})
        lay_record(tmp_path / "a.png", document)

        found = filed_record(tmp_path / "a.png", DIGEST)

        assert found is not None
        assert found.sheet is None

    @pytest.mark.parametrize(
        "document",
        [{"sha256": "ef" * 32}, {"sheet": "f00d"}, ["sha256", DIGEST]],
        ids=["other bytes", "no hash", "not an object"],
    )
    def test_a_record_for_other_bytes_is_refused_with_what_to_do(
        self, tmp_path: Path, document: object
    ) -> None:
        lay_record(tmp_path / "a.png", document)

        with pytest.raises(
            Refusal, match=r"a\.png\.judge\.json was filed for other bytes"
        ) as refused:
            filed_record(tmp_path / "a.png", DIGEST)

        assert "record it with --supersede REASON" in str(refused.value)

    def test_a_record_that_is_not_strict_json_is_refused(self, tmp_path: Path) -> None:
        record_path(tmp_path / "a.png").write_text(
            f'{{"sha256": "{DIGEST}", "sheet": NaN}}', encoding="utf-8"
        )

        with pytest.raises(Refusal, match="cannot be read, so the answer cannot be tied"):
            filed_record(tmp_path / "a.png", DIGEST)

    def test_the_check_before_an_answer_is_acted_on_reads_the_same_record(
        self, tmp_path: Path
    ) -> None:
        lay_record(tmp_path / "a.png", {"sha256": "ef" * 32})

        with pytest.raises(Refusal, match="was filed for other bytes"):
            require_matching_record(judged(tmp_path / "a.png"))
