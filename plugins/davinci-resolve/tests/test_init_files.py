"""The JSON files dvr-init changes: read strictly, merged without loss, written with a backup."""

from __future__ import annotations

import json
import os
import re
import stat
from pathlib import Path
from typing import Any

import pytest
from dvrkit.init_files import (
    DIGEST_LENGTH,
    SettingsError,
    append_missing,
    digest,
    dump_object,
    load_object,
    unified_diff,
    write_with_backup,
)

SOURCE = Path("/work/reel/.claude/settings.json")
ALLOW = ("permissions", "allow")
STAMP = "20261019T091200Z"


class TestLoadObject:
    def test_a_missing_file_is_an_empty_object(self) -> None:
        assert load_object(None, SOURCE) == {}

    @pytest.mark.parametrize("blank", ["", "  ", "\n\n"])
    def test_a_blank_file_is_an_empty_object_because_nothing_in_it_can_be_lost(
        self, blank: str
    ) -> None:
        assert load_object(blank, SOURCE) == {}

    def test_an_object_comes_back_in_the_order_of_the_file(self) -> None:
        loaded = load_object('{"b": 1, "a": {"y": 2, "x": 3}}', SOURCE)
        assert list(loaded) == ["b", "a"]
        assert list(loaded["a"]) == ["y", "x"]

    @pytest.mark.parametrize(
        "text",
        ["{not json", '{"a": 1,}', "// note\n{}", "﻿{}", '{"a": 1', "[" * 100_000],
        ids=["garbage", "trailing comma", "comment", "byte order mark", "cut off", "too deep"],
    )
    def test_text_that_is_not_json_names_the_file(self, text: str) -> None:
        with pytest.raises(SettingsError, match=rf"^{re.escape(str(SOURCE))} is not valid JSON"):
            load_object(text, SOURCE)

    @pytest.mark.parametrize(
        ("text", "reason"),
        [
            ('{"a": NaN}', "NaN is not a finite JSON number"),
            ('{"a": [-Infinity]}', "-Infinity is not a finite JSON number"),
            ('{"a": 1e999}', "1e999 is not a finite JSON number"),
            ("[" * 100_000, "the text is nested too deeply to read"),
        ],
        ids=["NaN", "negative Infinity", "number past a float", "too deep"],
    )
    def test_what_the_stock_parser_takes_but_json_does_not_say_has_it_wrong(
        self, text: str, reason: str
    ) -> None:
        with pytest.raises(SettingsError) as caught:
            load_object(text, SOURCE)

        assert str(caught.value) == f"{SOURCE} is not valid JSON: {reason}"

    @pytest.mark.parametrize("text", ["[]", '"text"', "7", "null", "true"])
    def test_json_that_is_not_an_object_is_refused(self, text: str) -> None:
        with pytest.raises(SettingsError, match=r"does not hold a JSON object"):
            load_object(text, SOURCE)

    @pytest.mark.parametrize(
        ("text", "key"),
        [
            ('{"a": 1, "a": 2}', "a"),
            ('{"outer": {"b": 1, "b": 2}}', "b"),
            ('{"list": [{"k": 1, "k": 1}]}', "k"),
        ],
    )
    def test_a_repeated_key_is_refused_because_a_rewrite_would_drop_one_of_them(
        self, text: str, key: str
    ) -> None:
        with pytest.raises(SettingsError) as caught:
            load_object(text, SOURCE)

        assert str(caught.value) == f"{SOURCE} repeats the key {key!r}"


class TestDumpObject:
    def test_two_space_indent_with_a_final_newline_and_the_order_kept(self) -> None:
        assert dump_object({"b": [1], "a": {"x": True}}) == (
            '{\n  "b": [\n    1\n  ],\n  "a": {\n    "x": true\n  }\n}\n'
        )

    def test_text_is_not_turned_into_escapes(self) -> None:
        assert "Ünï ✓" in dump_object({"name": "Ünï ✓"})

    def test_what_is_dumped_loads_back_to_the_same_object(self) -> None:
        data = {"permissions": {"allow": ["a", "b"]}, "model": "x", "n": [1, 2.5, None]}
        assert load_object(dump_object(data), SOURCE) == data


