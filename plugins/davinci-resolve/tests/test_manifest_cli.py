"""dvr-manifest check, and the notes and skin commands reached through it: the arguments, what
it prints and the exit status it ends with."""

from __future__ import annotations

import io
import json
import logging
import os
import subprocess
import sys
import tracemalloc
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest
from conform_model_docs import empty_plan, picture_file, project, shot_segment
from dvrkit import manifest as checker_module
from dvrkit import manifest_cli
from dvrkit.manifest_cli import PROG, build_parser, execute, main
from dvrkit.optional import install_text
from dvrkit.strict_json import loads_strict
from manifest_docs import READ_VERSIONS, Doc, fake_sha256, manifest, shot, stem, write_media
from media_files import ClipSpec, make_clip, requires_ffmpeg

SOURCE_FOLDER = Path(manifest_cli.__file__).resolve().parents[1]
# The package is blocked inside the child process, so the run is the same on any machine.
WITHOUT_PACKAGE = (
    "import sys; sys.modules['jsonschema'] = None; "
    "from dvrkit.manifest_cli import main; sys.exit(main(sys.argv[1:]))"
)
FRACTIONAL = (
    "timeline_fps 23.976 is not a whole number, and the conform counts whole non-drop rates only"
)
needs_permissions = pytest.mark.skipif(
    os.geteuid() == 0, reason="root reads files whatever their mode"
)


def clean_manifest() -> Doc:
    return manifest()


def warning_only() -> Doc:
    return manifest(timeline_fps=23.976)


def one_of_each() -> Doc:
    return manifest(shots=[shot("s1", 1), shot("s1", 2)], timeline_fps=23.976)


def write_manifest(folder: Path, document: Doc | str, name: str = "manifest.json") -> Path:
    path = folder / name
    text = document if isinstance(document, str) else json.dumps(document)
    path.write_text(text, encoding="utf-8")
    return path


