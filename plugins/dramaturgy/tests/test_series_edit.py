"""`dramakit series edit`: the static bible changed on the owner's words, recorded as a diff;
running canon refused."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from document_edits import Json
from dramakit.app import build_command_line
from dramakit.cli import EXIT_OK, EXIT_USAGE
from series_docs import WriteSeries, example_bible
from series_docs import write_series as write_series  # the fixture

NOW = datetime(2026, 11, 6, 12, 0, tzinfo=UTC)
WORDS = "Make Noor's catchphrase shorter."
PHRASE = "Low and dry; her catchphrase is 'Ropes first.'"

Edit = Callable[..., tuple[int, str, str]]


def read(path: Path) -> Json:
    found: Json = json.loads(path.read_text(encoding="utf-8"))
    return found


@pytest.fixture
def bible_path(write_series: WriteSeries) -> Path:
    return write_series(example_bible("fiction"))


@pytest.fixture
def edit(bible_path: Path, tmp_path: Path) -> Edit:
    def run(draft: object, words: str = WORDS) -> tuple[int, str, str]:
        path = tmp_path / "edit.json"
        path.write_text(json.dumps(draft), encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        argv = ["series", "edit", "--from", str(path), "--words", words]
        argv += ["--series", str(bible_path.parents[1])]
        status = build_command_line(now=lambda: NOW, only="series").run(argv, out, err)
        return status, out.getvalue(), err.getvalue()

    return run


def with_phrase(document: Json) -> Json:
    document["cast"][0]["voice"]["description"] = PHRASE
    return document


class TestEdit:
    def test_a_whole_copy_with_one_change_is_written_and_its_diff_recorded(
        self, bible_path: Path, edit: Edit
    ) -> None:
        status, out, _ = edit(with_phrase(read(bible_path)))

        assert status == EXIT_OK
        bible = read(bible_path)
        assert bible["cast"][0]["voice"]["description"] == PHRASE
        recorded = bible["edits"][-1]
        assert recorded["id"] == "edit-1"
        assert recorded["log"] == len(bible["log"]) == 4
        assert bible["log"][-1]["words"] == WORDS
        assert f'+      "description": "{PHRASE}"' in recorded["diff"]
        assert recorded["diff"][:2] == ["--- cast before", "+++ cast after"]
        assert out == "\n".join(recorded["diff"]) + "\nrecorded edit-1 as write 4\n"

    def test_a_partial_draft_replaces_only_its_parts(self, bible_path: Path, edit: Edit) -> None:
        status, _, _ = edit({"premise": "One ferry, one letter, one last night."})

        assert status == EXIT_OK
        bible = read(bible_path)
        assert bible["premise"] == "One ferry, one letter, one last night."
        assert bible["edits"][-1]["diff"][0] == "--- premise before"

    @pytest.mark.parametrize(
        ("change", "refusal"),
        [
            (
                lambda bible: bible["facts"][0].update(value="Vera carries two letters."),
                "the draft changes facts, which an edit cannot",
            ),
            (
                lambda bible: bible["cast"][1]["status"].pop(),
                "the draft changes cast[1].status, which is running canon",
            ),
            (
                lambda bible: bible["cast"][0]["states"].pop(),
                "the draft changes cast[0].states, which is running canon",
            ),
            (
                lambda bible: bible.update(series_id="first-ferry"),
                "the draft changes series_id, which an edit cannot",
            ),
        ],
        ids=["facts", "status", "states", "series-id"],
    )
    def test_running_canon_is_refused_and_the_bible_stays(
        self, bible_path: Path, edit: Edit, change: Callable[[Json], object], refusal: str
    ) -> None:
        before = bible_path.read_bytes()
        draft = with_phrase(read(bible_path))
        change(draft)

        status, _, err = edit(draft)

        assert status == EXIT_USAGE
        assert refusal in err
        assert bible_path.read_bytes() == before

    def test_a_draft_that_changes_nothing_is_refused(self, bible_path: Path, edit: Edit) -> None:
        status, _, err = edit(read(bible_path))

        assert status == EXIT_USAGE
        assert "the draft edit changes nothing in the bible" in err

    def test_empty_words_write_nothing(self, bible_path: Path, edit: Edit) -> None:
        before = bible_path.read_bytes()

        status, _, err = edit({"premise": "Another."}, words="")

        assert status == EXIT_USAGE
        assert "the owner's words are empty" in err
        assert bible_path.read_bytes() == before
