"""Filing a second record of a file: the names, the refusals and a write that fails."""

from __future__ import annotations

from pathlib import Path

import pytest
from falkit import judge_supersede
from falkit.judge_supersede import (
    REASON_CHARS,
    Supersede,
    plan_supersede,
    replace_record,
    require_reason,
    superseded_path,
)
from falkit.ledger_cli_write import Refusal


@pytest.fixture
def picture(tmp_path: Path) -> Path:
    file = tmp_path / "plate-t1.png"
    file.write_bytes(b"png")
    return file


@pytest.fixture
def record(picture: Path) -> Path:
    """The record the picture already has."""
    path = picture.with_name(picture.name + ".judge.json")
    path.write_text("first", encoding="utf-8")
    return path


class TestTheName:
    def test_it_is_the_file_name_with_the_number_before_the_extension(self, picture: Path) -> None:
        assert superseded_path(picture, 1).name == "plate-t1.png.judge.superseded-1.json"
        assert superseded_path(picture, 12).name == "plate-t1.png.judge.superseded-12.json"

    def test_it_lies_beside_the_file(self, picture: Path) -> None:
        assert superseded_path(picture, 1).parent == picture.parent

    @pytest.mark.parametrize("number", [0, -1])
    def test_a_number_below_one_is_refused(self, picture: Path, number: int) -> None:
        with pytest.raises(ValueError, match="starts at 1"):
            superseded_path(picture, number)


class TestTheReason:
    def test_it_is_folded_into_one_line(self) -> None:
        assert require_reason("the sheet\nwas   wrong") == "the sheet was wrong"

    def test_a_long_one_is_cut_with_three_dots(self) -> None:
        cut = require_reason("x" * (REASON_CHARS * 2))

        assert len(cut) == REASON_CHARS
        assert cut.endswith("...")

    @pytest.mark.parametrize("text", ["", "   ", "\n\t"])
    def test_one_that_says_nothing_is_refused(self, text: str) -> None:
        with pytest.raises(ValueError, match="needs a reason"):
            require_reason(text)


class TestPlanning:
    def test_a_first_record_needs_no_plan(self, picture: Path) -> None:
        record = picture.with_name("plate-t1.png.judge.json")

        assert plan_supersede(picture, record, None) is None

    def test_a_second_record_is_kept_as_number_one(self, picture: Path, record: Path) -> None:
        earlier = plan_supersede(picture, record, "wrong sheet")

        assert earlier == Supersede("wrong sheet", superseded_path(picture, 1))

    def test_the_reason_is_kept_as_the_one_clipped_line_even_when_it_comes_from_code(
        self, picture: Path, record: Path
    ) -> None:
        earlier = plan_supersede(picture, record, "wrong\n  sheet")

        assert earlier is not None
        assert earlier.reason == "wrong sheet"

    def test_the_next_name_is_the_lowest_free_one(self, picture: Path, record: Path) -> None:
        superseded_path(picture, 1).write_text("older", encoding="utf-8")

        earlier = plan_supersede(picture, record, "again")

        assert earlier is not None
        assert earlier.kept == superseded_path(picture, 2)

    def test_a_record_that_is_there_is_refused_without_the_flag_and_the_message_names_it(
        self, picture: Path, record: Path
    ) -> None:
        with pytest.raises(Refusal) as refused:
            plan_supersede(picture, record, None)

        assert "already exists and is never replaced" in str(refused.value)
        assert "--supersede REASON" in str(refused.value)
        assert "plate-t1.png.judge.superseded-1.json" in str(refused.value)

    def test_a_flag_with_no_record_to_replace_is_refused(self, picture: Path) -> None:
        record = picture.with_name("plate-t1.png.judge.json")

        with pytest.raises(Refusal, match="nothing to supersede"):
            plan_supersede(picture, record, "why")

    def test_a_blank_reason_is_refused_before_anything_else(
        self, picture: Path, record: Path
    ) -> None:
        with pytest.raises(ValueError, match="needs a reason"):
            plan_supersede(picture, record, " ")


class TestReplacing:
    def test_the_earlier_record_moves_and_the_new_one_takes_its_place(
        self, picture: Path, record: Path
    ) -> None:
        earlier = Supersede("why", superseded_path(picture, 1))

        replace_record(record, "second", earlier)

        assert earlier.kept.read_text(encoding="utf-8") == "first"
        assert record.read_text(encoding="utf-8") == "second"

    def test_a_name_taken_in_between_is_not_overwritten(self, picture: Path, record: Path) -> None:
        taken = superseded_path(picture, 1)
        taken.write_text("somebody's", encoding="utf-8")

        with pytest.raises(Refusal, match="was taken meanwhile"):
            replace_record(record, "second", Supersede("why", taken))

        assert taken.read_text(encoding="utf-8") == "somebody's"
        assert record.read_text(encoding="utf-8") == "first"

    def test_a_write_that_fails_puts_the_earlier_record_back(
        self, picture: Path, record: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def full_disk(path: Path, text: str) -> None:
            raise OSError("no space left on device")

        monkeypatch.setattr(judge_supersede, "write_new", full_disk)
        earlier = Supersede("why", superseded_path(picture, 1))

        with pytest.raises(OSError, match="no space left"):
            replace_record(record, "second", earlier)

        assert record.read_text(encoding="utf-8") == "first"
        assert not earlier.kept.exists()
