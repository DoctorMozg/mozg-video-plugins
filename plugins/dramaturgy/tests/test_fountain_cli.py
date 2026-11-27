"""The `fountain` command: the faults of a script as a skill reads them, and a printed layout."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from dramakit import fountain_cli
from dramakit.cli import EXIT_FAILED, EXIT_OK, EXIT_USAGE
from dramakit.fountain_cli import read_script
from dramakit.rules import Mode, Rule, RuleRegistry, Tier
from dramakit.rules_loader import RegistrySource
from jsonschema import Draft202012Validator

Run = Callable[..., tuple[int, str, str]]
WriteScript = Callable[..., str]
MakeRule = Callable[..., Rule]
MakeRegistry = Callable[..., RuleRegistry]

CLEAN = "INT. PIER - DAY\n\nMara waits.\n"
WITH_ERROR = "INT. PIER - DAY\n\n[[a note]]\n\nMara waits.\n"
WITH_WARNING = "INT. PIER - DAY\n\nThe camera pans left.\n"
WITH_BOTH = "INT. PIER - DAY\n\nThe camera pans left. [[a note]]\n"

CAMERA_LISTING = """\
pier.fountain:3  warning  SCR-004  An action line gives a camera direction: "camera pans"
    checked: pier.fountain: an action line names no shot, move or lens
    fix (creative): Say what is in the scene and how it moves; the shot list chooses the camera.
