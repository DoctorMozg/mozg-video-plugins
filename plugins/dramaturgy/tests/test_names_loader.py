"""Loading the name lists: what a file turns into and where it is read from."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from pathlib import Path

import pytest
from dramakit.errors import DataFileError, DramaError
from dramakit.names import NameSet
from dramakit.names_loader import DEFAULT_PATH, load_names, parse_names
from name_docs import SOURCE, Json, name_list, only_names_of

NamesJson = Callable[[], Json]


class TestParseNames:
    def test_the_set_is_named_by_the_file(self, names_json: NamesJson) -> None:
        names = parse_names(names_json(), SOURCE)
        assert (names.id, names.what) == (
            "llm_defaults.en",
            "Names that models choose again and again.",
        )

    def test_a_list_keeps_its_names_statement_and_sources(self, names_json: NamesJson) -> None:
        item = parse_names(names_json(), SOURCE).get("story_prompts")
        assert (item.what, item.given, item.family, item.full, len(item.evidence)) == (
            "Names found in many stories.",
            ("Elias", "Mara"),
            ("Voss",),
            ("Elara Voss",),
            1,
        )

    def test_a_kind_the_file_leaves_out_is_empty(self, names_json: NamesJson) -> None:
        item = parse_names(names_json(), SOURCE).get("app_runs")
        assert (item.given, item.family, item.full) == (("Lyra",), (), ())

    @pytest.mark.parametrize(
        ("kept", "name"), [("given", "Elias"), ("family", "Voss"), ("full", "Elara Voss")]
    )
    def test_a_list_may_leave_out_any_kind_of_name(
        self, names_json: NamesJson, kept: str, name: str
    ) -> None:
        data = names_json()
        only_names_of(name_list(data, "story_prompts"), kept, name)
        parsed = parse_names(data, SOURCE).get("story_prompts")
        assert {"given": parsed.given, "family": parsed.family, "full": parsed.full} == {
            "given": (),
            "family": (),
            "full": (),
        } | {kept: (name,)}

    def test_the_lists_keep_the_order_of_the_file(self, names_json: NamesJson) -> None:
        data = names_json()
        data["lists"].reverse()
        assert [item.id for item in parse_names(data, SOURCE).lists] == [
            "app_runs",
            "story_prompts",
        ]

    def test_the_source_of_an_evidence_entry_is_kept(self, names_json: NamesJson) -> None:
        item = parse_names(names_json(), SOURCE).get("app_runs")
        assert item.evidence[0].source == "https://example.org/names"

    def test_the_rows_name_each_list_under_the_set(self, small_names: NameSet) -> None:
        assert [row_id for row_id, _ in small_names.rows()] == [
            "llm_defaults.en/story_prompts",
            "llm_defaults.en/app_runs",
        ]


class TestLoadFile:
    @staticmethod
    def write(folder: Path, data: object) -> Path:
        path = folder / "names.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_the_file_at_the_path_is_read(self, tmp_path: Path, names_json: NamesJson) -> None:
        assert load_names(self.write(tmp_path, names_json())).id == "llm_defaults.en"

    def test_the_load_is_logged_with_the_count_of_lists(
        self, tmp_path: Path, names_json: NamesJson, caplog: pytest.LogCaptureFixture
    ) -> None:
        path = self.write(tmp_path, names_json())
        with caplog.at_level(logging.INFO, logger="dramakit.names_loader"):
            load_names(path)
        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (logging.INFO, f"loaded 2 name lists for en from {path}")
        ]

    def test_a_missing_file_is_refused_with_its_path(self, tmp_path: Path) -> None:
        missing = tmp_path / "none.json"
        with pytest.raises(DataFileError, match=re.escape(str(missing))):
            load_names(missing)

    def test_a_file_that_is_not_json_is_refused_with_its_path(self, tmp_path: Path) -> None:
        path = tmp_path / "bad.json"
        path.write_text("{not json", encoding="utf-8")
        with pytest.raises(DataFileError, match=r"the names file .*bad\.json is not valid JSON"):
            load_names(path)

    def test_a_faulty_file_is_refused_with_its_path(
        self, tmp_path: Path, names_json: NamesJson
    ) -> None:
        data = names_json()
        del data["language"]
        path = self.write(tmp_path, data)
        with pytest.raises(DataFileError, match=re.escape(str(path)) + ".*missing"):
            load_names(path)

    def test_a_load_error_is_a_drama_error(self, tmp_path: Path) -> None:
        with pytest.raises(DramaError):
            load_names(tmp_path / "none.json")

    def test_the_shipped_file_sits_in_the_data_of_the_plugin(self) -> None:
        assert (DEFAULT_PATH.parent.name, DEFAULT_PATH.name) == ("data", "names.json")


class TestShippedNames:
    def test_the_shipped_names_load(self, shipped_names: NameSet) -> None:
        assert shipped_names.id == "llm_defaults.en"

    def test_a_list_of_the_file_can_be_edited_by_name(self, names_json: NamesJson) -> None:
        assert name_list(names_json(), "app_runs")["given"] == ["Lyra"]
