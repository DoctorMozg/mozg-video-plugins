"""The plan file a fix edits: read as it is, written back in its own layout, never half-written."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest
from fal_plan_docs import MakeFile
from falkit.judge_plan_file import (
    ASCII,
    EXPORTER,
    OTHER,
    dumps,
    layout_of,
    read_plan_file,
    replace_plan_file,
)
from falkit.ledger_cli_write import Refusal

MARA = "\u041c\u0430\u0440\u0430"
DOCUMENT: dict[str, object] = {"plan_id": "demo", "note": MARA, "requests": [{"id": "scene"}]}


def text_of(document: dict[str, object], layout: str = EXPORTER) -> str:
    return dumps(document, layout)


@pytest.fixture
def plan_file(make_file: MakeFile) -> Path:
    return make_file("film/plan.json", text_of(DOCUMENT))


class TestLayouts:
    def test_the_exporter_writes_two_spaces_and_the_letters_as_they_are(self) -> None:
        text = text_of(DOCUMENT)

        assert text == json.dumps(DOCUMENT, indent=2, ensure_ascii=False) + "\n"
        assert MARA in text

    def test_the_ascii_layout_escapes_the_letters(self) -> None:
        text = text_of(DOCUMENT, ASCII)

        assert MARA not in text
        assert "\\u041c" in text

    @pytest.mark.parametrize("layout", [EXPORTER, ASCII])
    def test_a_text_written_in_a_layout_is_known_by_it(self, layout: str) -> None:
        assert layout_of(text_of(DOCUMENT, layout), DOCUMENT) == layout

    def test_a_document_of_plain_letters_reads_as_the_exporters(self) -> None:
        plain: dict[str, object] = {"plan_id": "demo"}

        assert layout_of(text_of(plain, ASCII), plain) == EXPORTER

    @pytest.mark.parametrize(
        "text",
        [
            json.dumps(DOCUMENT, indent=4, ensure_ascii=False) + "\n",
            json.dumps(DOCUMENT, indent=2, ensure_ascii=False),
            json.dumps(DOCUMENT, ensure_ascii=False) + "\n",
        ],
        ids=["indent 4", "no final newline", "one line"],
    )
    def test_any_other_text_is_another_layout(self, text: str) -> None:
        assert layout_of(text, DOCUMENT) == OTHER


class TestReading:
    def test_the_text_the_document_and_the_layout_are_given(self, plan_file: Path) -> None:
        found = read_plan_file(plan_file)

        assert found.path == plan_file
        assert found.document == DOCUMENT
        assert found.layout == EXPORTER
        assert found.text == plan_file.read_text(encoding="utf-8")

    def test_a_file_that_is_not_there_is_named(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="cannot read the plan"):
            read_plan_file(tmp_path / "gone.json")

    def test_text_that_is_not_json_is_refused(self, make_file: MakeFile) -> None:
        with pytest.raises(Refusal, match="is not strict JSON"):
            read_plan_file(make_file("film/bad.json", "{requests: []}"))

    def test_a_repeated_key_is_refused_so_nothing_is_dropped_silently(
        self, make_file: MakeFile
    ) -> None:
        with pytest.raises(Refusal, match="is not strict JSON"):
            read_plan_file(make_file("film/dup.json", '{"a": 1, "a": 2}'))

    def test_a_list_is_no_plan(self, make_file: MakeFile) -> None:
        with pytest.raises(Refusal, match="must hold a JSON object"):
            read_plan_file(make_file("film/list.json", "[]"))


class TestReplacing:
    def changed(self) -> dict[str, object]:
        return DOCUMENT | {"requests": [{"id": "scene"}, {"id": "scene-fix1"}]}

    def test_the_file_holds_the_new_document_in_the_layout_it_had(self, plan_file: Path) -> None:
        original = read_plan_file(plan_file)

        written = replace_plan_file(original, self.changed())

        assert written == EXPORTER
        assert plan_file.read_text(encoding="utf-8") == text_of(self.changed())

    def test_the_ascii_layout_stays_ascii(self, make_file: MakeFile) -> None:
        path = make_file("film/ascii.json", text_of(DOCUMENT, ASCII))
        original = read_plan_file(path)

        written = replace_plan_file(original, self.changed())

        assert written == ASCII
        assert path.read_text(encoding="utf-8") == text_of(self.changed(), ASCII)

    def test_another_layout_is_written_as_the_exporters(self, make_file: MakeFile) -> None:
        path = make_file("film/other.json", json.dumps(DOCUMENT, indent=4))
        original = read_plan_file(path)

        written = replace_plan_file(original, self.changed())

        assert original.layout == OTHER
        assert written == EXPORTER
        assert path.read_text(encoding="utf-8") == text_of(self.changed())

    def test_a_file_changed_since_it_was_read_is_not_overwritten(self, plan_file: Path) -> None:
        original = read_plan_file(plan_file)
        plan_file.write_text(
            text_of(DOCUMENT | {"plan_id": "edited by a person"}), encoding="utf-8"
        )
        edited = plan_file.read_text(encoding="utf-8")

        with pytest.raises(Refusal, match="changed while the fix was built"):
            replace_plan_file(original, self.changed())

        assert plan_file.read_text(encoding="utf-8") == edited

    def test_the_permissions_of_the_file_stay(self, plan_file: Path) -> None:
        plan_file.chmod(0o640)

        replace_plan_file(read_plan_file(plan_file), self.changed())

        assert stat.S_IMODE(plan_file.stat().st_mode) == 0o640

    def test_no_temporary_file_is_left_beside_it(self, plan_file: Path) -> None:
        replace_plan_file(read_plan_file(plan_file), self.changed())

        assert [each.name for each in plan_file.parent.iterdir()] == ["plan.json"]

    def test_a_failure_before_the_swap_leaves_the_file_whole_and_no_temporary_one(
        self, plan_file: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        before = plan_file.read_text(encoding="utf-8")

        def fail(source: object, target: object) -> None:
            raise OSError("disk full")

        monkeypatch.setattr(os, "replace", fail)

        with pytest.raises(OSError, match="disk full"):
            replace_plan_file(read_plan_file(plan_file), self.changed())

        assert plan_file.read_text(encoding="utf-8") == before
        assert [each.name for each in plan_file.parent.iterdir()] == ["plan.json"]
