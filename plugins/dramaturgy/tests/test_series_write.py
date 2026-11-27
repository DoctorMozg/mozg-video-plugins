"""Writes of a series bible: words required and logged, the old bible kept, the handbook redone."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from document_edits import Json
from dramakit.series_handbook import HANDBOOK_FILE
from dramakit.series_loader import SeriesBibleError
from dramakit.series_write import (
    Approval,
    bible_text,
    history_path,
    start_bible,
    write_bible,
)
from series_docs import WriteSeries, example_bible
from series_docs import write_series as write_series  # the fixture

AT = datetime(2026, 11, 5, 12, 0, tzinfo=UTC)
APPROVAL = Approval(command="dramakit series window --from window.json", words="Plan it.", at=AT)


def read(path: Path) -> Json:
    found: Json = json.loads(path.read_text(encoding="utf-8"))
    return found


def premise_changed(bible_path: Path) -> Json:
    document = read(bible_path)
    document["premise"] = "The last ferry runs one more night than anyone was told."
    return document


@pytest.fixture
def bible_path(write_series: WriteSeries) -> Path:
    return write_series(example_bible("fiction"))


class TestApproval:
    @pytest.mark.parametrize("words", ["", "   \n"])
    def test_no_words_no_write(self, words: str) -> None:
        with pytest.raises(SeriesBibleError, match="the owner's words are empty"):
            Approval(command="dramakit series close 3", words=words, at=AT)

    def test_the_entry_quotes_the_words_and_stamps_the_moment(self) -> None:
        assert APPROVAL.entry() == {
            "at": "2026-11-05T12:00:00Z",
            "command": "dramakit series window --from window.json",
            "words": "Plan it.",
        }


class TestWrite:
    def test_a_write_logs_the_words_and_keeps_the_old_bible(self, bible_path: Path) -> None:
        before = bible_path.read_bytes()

        write_bible(bible_path, premise_changed(bible_path), APPROVAL)

        after = read(bible_path)
        assert after["premise"].startswith("The last ferry runs one more night")
        assert after["log"][-1] == APPROVAL.entry()
        assert len(after["log"]) == 4
        assert history_path(bible_path, 3) == bible_path.parent / "history" / "3-bible.json"
        assert history_path(bible_path, 3).read_bytes() == before

    def test_the_written_text_is_the_text_of_the_document(self, bible_path: Path) -> None:
        document = premise_changed(bible_path)

        write_bible(bible_path, document, APPROVAL)

        assert bible_path.read_text(encoding="utf-8") == bible_text(
            {**document, "log": [*document["log"], APPROVAL.entry()]}
        )

    @pytest.mark.parametrize("version", ["0.1.0", "0.2.0", "0.3.0", "0.5.0", "0.6.0"])
    def test_a_write_lifts_an_older_bible_and_history_keeps_it_as_it_was(
        self, write_series: WriteSeries, version: str
    ) -> None:
        old = example_bible("fiction")
        old["contract_version"] = version
        path = write_series(old)
        write_bible(path, premise_changed(path), APPROVAL)
        assert read(path)["contract_version"] == "0.7.0"
        assert read(history_path(path, len(old["log"])))["contract_version"] == version

    def test_each_write_keeps_the_one_before_under_its_own_number(self, bible_path: Path) -> None:
        write_bible(bible_path, premise_changed(bible_path), APPROVAL)
        second = bible_path.read_bytes()

        write_bible(bible_path, read(bible_path) | {"title": "Last Ferry Home"}, APPROVAL)

        assert history_path(bible_path, 4).read_bytes() == second
        assert sorted(path.name for path in (bible_path.parent / "history").iterdir()) == [
            "3-bible.json",
            "4-bible.json",
        ]

    def test_the_handbook_is_rendered_again(self, bible_path: Path) -> None:
        write_bible(bible_path, read(bible_path) | {"title": "Last Ferry Home"}, APPROVAL)

        assert "<h1>Last Ferry Home</h1>" in (bible_path.parent / HANDBOOK_FILE).read_text(
            encoding="utf-8"
        )

    def test_a_write_without_words_leaves_everything_as_it_was(self, bible_path: Path) -> None:
        before = bible_path.read_bytes()

        with pytest.raises(SeriesBibleError, match="the owner's words are empty"):
            write_bible(
                bible_path,
                premise_changed(bible_path),
                Approval(command="dramakit series close 3", words=" ", at=AT),
            )

        assert bible_path.read_bytes() == before
        assert sorted(path.name for path in bible_path.parent.iterdir()) == ["bible.json"]

    @pytest.mark.parametrize(
        ("change", "refusal"),
        [
            ({"log": []}, "changes its log; a write only adds its own entry"),
            ({"premise": ""}, "breaks the series-bible contract"),
            ({"cast": []}, "does not hold together"),
        ],
        ids=["log", "contract", "reference"],
    )
    def test_a_refused_write_leaves_everything_as_it_was(
        self, bible_path: Path, change: Json, refusal: str
    ) -> None:
        before = bible_path.read_bytes()

        with pytest.raises(SeriesBibleError, match=refusal):
            write_bible(bible_path, read(bible_path) | change, APPROVAL)

        assert bible_path.read_bytes() == before
        assert not (bible_path.parent / "history").exists()

    def test_a_bible_that_does_not_hold_together_is_mended_before_any_write(
        self, bible_path: Path
    ) -> None:
        document = read(bible_path)
        document["cast"][0]["states"][1]["parent"] = "gone"
        bible_path.write_text(bible_text(document), encoding="utf-8")

        with pytest.raises(SeriesBibleError, match="names no state of noor"):
            write_bible(bible_path, read(bible_path), APPROVAL)

        assert not (bible_path.parent / "history").exists()

    def test_the_old_bible_is_kept_byte_for_byte(self, bible_path: Path) -> None:
        crlf = bible_text(read(bible_path)).replace("\n", "\r\n").encode()
        bible_path.write_bytes(crlf)

        write_bible(bible_path, read(bible_path), APPROVAL)

        assert history_path(bible_path, 3).read_bytes() == crlf

    def test_a_retry_after_the_old_bible_was_kept_goes_on(self, bible_path: Path) -> None:
        kept = history_path(bible_path, 3)
        kept.parent.mkdir()
        kept.write_bytes(bible_path.read_bytes())

        write_bible(bible_path, premise_changed(bible_path), APPROVAL)

        assert len(read(bible_path)["log"]) == 4

    def test_history_is_never_replaced(self, bible_path: Path) -> None:
        kept = history_path(bible_path, 3)
        kept.parent.mkdir()
        kept.write_text("another bible", encoding="utf-8")
        before = bible_path.read_bytes()

        with pytest.raises(SeriesBibleError, match="already holds another bible"):
            write_bible(bible_path, premise_changed(bible_path), APPROVAL)

        assert kept.read_text(encoding="utf-8") == "another bible"
        assert bible_path.read_bytes() == before


class TestStart:
    def test_the_first_bible_carries_one_entry_and_its_handbook(self, tmp_path: Path) -> None:
        draft = {key: value for key, value in example_bible("music").items() if key != "log"}
        draft = {key: value for key, value in draft.items() if key not in ("rulings", "edits")}
        bible_path = tmp_path / "tide-songs" / "series" / "bible.json"

        bible = start_bible(bible_path, draft, APPROVAL)

        assert bible.series_id == "tide-songs"
        assert read(bible_path)["log"] == [APPROVAL.entry()]
        assert (bible_path.parent / HANDBOOK_FILE).is_file()
        assert not (bible_path.parent / "history").exists()

    def test_an_existing_bible_is_never_replaced(self, bible_path: Path) -> None:
        before = bible_path.read_bytes()
        draft = {key: value for key, value in read(bible_path).items() if key != "log"}

        with pytest.raises(SeriesBibleError, match="already exists; a series is started once"):
            start_bible(bible_path, draft, APPROVAL)

        assert bible_path.read_bytes() == before