class TestAppendMissing:
    def test_a_file_without_the_list_gets_it_with_every_value(self) -> None:
        merged = append_missing({}, ALLOW, ["a", "b"], SOURCE)
        assert merged == {"permissions": {"allow": ["a", "b"]}}

    def test_new_values_go_to_the_end_in_the_order_given(self) -> None:
        merged = append_missing({"permissions": {"allow": ["x", "y"]}}, ALLOW, ["b", "a"], SOURCE)
        assert merged["permissions"]["allow"] == ["x", "y", "b", "a"]

    def test_a_value_already_there_is_not_added_again(self) -> None:
        merged = append_missing({"permissions": {"allow": ["a", "x"]}}, ALLOW, ["a", "b"], SOURCE)
        assert merged["permissions"]["allow"] == ["a", "x", "b"]

    def test_a_value_repeated_in_the_request_is_added_once(self) -> None:
        assert append_missing({}, ALLOW, ["a", "a"], SOURCE)["permissions"]["allow"] == ["a"]

    def test_nothing_missing_changes_nothing_and_creates_no_keys(self) -> None:
        data: dict[str, Any] = {"model": "x"}
        assert append_missing(data, ALLOW, [], SOURCE) == data
        present = {"permissions": {"allow": ["a"]}}
        assert append_missing(present, ALLOW, ["a"], SOURCE) == present

    def test_everything_else_in_the_file_stays_where_it_was(self) -> None:
        data = {
            "model": "opus",
            "permissions": {"deny": ["d"], "allow": ["a"], "ask": ["k"]},
            "hooks": {"SessionStart": [{"hooks": []}]},
        }

        merged = append_missing(data, ALLOW, ["b"], SOURCE)

        assert list(merged) == ["model", "permissions", "hooks"]
        assert list(merged["permissions"]) == ["deny", "allow", "ask"]
        assert merged["permissions"]["deny"] == ["d"]
        assert merged["hooks"] == data["hooks"]

    def test_entries_of_the_list_that_are_not_strings_are_kept(self) -> None:
        entries = [1, None, {"tool": "x"}, ["nested"], "a"]
        merged = append_missing({"permissions": {"allow": entries}}, ALLOW, ["b"], SOURCE)
        assert merged["permissions"]["allow"] == [*entries, "b"]

    def test_the_given_object_is_not_changed(self) -> None:
        data = {"permissions": {"allow": ["a"]}}
        append_missing(data, ALLOW, ["b"], SOURCE)
        assert data == {"permissions": {"allow": ["a"]}}

    def test_a_list_at_the_top_level_works_the_same(self) -> None:
        merged = append_missing({"render_roots": ["/a"]}, ("render_roots",), ["/b"], SOURCE)
        assert merged == {"render_roots": ["/a", "/b"]}

    @pytest.mark.parametrize(
        ("data", "problem"),
        [
            ({"permissions": []}, "permissions must be a JSON object"),
            ({"permissions": "all"}, "permissions must be a JSON object"),
            ({"permissions": None}, "permissions must be a JSON object"),
            ({"permissions": {"allow": "Bash"}}, "permissions.allow must be a JSON list"),
            ({"permissions": {"allow": None}}, "permissions.allow must be a JSON list"),
            ({"permissions": {"allow": {"a": 1}}}, "permissions.allow must be a JSON list"),
        ],
    )
    def test_a_part_of_the_wrong_shape_is_refused_instead_of_replaced(
        self, data: dict[str, Any], problem: str
    ) -> None:
        with pytest.raises(
            SettingsError, match=rf"^{re.escape(str(SOURCE))}: {re.escape(problem)}"
        ):
            append_missing(data, ALLOW, ["a"], SOURCE)

    def test_a_shape_problem_is_reported_even_when_nothing_would_be_added(self) -> None:
        with pytest.raises(SettingsError, match=r"must be a JSON list"):
            append_missing({"permissions": {"allow": "x"}}, ALLOW, [], SOURCE)

    @pytest.mark.parametrize("value", ["", "  ", 7])
    def test_a_value_that_is_not_a_filled_string_is_a_programming_error(self, value: Any) -> None:  # noqa: ANN401
        with pytest.raises(ValueError, match=r"^values must be non-empty strings"):
            append_missing({}, ALLOW, [value], SOURCE)

    def test_a_path_of_keys_is_required(self) -> None:
        with pytest.raises(ValueError, match=r"^keys must name a list"):
            append_missing({}, (), ["a"], SOURCE)