1 finding: 0 errors, 1 warning, 0 info
"""


@pytest.fixture
def write_script(tmp_path: Path) -> WriteScript:
    """Puts bytes or text into a file of the temporary folder and gives the path to it."""

    def write(content: str | bytes, name: str = "pier.fountain") -> str:
        path = tmp_path / name
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
        return str(path)

    return write


@pytest.fixture
def run_fountain(run_dramakit: Run, shipped_registry: RuleRegistry) -> Run:
    """Runs `dramakit fountain ...` against the shipped rules unless another registry is given."""

    def run(*argv: str, load: RegistrySource | None = None) -> tuple[int, str, str]:
        return run_dramakit("fountain", *argv, load=load or (lambda: shipped_registry))

    return run


@pytest.fixture
def finding_validator(package_schema: dict[str, Any]) -> Draft202012Validator:
    return Draft202012Validator({"$ref": "#/$defs/finding", "$defs": package_schema["$defs"]})


class TestLintText:
    def test_a_clean_script_says_so_and_does_not_fail(
        self, run_fountain: Run, write_script: WriteScript
    ) -> None:
        assert run_fountain("lint", write_script(CLEAN)) == (EXIT_OK, "no findings\n", "")

    def test_a_finding_shows_where_what_was_checked_and_how_to_fix_it(
        self, run_fountain: Run, write_script: WriteScript
    ) -> None:
        assert run_fountain("lint", write_script(WITH_WARNING)) == (EXIT_OK, CAMERA_LISTING, "")

    def test_the_findings_come_down_the_script_and_the_rule_id_orders_one_line(
        self, run_fountain: Run, write_script: WriteScript
    ) -> None:
        text = f'{WITH_BOTH}\nJoe says "hello there".\nMara feels sad.\n'

        _, out, _ = run_fountain("lint", write_script(text), "--json")

        found = json.loads(out)["findings"]
        assert [(finding["rule"], finding["path"]) for finding in found] == [
            ("SCR-002", "pier.fountain:3"),
            ("SCR-004", "pier.fountain:3"),
            ("DLG-012", "pier.fountain:5"),
            ("SCR-003", "pier.fountain:6"),
        ]

    def test_a_place_is_the_name_of_the_file_and_not_its_folder(
        self, run_fountain: Run, write_script: WriteScript
    ) -> None:
        _, out, _ = run_fountain("lint", write_script(WITH_WARNING, "harbour.fountain"))

        assert out.startswith("harbour.fountain:3  warning  SCR-004  ")

    def test_a_name_with_control_characters_cannot_steer_the_terminal(
        self, run_fountain: Run, write_script: WriteScript
    ) -> None:
        _, out, _ = run_fountain("lint", write_script(WITH_WARNING, "a\x1b[31mb.fountain"))

        assert "\x1b" not in out

    @pytest.mark.parametrize(
        ("text", "strict", "status"),
        [
            (CLEAN, False, EXIT_OK),
            (CLEAN, True, EXIT_OK),
            (WITH_WARNING, False, EXIT_OK),
            (WITH_WARNING, True, EXIT_FAILED),
            (WITH_ERROR, False, EXIT_FAILED),
            (WITH_ERROR, True, EXIT_FAILED),
            (WITH_BOTH, False, EXIT_FAILED),
        ],
        ids=["clean", "clean-strict", "warning", "warning-strict", "error", "error-strict", "both"],
    )
    def test_an_error_fails_and_a_warning_fails_only_with_strict(
        self, run_fountain: Run, write_script: WriteScript, text: str, strict: bool, status: int
    ) -> None:
        flags = ["--strict"] if strict else []

        assert run_fountain("lint", write_script(text), *flags)[0] == status

    def test_an_empty_file_is_an_error_of_the_parse_rule(
        self, run_fountain: Run, write_script: WriteScript
    ) -> None:
        status, out, _ = run_fountain("lint", write_script(""))

        assert (status, out.startswith("pier.fountain  error  SCR-001  ")) == (EXIT_FAILED, True)

    def test_a_byte_order_mark_and_windows_line_breaks_are_no_fault(
        self, run_fountain: Run, write_script: WriteScript
    ) -> None:
        data = b"\xef\xbb\xbfINT. PIER - DAY\r\n\r\nMara waits.\r\n"

        assert run_fountain("lint", write_script(data)) == (EXIT_OK, "no findings\n", "")


class TestLintJson:
    def test_the_report_names_the_file_counts_the_words_and_lists_the_findings(
        self, run_fountain: Run, write_script: WriteScript
    ) -> None:
        status, out, err = run_fountain("lint", write_script(WITH_BOTH), "--json")

        report = json.loads(out)
        assert (status, err) == (EXIT_FAILED, "")
        assert list(report) == ["source", "words", "findings", "summary"]
        assert (report["source"], report["words"]) == ("pier.fountain", len(WITH_BOTH.split()))
        assert [finding["rule"] for finding in report["findings"]] == ["SCR-002", "SCR-004"]
        assert report["summary"] == {"errors": 1, "warnings": 1, "info": 0, "blocking": 1}

    def test_a_finding_is_the_finding_object_of_the_package(
        self,
        run_fountain: Run,
        write_script: WriteScript,
        finding_validator: Draft202012Validator,
    ) -> None:
        _, out, _ = run_fountain("lint", write_script(WITH_BOTH), "--json")

        findings = json.loads(out)["findings"]
        assert [list(finding_validator.iter_errors(finding)) for finding in findings] == [[], []]

    def test_a_clean_script_has_no_findings_and_four_zeros(
        self, run_fountain: Run, write_script: WriteScript
    ) -> None:
        _, out, _ = run_fountain("lint", write_script(CLEAN), "--json")

        assert json.loads(out)["findings"] == []
        assert json.loads(out)["summary"] == {"errors": 0, "warnings": 0, "info": 0, "blocking": 0}

    def test_the_report_is_indented_and_ends_with_a_line_break(
        self, run_fountain: Run, write_script: WriteScript
    ) -> None:
        _, out, _ = run_fountain("lint", write_script(CLEAN), "--json")

        assert (out.startswith('{\n  "source": "pier.fountain",\n'), out.endswith("}\n")) == (
            True,
            True,
        )

    def test_the_status_is_that_of_the_text_form(
        self, run_fountain: Run, write_script: WriteScript
    ) -> None:
        path = write_script(WITH_WARNING)

        assert [run_fountain("lint", path, *flags)[0] for flags in (["--json"], ["--strict"])] == [
            EXIT_OK,
            EXIT_FAILED,
        ]


class TestLintMode:
    @pytest.fixture
    def only_generated(self, make_rule: MakeRule, make_registry: MakeRegistry) -> RegistrySource:
        rule = make_rule(tier=Tier.CRAFT, check="fountain.camera_words", modes=(Mode.GENERATED,))
        registry = make_registry(rules=(rule,))
        return lambda: registry

    @pytest.mark.parametrize(
        ("flags", "found"),
        [
            ([], 1),
            (["--mode", "generated"], 1),
            (["--mode", "footage"], 0),
            (["--mode", "mixed"], 0),
        ],
    )
    def test_a_rule_of_one_mode_is_skipped_for_the_others(
        self,
        run_fountain: Run,
        write_script: WriteScript,
        only_generated: RegistrySource,
        flags: list[str],
        found: int,
    ) -> None:
        _, out, _ = run_fountain(
            "lint", write_script(WITH_WARNING), *flags, "--json", load=only_generated
        )

        assert len(json.loads(out)["findings"]) == found

    def test_a_mode_that_does_not_exist_is_refused_by_the_parser(
        self, run_fountain: Run, write_script: WriteScript
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            run_fountain("lint", write_script(CLEAN), "--mode", "live")

        assert stop.value.code == EXIT_USAGE


class TestRefusals:
    def test_an_action_is_required(self, run_fountain: Run) -> None:
        with pytest.raises(SystemExit) as stop:
            run_fountain()

        assert stop.value.code == EXIT_USAGE

    def test_the_largest_script_is_a_megabyte(self) -> None:
        assert fountain_cli.MAX_SCRIPT_BYTES == 1_000_000

    def test_a_file_that_is_not_there(self, run_fountain: Run, tmp_path: Path) -> None:
        status, out, err = run_fountain("lint", str(tmp_path / "missing.fountain"))

        assert (status, out) == (EXIT_USAGE, "")
        assert err.startswith("dramakit: script file not found: ")

    def test_a_folder_is_not_a_script(self, run_fountain: Run, tmp_path: Path) -> None:
        status, _, err = run_fountain("lint", str(tmp_path))

        assert (status, "script file is not a file: " in err) == (EXIT_USAGE, True)

    def test_text_that_is_not_utf8(self, run_fountain: Run, write_script: WriteScript) -> None:
        data = b"INT. PIER\n\nMara \xff waits."

        status, out, err = run_fountain("lint", write_script(data))

        assert (status, out) == (EXIT_USAGE, "")
        bad_byte = data.index(b"\xff")
        assert f"is not UTF-8 text: invalid start byte at byte {bad_byte}" in err

    def test_a_file_larger_than_the_limit(
        self, run_fountain: Run, write_script: WriteScript, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(fountain_cli, "MAX_SCRIPT_BYTES", 10)

        status, out, err = run_fountain("lint", write_script(CLEAN))

        assert (status, out) == (EXIT_USAGE, "")
        assert "script file is larger than 10 bytes: " in err

    def test_a_file_of_exactly_the_limit_is_read(
        self, run_fountain: Run, write_script: WriteScript, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(fountain_cli, "MAX_SCRIPT_BYTES", len(CLEAN))

        assert run_fountain("lint", write_script(CLEAN))[0] == EXIT_OK

    def test_a_registry_that_does_not_load(
        self,
        run_fountain: Run,
        write_script: WriteScript,
        broken_load: RegistrySource,
    ) -> None:
        status, out, err = run_fountain("lint", write_script(CLEAN), load=broken_load)

        assert (status, out) == (EXIT_USAGE, "")
        assert err == "dramakit: the rules registry is broken: rules[0] has no statement\n"


class TestFormat:
    def test_a_script_is_printed_in_the_plain_layout(
        self, run_fountain: Run, write_script: WriteScript
    ) -> None:
        text = "INT. PIER - DAY\n\n\n\nMara waits.\n\n\nJOE\nHello there.\n"

        assert run_fountain("format", write_script(text)) == (
            EXIT_OK,
            "INT. PIER - DAY\n\nMara waits.\n\nJOE\nHello there.\n",
            "",
        )

    def test_the_layout_printed_is_a_layout_that_prints_as_itself(
        self, run_fountain: Run, write_script: WriteScript
    ) -> None:
        _, once, _ = run_fountain(
            "format", write_script("Title: Pier\n\n\nINT. PIER\n\n\nMara waits.")
        )
        _, twice, _ = run_fountain("format", write_script(once, "again.fountain"))

        assert twice == once

    def test_the_file_is_never_changed(self, run_fountain: Run, write_script: WriteScript) -> None:
        path = write_script("INT. PIER - DAY\n\n\n\nMara waits.   \n")
        before = Path(path).read_bytes()

        run_fountain("format", path)

        assert Path(path).read_bytes() == before

    @pytest.mark.parametrize(
        ("text", "left_out"),
        [
            ("Mara waits. [[a note]]", "1 note"),
            ("/* gone */\n\nMara waits.", "1 boneyard"),
            ("[[one]] [[two]]\n\nMara waits.", "2 notes"),
            ("[[one]] /* gone */\n\nMara waits.", "1 note and 1 boneyard"),
        ],
    )
    def test_notes_and_boneyards_left_out_are_told_on_the_error_stream(
        self, run_fountain: Run, write_script: WriteScript, text: str, left_out: str
    ) -> None:
        status, out, err = run_fountain("format", write_script(text))

        assert (status, "Mara waits." in out, err) == (
            EXIT_OK,
            True,
            f"note: left out {left_out}, which a written script does not carry\n",
        )

    def test_nothing_left_out_is_not_mentioned(
        self, run_fountain: Run, write_script: WriteScript
    ) -> None:
        assert run_fountain("format", write_script(CLEAN))[2] == ""

    @pytest.mark.parametrize(
        ("text", "problems"),
        [("", "1 problem"), ("Mara waits. [[open", "1 problem"), ("/* open", "2 problems")],
    )
    def test_a_script_that_does_not_read_as_fountain_is_not_written(
        self, run_fountain: Run, write_script: WriteScript, text: str, problems: str
    ) -> None:
        status, out, err = run_fountain("format", write_script(text))

        assert (status, out) == (EXIT_USAGE, "")
        assert err == (
            f"dramakit: pier.fountain does not read as Fountain ({problems}), "
            "so it is not written again; `fountain lint` lists them\n"
        )

    def test_a_file_that_cannot_be_read_is_refused_as_for_lint(
        self, run_fountain: Run, tmp_path: Path
    ) -> None:
        status, _, err = run_fountain("format", str(tmp_path / "missing.fountain"))

        assert (status, err.startswith("dramakit: script file not found: ")) == (EXIT_USAGE, True)


class TestReadScript:
    def test_the_script_is_placed_by_the_name_of_its_file(self, write_script: WriteScript) -> None:
        script = read_script(write_script(CLEAN, "harbour.fountain"))

        assert (script.source, script.words) == ("harbour.fountain", len(CLEAN.split()))

    def test_reading_a_script_is_logged_with_its_size(
        self, write_script: WriteScript, caplog: pytest.LogCaptureFixture
    ) -> None:
        path = write_script(CLEAN)

        with caplog.at_level(logging.INFO, logger="dramakit.fountain_cli"):
            read_script(path)

        assert [record.getMessage() for record in caplog.records] == [
            f"read {path}: {len(CLEAN)} bytes, {len(CLEAN.split())} words"
        ]