def run(argv: Sequence[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = execute(build_parser().parse_args(argv), out, err)
    return code, out.getvalue(), err.getvalue()


def check(path: Path | str, *flags: str) -> tuple[int, str, str]:
    return run(["check", str(path), *flags])


def refusal(prog_message: str) -> str:
    return f"{PROG}: {prog_message}\n"


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    project = tmp_path / "project"
    project.mkdir()
    return project


@pytest.fixture
def clean_file(folder: Path) -> Path:
    return write_manifest(folder, clean_manifest())


@pytest.fixture
def recorded_logging(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """Stands in for the logging set-up, so that a test does not reconfigure the real one."""
    calls: list[bool] = []
    monkeypatch.setattr(manifest_cli, "configure_logging", calls.append)
    return calls


class TestExitStatus:
    def test_a_clean_manifest_ends_with_status_zero_and_says_ok(self, clean_file: Path) -> None:
        assert check(clean_file) == (0, "ok\n", "")

    def test_warnings_alone_end_with_status_zero(self, folder: Path) -> None:
        code, out, err = check(write_manifest(folder, warning_only()))

        assert (code, err) == (0, "")
        assert out.splitlines()[0].startswith("warn /project/timeline_fps fractional_fps: ")

    def test_a_failure_ends_with_status_one(self, folder: Path) -> None:
        code, out, err = check(write_manifest(folder, one_of_each()))

        assert (code, err) == (1, "")
        assert "fail /shots/1/shot_id duplicate_id" in out

    def test_a_manifest_of_another_contract_version_ends_with_status_one(
        self, folder: Path
    ) -> None:
        document = manifest()
        document["contract_version"] = "0.5.0"

        assert check(write_manifest(folder, document)) == (
            1,
            "fail /contract_version contract_version: "
            f"manifest says '0.5.0', this checker reads {READ_VERSIONS}\n"
            "demo: 1 fail, 0 warn\n",
            "",
        )

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("", "Expecting value: line 1 column 1 (char 0)"),
            ("{", "Expecting property name enclosed in double quotes: line 1 column 2 (char 1)"),
            ('{"a": 1, "a": 2}', "the key 'a' appears twice in one object"),
            ('{"a": NaN}', "NaN is not a finite JSON number"),
            ("\ufeff{}", "Unexpected UTF-8 BOM (decode using utf-8-sig): line 1 column 1 (char 0)"),
        ],
        ids=["empty file", "cut short", "repeated key", "NaN", "byte order mark"],
    )
    def test_text_that_is_not_json_is_a_finding_and_ends_with_status_one(
        self, folder: Path, text: str, message: str
    ) -> None:
        assert check(write_manifest(folder, text)) == (
            1,
            f"fail <root> json: {message}\n(no manifest id): 1 fail, 0 warn\n",
            "",
        )

    def test_bytes_that_are_no_utf8_are_a_finding_too(self, folder: Path) -> None:
        path = folder / "manifest.json"
        path.write_bytes(b"\xff\xfe{}")

        assert check(path) == (
            1,
            "fail <root> json: the file is not UTF-8 text: invalid start byte at byte 0\n"
            "(no manifest id): 1 fail, 0 warn\n",
            "",
        )

    def test_a_manifest_that_is_not_there_ends_with_status_two_and_the_reason(
        self, folder: Path
    ) -> None:
        gone = folder / "gone.json"

        assert check(gone) == (2, "", refusal(f"manifest not found: {gone}"))

    def test_a_link_to_nothing_is_a_manifest_that_is_not_there(self, folder: Path) -> None:
        link = folder / "link.json"
        link.symlink_to(folder / "gone.json")

        assert check(link) == (2, "", refusal(f"manifest not found: {link}"))

    def test_a_folder_is_not_a_manifest(self, folder: Path) -> None:
        assert check(folder) == (2, "", refusal(f"manifest path is not a file: {folder}"))

    def test_a_pipe_is_refused_and_never_opened(
        self, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pipe = folder / "pipe.json"
        os.mkfifo(pipe)
        # Opening a pipe nobody writes to blocks for good, so a regression must fail fast.
        monkeypatch.setattr(Path, "open", lambda *_, **__: pytest.fail("the pipe was opened"))

        assert check(pipe) == (2, "", refusal(f"manifest path is not a file: {pipe}"))

    @needs_permissions
    def test_a_manifest_that_cannot_be_read_ends_with_status_two(self, clean_file: Path) -> None:
        clean_file.chmod(0)
        try:
            if os.access(clean_file, os.R_OK):
                pytest.skip("the file system does not enforce modes here")
            result = check(clean_file)
        finally:
            clean_file.chmod(0o600)

        assert result == (2, "", refusal(f"cannot read {clean_file}: Permission denied"))

    @needs_permissions
    def test_a_folder_that_cannot_be_entered_ends_with_status_two(self, folder: Path) -> None:
        path = write_manifest(folder, clean_manifest())
        folder.chmod(0)
        try:
            result = check(path)
        finally:
            folder.chmod(0o700)

        assert result[0] == 2
        assert result[1] == ""
        assert "Permission denied" in result[2]

    def test_a_manifest_over_the_size_limit_ends_with_status_two(
        self, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = write_manifest(folder, clean_manifest())
        monkeypatch.setattr(manifest_cli, "MAX_MANIFEST_BYTES", path.stat().st_size - 1)

        assert check(path) == (
            2,
            "",
            refusal(f"manifest is larger than {path.stat().st_size - 1} bytes: {path}"),
        )

    def test_a_manifest_exactly_at_the_size_limit_is_read(
        self, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = write_manifest(folder, clean_manifest())
        monkeypatch.setattr(manifest_cli, "MAX_MANIFEST_BYTES", path.stat().st_size)

        assert check(path) == (0, "ok\n", "")

    def test_the_size_limit_is_thirty_two_mebibytes(self) -> None:
        assert manifest_cli.MAX_MANIFEST_BYTES == 32 * 1024 * 1024

    def test_a_file_far_over_the_limit_is_refused_without_loading_it(
        self, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = folder / "huge.json"
        path.write_bytes(b" " * 3_000_000)
        monkeypatch.setattr(manifest_cli, "MAX_MANIFEST_BYTES", 10)
        tracemalloc.start()
        try:
            code = check(path)[0]
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()

        assert code == 2
        assert peak < 1_000_000

    def test_a_machine_without_the_package_is_told_what_to_install(
        self, clean_file: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setitem(sys.modules, "jsonschema", None)

        assert check(clean_file) == (
            2,
            "",
            refusal(
                "jsonschema is not installed, but checking a manifest against its schema needs "
                f"it; install it with: {install_text('jsonschema')}"
            ),
        )

    def test_a_schema_copy_that_is_missing_ends_with_status_two(
        self, clean_file: Path, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(checker_module, "SCHEMA_PATH", folder / "no-such-schema.json")

        code, out, err = check(clean_file)

        assert (code, out) == (2, "")
        assert err.startswith(f"{PROG}: ")
        assert "no-such-schema.json" in err

    def test_a_schema_copy_that_is_damaged_ends_with_status_two(
        self, clean_file: Path, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        damaged = write_manifest(folder, "{", "schema.json")
        monkeypatch.setattr(checker_module, "SCHEMA_PATH", damaged)

        code, out, err = check(clean_file)

        assert (code, out) == (2, "")
        assert err.startswith(f"{PROG}: Expecting property name")

    def test_the_manifest_is_read_before_the_package_is_needed(
        self, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setitem(sys.modules, "jsonschema", None)
        gone = folder / "gone.json"

        assert check(gone) == (2, "", refusal(f"manifest not found: {gone}"))

    def test_nothing_is_written_next_to_the_manifest(self, folder: Path) -> None:
        path = write_manifest(folder, one_of_each())

        check(path, "--files")

        assert sorted(p.name for p in folder.iterdir()) == ["manifest.json"]


class TestUsage:
    @pytest.mark.parametrize(
        "argv",
        [
            [],
            ["check"],
            ["check", "a.json", "b.json"],
            ["check", "a.json", "--nope"],
            ["--strict", "check", "a.json"],
            ["render", "a.json"],
            ["a.json"],
        ],
        ids=[
            "nothing",
            "no manifest",
            "two manifests",
            "an unknown option",
            "an option before the command",
            "a command that does not exist",
            "no command",
        ],
    )
    def test_a_mistake_in_the_arguments_ends_with_status_two_and_the_usage(
        self, argv: list[str], capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(argv)

        assert stop.value.code == 2
        shown = capsys.readouterr()
        assert shown.out == ""
        assert shown.err.startswith(f"usage: {PROG} ")

    def test_the_tool_is_named_dvr_manifest(
        self, folder: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert check(folder / "gone.json")[2].startswith("dvr-manifest: ")
        with pytest.raises(SystemExit):
            build_parser().parse_args([])
        assert capsys.readouterr().err.startswith("usage: dvr-manifest ")

    def test_the_command_is_required(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit):
            build_parser().parse_args([])

        assert "the following arguments are required: command" in capsys.readouterr().err

    def test_the_help_ends_with_status_zero_and_names_the_options(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setenv("COLUMNS", "1000")
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(["check", "--help"])

        shown = capsys.readouterr()
        assert stop.value.code == 0
        assert shown.err == ""
        text = " ".join(shown.out.split())
        assert text.startswith(f"usage: {PROG} check ")
        for option in ("--files", "--strict", "--json", "-v"):
            assert option in text

    def test_the_options_may_come_before_or_after_the_manifest(self, folder: Path) -> None:
        path = write_manifest(folder, warning_only())

        before = run(["check", "--strict", "--json", str(path)])
        after = run(["check", str(path), "--strict", "--json"])

        assert before == after
        assert before[0] == 1

    def test_the_manifest_may_be_given_by_a_relative_path(
        self, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        write_manifest(folder, clean_manifest())
        monkeypatch.chdir(folder)

        assert check("manifest.json") == (0, "ok\n", "")

    def test_a_folder_and_a_manifest_name_with_spaces_and_unicode_are_fine(
        self, tmp_path: Path
    ) -> None:
        home = tmp_path / "мой проект"
        home.mkdir()

        assert check(write_manifest(home, clean_manifest(), "манифест 1.json")) == (0, "ok\n", "")


class TestTextOutput:
    def test_one_line_for_each_finding_and_then_the_summary(self, folder: Path) -> None:
        assert check(write_manifest(folder, one_of_each())) == (
            1,
            f"warn /project/timeline_fps fractional_fps: {FRACTIONAL}\n"
            "fail /shots/1/shot_id duplicate_id: shot_id 's1' already appears at index 0\n"
            "demo: 1 fail, 1 warn\n",
            "",
        )

    def test_warnings_alone_have_their_summary_too(self, folder: Path) -> None:
        assert check(write_manifest(folder, warning_only())) == (
            0,
            f"warn /project/timeline_fps fractional_fps: {FRACTIONAL}\ndemo: 0 fail, 1 warn\n",
            "",
        )

    def test_the_whole_document_is_shown_as_root(self, folder: Path) -> None:
        document = manifest()
        del document["project"]

        assert check(write_manifest(folder, document))[1] == (
            "fail <root> schema.required: 'project' is a required property\ndemo: 1 fail, 0 warn\n"
        )

    def test_a_manifest_without_an_id_is_named_so_in_the_summary(self, folder: Path) -> None:
        document = manifest()
        del document["manifest_id"]

        assert check(write_manifest(folder, document))[1].splitlines()[-1] == (
            "(no manifest id): 1 fail, 0 warn"
        )

    def test_the_summary_names_the_manifest_even_when_its_id_is_not_valid(
        self, folder: Path
    ) -> None:
        document = manifest()
        document["manifest_id"] = "not valid!"

        assert check(write_manifest(folder, document))[1].splitlines()[-1] == (
            "not valid!: 1 fail, 0 warn"
        )

    def test_an_id_of_control_characters_and_thousands_of_characters_stays_on_one_line(
        self, folder: Path
    ) -> None:
        document = manifest()
        document["manifest_id"] = "bad\nid\x1b[31m" * 1000

        out = check(write_manifest(folder, document))[1]

        summary = out.splitlines()[-1]
        # The id breaks the pattern and the length cap: two findings, then the summary.
        assert len(out.splitlines()) == 3
        assert summary.startswith("bad id?[31mbad id?[31m")
        assert summary.endswith("…: 2 fail, 0 warn")
        assert len(summary) == 80 + len(": 2 fail, 0 warn")

    def test_every_line_is_one_finding_even_when_a_file_name_is_hostile(self, folder: Path) -> None:
        text = "x\ny\x00z\u202e" * 500
        document = manifest(shots=[shot("s1", 1, file="../" + text)])

        out = check(write_manifest(folder, document))[1]

        assert len(out.splitlines()) == 2
        assert out.isprintable() is False
        assert all(line.isprintable() for line in out.splitlines())
        assert max(len(line) for line in out.splitlines()) < 250

    def test_the_findings_come_in_the_order_of_the_report(self, folder: Path) -> None:
        shots = [shot("s1", 1)] + [shot("s1", n) for n in range(2, 13)]

        out = check(write_manifest(folder, manifest(shots=shots)))[1]

        paths = [line.split()[1] for line in out.splitlines()[:-1]]
        assert paths == [f"/shots/{n}/shot_id" for n in range(1, 12)]

    def test_the_output_is_text_ending_in_one_newline_and_nothing_goes_to_stderr(
        self, folder: Path
    ) -> None:
        code, out, err = check(write_manifest(folder, one_of_each()))

        assert out.endswith("\n")
        assert not out.endswith("\n\n")
        assert (code, err) == (1, "")


class TestJsonOutput:
    def test_the_exact_shape_of_the_report(self, folder: Path) -> None:
        assert check(write_manifest(folder, one_of_each()), "--json") == (
            1,
            "{\n"
            '  "manifest_id": "demo",\n'
            '  "ok": false,\n'
            '  "counts": {\n'
            '    "fail": 1,\n'
            '    "warn": 1\n'
            "  },\n"
            '  "findings": [\n'
            "    {\n"
            '      "level": "warn",\n'
            '      "code": "fractional_fps",\n'
            '      "path": "/project/timeline_fps",\n'
            f'      "message": "{FRACTIONAL}"\n'
            "    },\n"
            "    {\n"
            '      "level": "fail",\n'
            '      "code": "duplicate_id",\n'
            '      "path": "/shots/1/shot_id",\n'
            '      "message": "shot_id \'s1\' already appears at index 0"\n'
            "    }\n"
            "  ]\n"
            "}\n",
            "",
        )

    def test_a_clean_manifest_is_ok_with_no_findings(self, clean_file: Path) -> None:
        assert check(clean_file, "--json") == (
            0,
            "{\n"
            '  "manifest_id": "demo",\n'
            '  "ok": true,\n'
            '  "counts": {\n'
            '    "fail": 0,\n'
            '    "warn": 0\n'
            "  },\n"
            '  "findings": []\n'
            "}\n",
            "",
        )

    def test_warnings_alone_are_still_ok(self, folder: Path) -> None:
        code, out, _ = check(write_manifest(folder, warning_only()), "--json")

        report = loads_strict(out)
        assert isinstance(report, dict)
        assert (code, report["ok"], report["counts"]) == (0, True, {"fail": 0, "warn": 1})

    def test_the_output_parses_strictly_and_holds_the_report(self, folder: Path) -> None:
        _, out, _ = check(write_manifest(folder, one_of_each()), "--json")

        report = loads_strict(out)

        assert isinstance(report, dict)
        assert list(report) == ["manifest_id", "ok", "counts", "findings"]
        assert [list(finding) for finding in report["findings"]] == [
            ["level", "code", "path", "message"]
        ] * 2

    def test_text_that_is_not_json_is_reported_in_the_same_shape(self, folder: Path) -> None:
        code, out, err = check(write_manifest(folder, "{"), "--json")

        assert (code, err) == (1, "")
        assert loads_strict(out) == {
            "manifest_id": None,
            "ok": False,
            "counts": {"fail": 1, "warn": 0},
            "findings": [
                {
                    "level": "fail",
                    "code": "json",
                    "path": "",
                    "message": "Expecting property name enclosed in double quotes: "
                    "line 1 column 2 (char 1)",
                }
            ],
        }

    def test_an_id_of_thousands_of_characters_is_cut_here_too(self, folder: Path) -> None:
        document = manifest()
        document["manifest_id"] = "a" * 5000

        report = loads_strict(check(write_manifest(folder, document), "--json")[1])

        assert isinstance(report, dict)
        assert report["manifest_id"] == "a" * 79 + "\u2026"

    def test_the_output_is_plain_ascii_whatever_the_manifest_holds(self, folder: Path) -> None:
        document = manifest(shots=[shot("s1", 1, file="../Привет.mp4")])

        _, out, _ = check(write_manifest(folder, document), "--json")

        assert out.isascii()
        report = loads_strict(out)
        assert isinstance(report, dict)
        assert (
            report["findings"][0]["message"] == "'../Привет.mp4' leaves the media root through '..'"
        )

    def test_a_refusal_prints_nothing_on_stdout(self, folder: Path) -> None:
        code, out, err = check(folder / "gone.json", "--json")

        assert (code, out) == (2, "")
        assert err.startswith(f"{PROG}: manifest not found")

    def test_the_output_ends_in_one_newline(self, clean_file: Path) -> None:
        out = check(clean_file, "--json")[1]

        assert out.endswith("}\n")
        assert not out.endswith("\n\n")


class TestStrict:
    def test_a_warning_fails_the_run_when_asked_to(self, folder: Path) -> None:
        code, out, _ = check(write_manifest(folder, warning_only()), "--strict")

        assert code == 1
        assert out.endswith("demo: 0 fail, 1 warn\n")

    def test_the_json_says_not_ok_for_a_warning_under_strict(self, folder: Path) -> None:
        code, out, _ = check(write_manifest(folder, warning_only()), "--strict", "--json")

        report = loads_strict(out)
        assert isinstance(report, dict)
        assert (code, report["ok"]) == (1, False)

    def test_a_clean_manifest_passes_under_strict(self, clean_file: Path) -> None:
        assert check(clean_file, "--strict") == (0, "ok\n", "")

    def test_a_failure_fails_the_run_with_or_without_it(self, folder: Path) -> None:
        path = write_manifest(folder, one_of_each())

        assert check(path)[0] == 1
        assert check(path, "--strict")[0] == 1

    def test_it_changes_the_status_and_nothing_in_the_output(self, folder: Path) -> None:
        path = write_manifest(folder, warning_only())

        assert check(path)[1:] == check(path, "--strict")[1:]

    def test_it_does_not_turn_a_refusal_into_anything_else(self, folder: Path) -> None:
        assert check(folder / "gone.json", "--strict")[0] == 2


class TestFiles:
    def finished(self, folder: Path, **fields: object) -> Doc:
        """A manifest of one finished shot whose file lies beside it."""
        digest = write_media(folder, "plates/s1.mp4")
        base = {"status": "ok", "file": "plates/s1.mp4", "sha256": digest}
        return manifest(shots=[shot("s1", 1, **{**base, **fields})])

    def test_files_that_are_there_and_unchanged_pass(self, folder: Path) -> None:
        path = write_manifest(folder, self.finished(folder))

        assert check(path, "--files") == (0, "ok\n", "")

    def test_a_missing_file_ends_with_status_one_and_says_where_it_looked(
        self, folder: Path
    ) -> None:
        document = self.finished(folder, file="plates/gone.mp4")

        code, out, err = check(write_manifest(folder, document), "--files")
        line, summary = out.splitlines()
        # The path is clipped when pytest's temp folder is deep, so only its start is pinned.
        shown = line.removeprefix(
            "fail /shots/0/file file_missing: 'plates/gone.mp4' is missing or not a regular file, "
            "looked for "
        )

        assert (code, summary, err) == (1, "demo: 1 fail, 0 warn", "")
        assert f"{folder}/plates/gone.mp4".startswith(shown.removesuffix("…"))
        assert shown != line

    def test_a_changed_file_ends_with_status_one(self, folder: Path) -> None:
        document = self.finished(folder, sha256=fake_sha256("0"))

        code, out, _ = check(write_manifest(folder, document), "--files")

        assert code == 1
        assert out.splitlines()[0].startswith("fail /shots/0/sha256 hash_mismatch: ")

    def test_files_are_left_alone_unless_asked_for(self, folder: Path) -> None:
        document = self.finished(folder, file="plates/gone.mp4")

        assert check(write_manifest(folder, document)) == (0, "ok\n", "")

    def test_relative_files_start_at_the_folder_of_the_manifest_not_at_the_working_folder(
        self, folder: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = write_manifest(folder, self.finished(folder))
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        monkeypatch.chdir(elsewhere)

        assert check(path, "--files") == (0, "ok\n", "")

    def test_a_manifest_given_by_a_bare_name_looks_beside_itself(
        self, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        write_manifest(folder, self.finished(folder))
        monkeypatch.chdir(folder)

        assert check("manifest.json", "--files") == (0, "ok\n", "")

    def test_the_media_root_of_the_project_decides_where_the_files_are(
        self, folder: Path, tmp_path: Path
    ) -> None:
        elsewhere = tmp_path / "media"
        digest = write_media(elsewhere, "s1.mp4")
        document = manifest(
            shots=[shot("s1", 1, status="ok", file="s1.mp4", sha256=digest)],
            media_root=str(elsewhere),
        )

        assert check(write_manifest(folder, document), "--files") == (0, "ok\n", "")

    def test_a_manifest_that_is_wrong_in_shape_gets_no_file_findings(self, folder: Path) -> None:
        document = manifest(shots=[shot("s1", 1, status="ok", file="gone.mp4")])

        code, out, _ = check(write_manifest(folder, document), "--files")

        assert code == 1
        assert "file_missing" not in out
        assert "schema.required" in out

    def test_it_works_with_strict_and_json_together(self, folder: Path) -> None:
        document = self.finished(folder, file="plates/gone.mp4")

        code, out, _ = check(write_manifest(folder, document), "--files", "--strict", "--json")

        report = loads_strict(out)
        assert isinstance(report, dict)
        assert (code, report["ok"], report["counts"]) == (1, False, {"fail": 1, "warn": 0})

    def test_checking_files_changes_nothing_on_disk(self, folder: Path) -> None:
        path = write_manifest(folder, self.finished(folder))
        before = sorted((p, p.stat().st_mtime_ns) for p in folder.rglob("*") if p.is_file())

        check(path, "--files")

        assert sorted((p, p.stat().st_mtime_ns) for p in folder.rglob("*") if p.is_file()) == before

    def test_a_voice_stem_is_checked_like_a_shot(self, folder: Path) -> None:
        document = manifest(stems=[stem("v1", status="ok", file="v1.wav", sha256=fake_sha256("a"))])

        out = check(write_manifest(folder, document), "--files")[1]

        assert out.splitlines()[0].startswith("fail /stems/0/file file_missing: ")


class TestVerbose:
    @pytest.mark.parametrize(
        ("argv", "verbose"),
        [
            (["check", "{path}"], False),
            (["-v", "check", "{path}"], True),
            (["--verbose", "check", "{path}"], True),
            (["check", "{path}", "-v"], True),
            (["check", "-v", "{path}"], True),
            (["check", "{path}", "--verbose"], True),
            (["-v", "check", "{path}", "-v"], True),
        ],
    )
    def test_logging_is_chatty_only_when_asked_to_be_and_from_either_side_of_the_command(
        self,
        clean_file: Path,
        recorded_logging: list[bool],
        argv: list[str],
        verbose: bool,
    ) -> None:
        main([a.replace("{path}", str(clean_file)) for a in argv])

        assert recorded_logging == [verbose]

    def test_bytes_that_are_no_utf8_are_logged_as_a_warning(
        self, folder: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        path = folder / "manifest.json"
        path.write_bytes(b"\xff\xfe{}")

        with caplog.at_level(logging.WARNING, logger="dvrkit.manifest_cli"):
            check(path)

        assert [r.getMessage() for r in caplog.records if r.name == "dvrkit.manifest_cli"] == [
            f"{path} is not UTF-8 text: 'utf-8' codec can't decode byte 0xff in position 0: "
            "invalid start byte"
        ]

    @pytest.mark.parametrize(
        ("flag", "shown"),
        [("--files", "files=True, strict=False"), ("--strict", "files=False, strict=True")],
    )
    def test_the_run_logs_what_it_decided_and_not_each_finding(
        self, folder: Path, caplog: pytest.LogCaptureFixture, flag: str, shown: str
    ) -> None:
        shots = [shot("s1", 1), shot("s1", 2), shot("s1", 3)]
        path = write_manifest(folder, manifest(shots=shots, timeline_fps=23.976))

        with caplog.at_level(logging.INFO, logger="dvrkit.manifest_cli"):
            check(path, flag)

        assert [r.getMessage() for r in caplog.records if r.name == "dvrkit.manifest_cli"] == [
            f"checking {path} ({shown})",
            "2 fail, 1 warn: exit status 1",
        ]


class TestMain:
    def test_it_checks_and_returns_the_exit_status(
        self,
        folder: Path,
        recorded_logging: list[bool],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        path = write_manifest(folder, one_of_each())

        code = main(["check", str(path)])

        shown = capsys.readouterr()
        assert code == 1
        assert shown.out.endswith("demo: 1 fail, 1 warn\n")
        assert shown.err == ""

    def test_a_refusal_goes_to_stderr_and_makes_it_return_two(
        self,
        folder: Path,
        recorded_logging: list[bool],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        gone = folder / "gone.json"

        code = main(["check", str(gone)])

        shown = capsys.readouterr()
        assert (code, shown.out) == (2, "")
        assert shown.err == refusal(f"manifest not found: {gone}")

    def test_the_arguments_default_to_the_command_line(
        self,
        clean_file: Path,
        recorded_logging: list[bool],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setattr("sys.argv", [PROG, "check", str(clean_file)])

        assert main() == 0
        assert capsys.readouterr().out == "ok\n"

    def test_a_standard_output_that_is_no_text_wrapper_gets_the_text_as_it_is(
        self,
        folder: Path,
        recorded_logging: list[bool],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        stream = io.StringIO()
        monkeypatch.setattr(sys, "stdout", stream)

        code = main(["check", str(write_manifest(folder, warning_only()))])

        assert code == 0
        assert stream.getvalue().endswith("demo: 0 fail, 1 warn\n")

    def test_a_usage_mistake_exits_before_anything_is_set_up(
        self, recorded_logging: list[bool]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            main(["check"])

        assert stop.value.code == 2
        assert recorded_logging == []


def run_program(
    *args: str, code: str | None = None, env: Mapping[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """Runs the module in a fresh interpreter, or `code` when the test needs to prepare it."""
    entry = ["-c", code] if code else ["-m", "dvrkit.manifest_cli"]
    child_env = {**os.environ, "PYTHONPATH": str(SOURCE_FOLDER), **(env or {})}
    return subprocess.run(
        [sys.executable, "-B", *entry, *args],
        capture_output=True,
        text=True,
        env=child_env,
        timeout=60,
        check=False,
    )


class TestAsProgram:
    """The module run the way the shell does: no wrapper script stands between."""

    def test_a_clean_manifest_ends_with_status_zero(self, clean_file: Path) -> None:
        done = run_program("check", str(clean_file))

        assert (done.returncode, done.stdout, done.stderr) == (0, "ok\n", "")

    def test_a_failing_manifest_ends_with_status_one_and_prints_its_findings(
        self, folder: Path
    ) -> None:
        done = run_program("check", str(write_manifest(folder, one_of_each())))

        assert done.returncode == 1
        assert done.stdout.splitlines()[-1] == "demo: 1 fail, 1 warn"
        assert done.stderr == ""

    def test_strict_and_json_work_in_the_shell_too(self, folder: Path) -> None:
        done = run_program(
            "check", str(write_manifest(folder, warning_only())), "--strict", "--json"
        )

        report = loads_strict(done.stdout)
        assert isinstance(report, dict)
        assert (done.returncode, report["ok"]) == (1, False)

    def test_a_manifest_that_is_not_there_ends_with_status_two_and_the_reason(
        self, folder: Path
    ) -> None:
        gone = folder / "gone.json"

        done = run_program("check", str(gone))

        assert done.returncode == 2
        assert done.stdout == ""
        assert done.stderr == refusal(f"manifest not found: {gone}")

    def test_files_are_checked_in_the_shell_too(self, folder: Path) -> None:
        document = manifest(
            shots=[shot("s1", 1, status="ok", file="x.mp4", sha256=fake_sha256("a"))]
        )

        done = run_program("check", str(write_manifest(folder, document)), "--files")

        assert done.returncode == 1
        assert " file_missing: " in done.stdout

    def test_a_machine_without_the_package_is_told_what_to_install(
        self, clean_file: Path, folder: Path
    ) -> None:
        done = run_program("check", str(clean_file), code=WITHOUT_PACKAGE)

        assert done.returncode == 2
        assert done.stdout == ""
        assert done.stderr.splitlines() == [
            "ERROR dvrkit.optional: package jsonschema is missing; "
            "checking a manifest against its schema needs it",
            f"{PROG}: jsonschema is not installed, but checking a manifest against its schema "
            f"needs it; install it with: {install_text('jsonschema')}",
        ]
        assert [p.name for p in folder.iterdir()] == ["manifest.json"]

    def test_a_stream_that_cannot_encode_the_text_shows_it_escaped(self, folder: Path) -> None:
        name_in_russian = "../\u041f\u0440\u0438\u0432\u0435\u0442.mp4"
        document = manifest(shots=[shot("s1", 1, file=name_in_russian)])

        done = run_program(
            "check", str(write_manifest(folder, document)), env={"PYTHONIOENCODING": "ascii"}
        )

        assert done.returncode == 0
        assert done.stdout == (
            "warn /shots/0/file path_leaves_media_root: "
            "'../\\u041f\\u0440\\u0438\\u0432\\u0435\\u0442.mp4' leaves the media root "
            "through '..'\n"
            "demo: 0 fail, 1 warn\n"
        )
        assert done.stderr == ""

    def test_verbose_shows_the_decisions_on_stderr_and_keeps_stdout_clean(
        self, clean_file: Path
    ) -> None:
        done = run_program("-v", "check", str(clean_file))

        assert done.stdout == "ok\n"
        assert done.stderr.splitlines()[0] == (
            f"INFO dvrkit.manifest_cli: checking {clean_file} (files=False, strict=False)"
        )
        assert done.stderr.splitlines()[-1] == (
            "INFO dvrkit.manifest_cli: 0 fail, 0 warn: exit status 0"
        )

    def test_without_it_nothing_is_logged(self, clean_file: Path) -> None:
        assert run_program("check", str(clean_file)).stderr == ""

    def test_a_missing_argument_ends_with_status_two_and_the_usage(self) -> None:
        done = run_program("check")

        assert done.returncode == 2
        assert done.stderr.startswith(f"usage: {PROG} check ")
        assert "the following arguments are required: manifest" in done.stderr

    def test_no_command_ends_with_status_two_and_the_usage(self) -> None:
        done = run_program()

        assert done.returncode == 2
        assert done.stderr.startswith(f"usage: {PROG} ")
        assert "the following arguments are required: command" in done.stderr

    def test_the_help_ends_with_status_zero(self) -> None:
        done = run_program("--help")

        assert done.returncode == 0
        assert done.stdout.startswith(f"usage: {PROG} ")
        assert done.stderr == ""


def notes_argv(folder: Path, master: Path) -> list[str]:
    """`notes` on a 2 s plan at 30 fps, cut at 1 s, with one note at the cut."""
    segments = tuple(
        shot_segment(
            shot_id=name,
            media_key=f"shot:{name}",
            start_frame=start,
            frames=30,
            source_in=0,
            source_out=30,
        )
        for name, start in (("s01", 0), ("s02", 30))
    )
    plan = empty_plan(
        project=project(timeline_fps=30),
        media=tuple(picture_file(key=f"shot:{s.shot_id}", frames=30) for s in segments),
        segments=segments,
    )
    (folder / "plan.json").write_text(plan.to_json(), encoding="utf-8")
    (folder / "notes.txt").write_text("1 the cut\n", encoding="utf-8")
    plan_path, notes_path = folder / "plan.json", folder / "notes.txt"
    return ["notes", "--plan", str(plan_path), "--master", str(master), "--notes", str(notes_path)]


class TestNotes:
    def test_the_help_names_the_options_and_the_window(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setenv("COLUMNS", "1000")
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(["notes", "--help"])

        text = " ".join(capsys.readouterr().out.split())
        assert stop.value.code == 0
        assert text.startswith(f"usage: {PROG} notes ")
        assert "overlaps [t - 1 s, t + 2 s)" in text
        for option in ("--plan", "--master", "--notes", "--out", "-v"):
            assert option in text

    def test_every_input_and_the_folder_are_required(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(["notes", "--plan", "plan.json"])

        assert stop.value.code == 2
        assert "the following arguments are required: --master, --notes, --out" in (
            capsys.readouterr().err
        )

    def test_main_hands_notes_to_their_command(
        self, folder: Path, recorded_logging: list[bool], capsys: pytest.CaptureFixture[str]
    ) -> None:
        argv = [*notes_argv(folder, folder / "master.mp4"), "--out", str(folder / "frames")]
        (folder / "notes.txt").unlink()

        code = main(argv)

        shown = capsys.readouterr()
        assert (code, shown.out, recorded_logging) == (2, "", [False])
        assert shown.err.startswith(f"{PROG}: the notes not found: ")
        assert not (folder / "frames").exists()

    @requires_ffmpeg
    def test_the_shell_gets_the_frames_and_the_report(self, folder: Path) -> None:
        master = make_clip(folder, ClipSpec(name="master.mp4", frames=60, rate="30"))
        out = folder / "frames"

        done = run_program(*notes_argv(folder, master), "--out", str(out))

        assert (done.returncode, done.stderr) == (0, "")
        assert done.stdout.splitlines()[1:] == [
            "  s01 on V1, 0.00-1.00 s, cut at frame 0",
            "  s02 on V1, 1.00-2.00 s, cut at frame 30",
            f"frames and notes.json: {out}",
        ]
        names = sorted(p.name for p in out.iterdir())
        assert names == ["f000000.png", "f000030.png", "notes.json"]


class TestSkin:
    def test_the_help_names_the_check_and_its_options(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setenv("COLUMNS", "1000")
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(["skin", "--help"])

        text = " ".join(capsys.readouterr().out.split())
        assert stop.value.code == 0
        assert text.startswith(f"usage: {PROG} skin [-h] [--out OUT] [-v] bound")
        assert "skin hue angle and chroma of each face" in text
        assert "Report only." in text

    def test_main_hands_skin_to_its_command(
        self, folder: Path, recorded_logging: list[bool], capsys: pytest.CaptureFixture[str]
    ) -> None:
        code = main(["skin", str(folder / "bound.json"), "--out", str(folder / "skin.json")])

        shown = capsys.readouterr()
        assert (code, shown.out, recorded_logging) == (2, "", [False])
        assert shown.err == f"{PROG}: the manifest not found: {str(folder / 'bound.json')!r}\n"
        assert not (folder / "skin.json").exists()

    def test_without_numpy_the_command_says_what_to_install(self, folder: Path) -> None:
        blocked = (
            "import sys; sys.modules['numpy'] = None; "
            "from dvrkit.manifest_cli import main; sys.exit(main(sys.argv[1:]))"
        )
        path = write_manifest(folder, clean_manifest())

        done = run_program("skin", str(path), code=blocked)

        assert (done.returncode, done.stdout) == (2, "")
        last = done.stderr.splitlines()[-1]
        assert last.startswith(f"{PROG}: numpy is not installed, but {PROG} skin needs it")