class TestDigest:
    def test_it_is_a_short_hex_string(self) -> None:
        assert re.fullmatch(rf"[0-9a-f]{{{DIGEST_LENGTH}}}", digest("config", SOURCE, "text"))

    def test_the_same_proposal_gives_the_same_digest(self) -> None:
        assert digest("config", SOURCE, "text") == digest("config", SOURCE, "text")

    @pytest.mark.parametrize(
        ("item", "path", "text"),
        [
            ("permissions", SOURCE, "text"),
            ("config", Path("/work/other/settings.json"), "text"),
            ("config", SOURCE, "text "),
        ],
        ids=["item", "path", "text"],
    )
    def test_any_part_of_the_proposal_changes_it(self, item: str, path: Path, text: str) -> None:
        assert digest(item, path, text) != digest("config", SOURCE, "text")

    def test_parts_cannot_be_shifted_into_each_other(self) -> None:
        assert digest("a", Path("/b"), "c") != digest("a", Path("/"), "bc")


class TestUnifiedDiff:
    def test_a_new_file_is_a_diff_against_nothing(self) -> None:
        shown = unified_diff(SOURCE, None, '{\n  "a": 1\n}\n').splitlines()
        assert shown[:2] == ["--- /dev/null", f"+++ {SOURCE} (proposed)"]
        assert '+  "a": 1' in shown

    def test_a_change_shows_the_old_and_the_new_line(self) -> None:
        shown = unified_diff(SOURCE, '{\n  "a": 1\n}\n', '{\n  "a": 2\n}\n').splitlines()
        assert shown[:2] == [f"--- {SOURCE} (current)", f"+++ {SOURCE} (proposed)"]
        assert '-  "a": 1' in shown
        assert '+  "a": 2' in shown

    def test_no_change_is_no_diff(self) -> None:
        assert unified_diff(SOURCE, "same\n", "same\n") == ""

    def test_a_missing_final_newline_does_not_glue_lines_together(self) -> None:
        shown = unified_diff(SOURCE, "a", "a\nb\n").splitlines()
        assert shown[3:] == ["-a", "+a", "+b"]


class TestWriteWithBackup:
    def test_a_new_file_is_created_with_its_folders_and_needs_no_backup(
        self, tmp_path: Path
    ) -> None:
        target = tmp_path / "config" / "davinci-resolve" / "config.json"

        backup = write_with_backup(target, '{"a": "Ünï"}\n', STAMP)

        assert backup is None
        assert target.read_text(encoding="utf-8") == '{"a": "Ünï"}\n'
        assert sorted(p.name for p in target.parent.iterdir()) == ["config.json"]

    def test_an_existing_file_is_copied_aside_before_it_is_replaced(self, tmp_path: Path) -> None:
        target = tmp_path / "settings.json"
        target.write_text("old\n")

        backup = write_with_backup(target, "new\n", STAMP)

        assert backup == tmp_path / f"settings.json.bak-{STAMP}"
        assert backup.read_text() == "old\n"
        assert target.read_text() == "new\n"

    def test_a_backup_name_that_is_taken_is_never_overwritten(self, tmp_path: Path) -> None:
        target = tmp_path / "settings.json"
        taken = tmp_path / f"settings.json.bak-{STAMP}"
        taken.write_text("earlier backup\n")
        target.write_text("old\n")

        backup = write_with_backup(target, "new\n", STAMP)

        assert backup == tmp_path / f"settings.json.bak-{STAMP}-1"
        assert taken.read_text() == "earlier backup\n"
        assert backup.read_text() == "old\n"

    def test_the_mode_of_the_old_file_is_kept(self, tmp_path: Path) -> None:
        target = tmp_path / "settings.json"
        target.write_text("old\n")
        target.chmod(0o640)

        write_with_backup(target, "new\n", STAMP)

        assert stat.S_IMODE(target.stat().st_mode) == 0o640

    def test_a_linked_file_stays_a_link_and_its_target_is_the_one_changed(
        self, tmp_path: Path
    ) -> None:
        dotfiles = tmp_path / "dotfiles"
        dotfiles.mkdir()
        real = dotfiles / "settings.json"
        real.write_text("old\n")
        link = tmp_path / "settings.json"
        link.symlink_to(real)

        backup = write_with_backup(link, "new\n", STAMP)

        assert link.is_symlink()
        assert real.read_text() == "new\n"
        assert backup == dotfiles / f"settings.json.bak-{STAMP}"

    def test_the_backup_keeps_the_times_of_the_file_it_copies(self, tmp_path: Path) -> None:
        target = tmp_path / "settings.json"
        target.write_text("old\n")
        os.utime(target, (1_700_000_000, 1_700_000_000))

        backup = write_with_backup(target, "new\n", STAMP)

        assert backup is not None
        assert backup.stat().st_mtime == 1_700_000_000

    def test_when_every_backup_name_is_taken_nothing_is_written(self, tmp_path: Path) -> None:
        target = tmp_path / "settings.json"
        target.write_text("old\n")
        for attempt in range(100):
            suffix = "" if attempt == 0 else f"-{attempt}"
            (tmp_path / f"settings.json.bak-{STAMP}{suffix}").write_text("earlier\n")

        with pytest.raises(FileExistsError, match=r"100 backups named settings.json.bak-"):
            write_with_backup(target, "new\n", STAMP)

        assert target.read_text() == "old\n"

    def test_a_failure_after_the_temporary_file_exists_removes_it(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        target = tmp_path / "settings.json"
        target.write_text("old\n")

        def refuse(source: object, destination: object) -> None:
            raise OSError("cannot replace")

        monkeypatch.setattr(os, "replace", refuse)

        with pytest.raises(OSError, match=r"cannot replace"):
            write_with_backup(target, "new\n", STAMP)

        assert target.read_text() == "old\n"
        assert sorted(p.name for p in tmp_path.iterdir()) == [
            "settings.json",
            f"settings.json.bak-{STAMP}",
        ]

    def test_no_temporary_file_is_left_behind(self, tmp_path: Path) -> None:
        target = tmp_path / "settings.json"
        target.write_text("old\n")

        write_with_backup(target, "new\n", STAMP)

        assert sorted(p.name for p in tmp_path.iterdir()) == [
            "settings.json",
            f"settings.json.bak-{STAMP}",
        ]

    @pytest.mark.skipif(os.geteuid() == 0, reason="root writes into read-only folders")
    def test_a_write_that_fails_leaves_the_old_file_and_no_temporary_file(
        self, tmp_path: Path
    ) -> None:
        folder = tmp_path / "locked"
        folder.mkdir()
        target = folder / "settings.json"
        target.write_text("old\n")
        folder.chmod(0o500)
        try:
            with pytest.raises(PermissionError):
                write_with_backup(target, "new\n", STAMP)
        finally:
            folder.chmod(0o700)

        assert target.read_text() == "old\n"
        assert sorted(p.name for p in folder.iterdir()) == ["settings.json"]

    def test_a_folder_in_the_place_of_the_file_is_an_error_and_stays_untouched(
        self, tmp_path: Path
    ) -> None:
        target = tmp_path / "settings.json"
        target.mkdir()

        with pytest.raises(OSError, match=r"settings.json"):
            write_with_backup(target, "new\n", STAMP)

        assert target.is_dir()

    def test_a_relative_path_is_refused(self) -> None:
        with pytest.raises(ValueError, match=r"^path must be absolute"):
            write_with_backup(Path("settings.json"), "x", STAMP)

    @pytest.mark.parametrize("stamp", ["", "../x", "a b", "a/b", "é"])
    def test_a_stamp_that_could_not_be_part_of_a_file_name_is_refused(
        self, tmp_path: Path, stamp: str
    ) -> None:
        with pytest.raises(ValueError, match=r"^stamp must be letters, digits and dashes"):
            write_with_backup(tmp_path / "settings.json", "x", stamp)

        assert list(tmp_path.iterdir()) == []

    def test_the_written_file_is_valid_json_when_the_text_is(self, tmp_path: Path) -> None:
        target = tmp_path / "settings.json"

        write_with_backup(target, dump_object({"permissions": {"allow": ["a"]}}), STAMP)

        assert json.loads(target.read_text()) == {"permissions": {"allow": ["a"]}}
