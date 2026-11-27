"""The command line of the platform specs files: writing, checking and refusing."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from dvrkit.paths import PLUGIN_ROOT
from dvrkit.platform_specs import PlatformSpecs
from platform_docs import make_doc, text_of
from platform_render import (
    FILE_NAMES,
    MAIN,
    SCRIPT,
    Files,
    Script,
    file_of,
    files_of,
    loaded_script,
)

SKILL_REFERENCES = PLUGIN_ROOT / "skills" / "resolve-deliver" / "references"
LONG_AGO_NS = 1_000_000_000 * 1_000_000_000
HINT = "render_platform_specs: run scripts/render_platform_specs.py\n"


@pytest.fixture(scope="module")
def script() -> Iterator[Script]:
    with loaded_script() as loaded:
        yield loaded


@pytest.fixture(scope="module")
def files(script: Script) -> Files:
    return files_of(script)


@pytest.fixture(autouse=True)
def logging_calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Records how the command set logging up, so no test changes the logging of the others."""
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: calls.append(kwargs))
    return calls


@dataclass(frozen=True)
class Cli:
    script: Script
    specs: Path
    out: Path

    def run(self, *args: str) -> int:
        return self.script.run("--specs", str(self.specs), *args)

    def run_to_out(self, *args: str) -> int:
        return self.run("--output", str(self.out), *args)

    def path(self, name: str) -> Path:
        return self.out / name

    def names(self) -> list[str]:
        return sorted(path.name for path in self.out.iterdir())

    def settle(self) -> None:
        """Makes the files old, so that a later write shows up as a newer modification time."""
        for path in self.out.iterdir():
            os.utime(path, ns=(LONG_AGO_NS, LONG_AGO_NS))

    def touched(self) -> list[str]:
        return sorted(
            path.name for path in self.out.iterdir() if path.stat().st_mtime_ns != LONG_AGO_NS
        )


@pytest.fixture
def cli(script: Script, tmp_path: Path) -> Cli:
    specs = tmp_path / "specs.json"
    specs.write_text(text_of(make_doc()), encoding="utf-8")
    return Cli(script, specs, tmp_path / "out")


@pytest.fixture
def expected(files: Files) -> dict[str, str]:
    return files(make_doc())


@pytest.fixture
def backwards_listing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Lists a folder in reverse name order, so that no result depends on the file system."""
    real = Path.glob

    def backwards(self: Path, pattern: str) -> Iterator[Path]:
        return iter(sorted(real(self, pattern), reverse=True))

    monkeypatch.setattr(Path, "glob", backwards)


@pytest.fixture
def written(cli: Cli, capsys: pytest.CaptureFixture[str]) -> Cli:
    """The command line after a first write, with its output read and the files made old."""
    assert cli.run_to_out() == 0
    capsys.readouterr()
    cli.settle()
    return cli


def wrote(cli: Cli, names: list[str]) -> str:
    return "".join(f"wrote {cli.path(name)}\n" for name in names)


class TestWriting:
    def test_it_writes_every_file_and_says_where(
        self, cli: Cli, expected: dict[str, str], capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert cli.run_to_out() == 0

        captured = capsys.readouterr()
        assert captured.out == wrote(cli, FILE_NAMES)
        assert captured.err == ""
        assert cli.names() == sorted(FILE_NAMES)
        for name, text in expected.items():
            assert cli.path(name).read_bytes() == text.encode("utf-8")

    def test_a_set_that_is_current_is_left_untouched(
        self, written: Cli, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert written.run_to_out() == 0

        assert capsys.readouterr().out == f"up to date: {written.out}\n"
        assert written.touched() == []

    def test_only_the_file_that_differs_is_rewritten(
        self, written: Cli, expected: dict[str, str], capsys: pytest.CaptureFixture[str]
    ) -> None:
        written.path(file_of("tiktok")).write_text("old", encoding="utf-8")
        written.settle()

        assert written.run_to_out() == 0

        assert capsys.readouterr().out == wrote(written, [file_of("tiktok")])
        assert written.touched() == [file_of("tiktok")]
        assert (
            written.path(file_of("tiktok")).read_text(encoding="utf-8")
            == expected[file_of("tiktok")]
        )

    def test_the_main_file_is_rewritten_like_the_others(
        self, written: Cli, expected: dict[str, str]
    ) -> None:
        written.path(MAIN).write_text("old", encoding="utf-8")

        assert written.run_to_out() == 0

        assert written.path(MAIN).read_text(encoding="utf-8") == expected[MAIN]

    def test_a_missing_file_is_written_again_and_the_others_are_left_alone(
        self, written: Cli, capsys: pytest.CaptureFixture[str]
    ) -> None:
        written.path(file_of("x")).unlink()

        assert written.run_to_out() == 0

        assert capsys.readouterr().out == wrote(written, [file_of("x")])
        assert written.touched() == [file_of("x")]

    def test_the_files_come_in_the_order_of_the_set(
        self, cli: Cli, capsys: pytest.CaptureFixture[str]
    ) -> None:
        cli.out.mkdir()
        cli.path(file_of("linkedin")).write_text("old", encoding="utf-8")
        cli.path(MAIN).write_text("old", encoding="utf-8")

        assert cli.run_to_out() == 0

        lines = capsys.readouterr().out.splitlines()
        assert [Path(line.removeprefix("wrote ")).name for line in lines] == FILE_NAMES

    def test_a_folder_given_explicitly_gets_its_parents(self, cli: Cli, tmp_path: Path) -> None:
        deep = tmp_path / "a" / "b" / "references"

        assert cli.run("--output", str(deep)) == 0

        assert sorted(path.name for path in deep.iterdir()) == sorted(FILE_NAMES)

    def test_no_staging_file_is_left_behind(self, written: Cli) -> None:
        written.path(MAIN).write_text("old", encoding="utf-8")

        assert written.run_to_out() == 0

        assert written.names() == sorted(FILE_NAMES)

    def test_files_that_do_not_look_generated_are_left_alone(
        self, written: Cli, capsys: pytest.CaptureFixture[str]
    ) -> None:
        others = ["traps.md", "presets-and-age.md", "platform.md", "platform-specs.txt", "x.md"]
        for name in others:
            written.path(name).write_text(f"keep {name}", encoding="utf-8")

        assert written.run_to_out() == 0

        assert capsys.readouterr().out == f"up to date: {written.out}\n"
        for name in others:
            assert written.path(name).read_text(encoding="utf-8") == f"keep {name}"

    def test_the_default_folder_is_the_references_folder_of_the_delivery_skill(
        self, script: Script
    ) -> None:
        assert script.module.DEFAULT_OUTPUT_DIR == SKILL_REFERENCES

    def test_the_default_folder_gets_no_parents_of_its_own(
        self,
        cli: Cli,
        script: Script,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        folder = tmp_path / "skills" / "references"
        monkeypatch.setattr(script.module, "DEFAULT_OUTPUT_DIR", folder)

        assert cli.run() == 2

        assert capsys.readouterr().err == (
            f"render_platform_specs: the folder {folder} does not exist yet; "
            "pass --output to write elsewhere\n"
        )
        assert not (tmp_path / "skills").exists()

    def test_the_default_folder_is_written_once_it_exists(
        self, cli: Cli, script: Script, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        folder = tmp_path / "references"
        folder.mkdir()
        monkeypatch.setattr(script.module, "DEFAULT_OUTPUT_DIR", folder)

        assert cli.run() == 0

        assert sorted(path.name for path in folder.iterdir()) == sorted(FILE_NAMES)


class TestLeftovers:
    def test_a_file_that_no_platform_owns_is_removed(
        self, written: Cli, capsys: pytest.CaptureFixture[str]
    ) -> None:
        leftover = written.path("platform-myspace.md")
        leftover.write_text("an old platform", encoding="utf-8")

        assert written.run_to_out() == 0

        assert capsys.readouterr().out == f"removed {leftover}\n"
        assert written.names() == sorted(FILE_NAMES)

    @pytest.mark.usefixtures("backwards_listing")
    def test_removals_are_reported_after_the_writes_and_in_name_order(
        self, written: Cli, capsys: pytest.CaptureFixture[str]
    ) -> None:
        written.path(MAIN).write_text("old", encoding="utf-8")
        for name in ("platform-b.md", "platform-a.md"):
            written.path(name).write_text("old", encoding="utf-8")

        assert written.run_to_out() == 0

        assert capsys.readouterr().out == (
            wrote(written, [MAIN])
            + f"removed {written.path('platform-a.md')}\n"
            + f"removed {written.path('platform-b.md')}\n"
        )

    def test_a_leftover_is_removed_when_the_rest_is_current(
        self, written: Cli, capsys: pytest.CaptureFixture[str]
    ) -> None:
        written.path("platform-old.md").write_text("x", encoding="utf-8")

        assert written.run_to_out() == 0

        assert "up to date" not in capsys.readouterr().out
        assert not written.path("platform-old.md").exists()

    def test_a_symlinked_leftover_is_refused_and_nothing_is_written(
        self, cli: Cli, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        target = tmp_path / "real.md"
        target.write_text("keep", encoding="utf-8")
        cli.out.mkdir()
        link = cli.path("platform-old.md")
        link.symlink_to(target)

        assert cli.run_to_out() == 2

        assert capsys.readouterr().err == (
            f"render_platform_specs: {link} is a symlink or not a regular file, "
            "so it is not removed\n"
        )
        assert cli.names() == ["platform-old.md"]
        assert target.read_text(encoding="utf-8") == "keep"

    def test_a_folder_that_looks_generated_is_refused_and_nothing_is_written(
        self, cli: Cli, capsys: pytest.CaptureFixture[str]
    ) -> None:
        cli.path("platform-dir.md").mkdir(parents=True)

        assert cli.run_to_out() == 2

        assert "is a symlink or not a regular file, so it is not removed" in capsys.readouterr().err
        assert cli.names() == ["platform-dir.md"]


class TestRefusedTargets:
    @pytest.mark.parametrize("points_to", ["real.md", "nowhere.md"])
    def test_a_symlink_is_not_written_through(
        self, cli: Cli, tmp_path: Path, points_to: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (tmp_path / "real.md").write_text("keep", encoding="utf-8")
        cli.out.mkdir()
        link = cli.path(file_of("tiktok"))
        link.symlink_to(tmp_path / points_to)

        assert cli.run_to_out() == 2

        assert capsys.readouterr().err == (
            f"render_platform_specs: {link} is a symlink or not a regular file, "
            "so it is not written\n"
        )
        assert (tmp_path / "real.md").read_text(encoding="utf-8") == "keep"
        assert not (tmp_path / "nowhere.md").exists()

    def test_nothing_else_is_written_when_one_target_is_refused(self, cli: Cli) -> None:
        cli.out.mkdir()
        cli.path(file_of("linkedin")).symlink_to(cli.out / "elsewhere.md")

        assert cli.run_to_out() == 2

        assert cli.names() == [file_of("linkedin")]

    def test_a_folder_in_the_place_of_a_file_is_refused(
        self, cli: Cli, capsys: pytest.CaptureFixture[str]
    ) -> None:
        cli.path(file_of("x")).mkdir(parents=True)

        assert cli.run_to_out() == 2

        assert "is a symlink or not a regular file" in capsys.readouterr().err
        assert cli.names() == [file_of("x")]

    def test_an_output_that_is_a_file_is_refused(
        self, cli: Cli, capsys: pytest.CaptureFixture[str]
    ) -> None:
        cli.out.write_text("x", encoding="utf-8")

        assert cli.run_to_out() == 2

        assert capsys.readouterr().err == (
            f"render_platform_specs: {cli.out} exists but is not a folder\n"
        )
        assert cli.out.read_text(encoding="utf-8") == "x"

    def test_a_folder_that_cannot_be_made_is_reported(
        self, cli: Cli, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        blocker = tmp_path / "plain.txt"
        blocker.write_text("x", encoding="utf-8")

        assert cli.run("--output", str(blocker / "references")) == 2

        err = capsys.readouterr().err
        assert err.startswith("render_platform_specs: ")
        assert str(blocker) in err


class TestInterruptedWrites:
    def test_a_failed_staging_leaves_the_old_set_and_no_staging_file(
        self,
        written: Cli,
        expected: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        for name in FILE_NAMES:
            written.path(name).write_text(f"old {name}", encoding="utf-8")
        real = Path.write_bytes
        calls: list[str] = []

        def flaky(self: Path, data: bytes) -> int:
            calls.append(self.name)
            if len(calls) == 4:
                raise OSError("no space left on device")
            return real(self, data)

        monkeypatch.setattr(Path, "write_bytes", flaky)

        assert written.run_to_out() == 2

        assert len(calls) == 4
        assert capsys.readouterr().err == "render_platform_specs: no space left on device\n"
        assert written.names() == sorted(FILE_NAMES)
        for name in expected:
            assert written.path(name).read_text(encoding="utf-8") == f"old {name}"

    def test_a_failed_staging_into_a_new_folder_leaves_it_empty(
        self, cli: Cli, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def broken(self: Path, data: bytes) -> int:
            raise OSError("read-only file system")

        monkeypatch.setattr(Path, "write_bytes", broken)

        assert cli.run_to_out() == 2

        assert cli.names() == []

    def test_a_failed_rename_removes_the_staging_files_and_tears_no_file(
        self,
        written: Cli,
        expected: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        for name in FILE_NAMES:
            written.path(name).write_text(f"old {name}", encoding="utf-8")
        real = os.replace
        calls: list[object] = []

        def flaky(source: Path, target: Path) -> None:
            calls.append(target)
            if len(calls) == 3:
                raise OSError("rename refused")
            real(source, target)

        monkeypatch.setattr(os, "replace", flaky)

        assert written.run_to_out() == 2

        assert capsys.readouterr().err == "render_platform_specs: rename refused\n"
        assert written.names() == sorted(FILE_NAMES)
        for name, text in expected.items():
            assert written.path(name).read_text(encoding="utf-8") in {f"old {name}", text}


class TestCheck:
    def test_a_current_set_passes_in_silence(
        self, written: Cli, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert written.run_to_out("--check") == 0

        captured = capsys.readouterr()
        assert (captured.out, captured.err) == ("", "")

    def test_a_file_that_differs_fails_and_is_not_touched(
        self, written: Cli, capsys: pytest.CaptureFixture[str]
    ) -> None:
        written.path(MAIN).write_text("old", encoding="utf-8")

        assert written.run_to_out("--check") == 1

        assert capsys.readouterr().err == (
            f"render_platform_specs: {written.path(MAIN)} is out of date\n{HINT}"
        )
        assert written.path(MAIN).read_text(encoding="utf-8") == "old"

    def test_a_missing_file_fails_and_is_not_made(
        self, written: Cli, capsys: pytest.CaptureFixture[str]
    ) -> None:
        written.path(file_of("youtube_shorts")).unlink()

        assert written.run_to_out("--check") == 1

        assert capsys.readouterr().err == (
            f"render_platform_specs: {written.path(file_of('youtube_shorts'))} "
            f"is missing or unreadable\n{HINT}"
        )
        assert not written.path(file_of("youtube_shorts")).exists()

    def test_a_missing_folder_reports_every_file_in_order_and_is_not_made(
        self, cli: Cli, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert cli.run_to_out("--check") == 1

        lines = [
            f"render_platform_specs: {cli.path(name)} is missing or unreadable\n"
            for name in FILE_NAMES
        ]
        assert capsys.readouterr().err == "".join(lines) + HINT
        assert not cli.out.exists()

    def test_a_leftover_fails_and_is_not_removed(
        self, written: Cli, capsys: pytest.CaptureFixture[str]
    ) -> None:
        leftover = written.path("platform-myspace.md")
        leftover.write_text("an old platform", encoding="utf-8")

        assert written.run_to_out("--check") == 1

        assert capsys.readouterr().err == (
            f"render_platform_specs: {leftover} is not produced by any platform preset\n{HINT}"
        )
        assert leftover.exists()

    @pytest.mark.usefixtures("backwards_listing")
    def test_the_problems_come_in_file_order_and_the_leftovers_last_by_name(
        self, written: Cli, capsys: pytest.CaptureFixture[str]
    ) -> None:
        written.path(file_of("tiktok")).unlink()
        written.path(MAIN).write_text("old", encoding="utf-8")
        for name in ("platform-b.md", "platform-a.md"):
            written.path(name).write_text("old", encoding="utf-8")

        assert written.run_to_out("--check") == 1

        assert capsys.readouterr().err.splitlines(keepends=True) == [
            f"render_platform_specs: {written.path(MAIN)} is out of date\n",
            f"render_platform_specs: {written.path(file_of('tiktok'))} is missing or unreadable\n",
            f"render_platform_specs: {written.path('platform-a.md')} "
            "is not produced by any platform preset\n",
            f"render_platform_specs: {written.path('platform-b.md')} "
            "is not produced by any platform preset\n",
            HINT,
        ]

    def test_files_that_do_not_look_generated_pass(self, written: Cli) -> None:
        written.path("traps.md").write_text("keep", encoding="utf-8")
        written.path("platform.md").write_text("keep", encoding="utf-8")

        assert written.run_to_out("--check") == 0

    def test_a_file_that_is_not_utf8_counts_as_unreadable(
        self, written: Cli, capsys: pytest.CaptureFixture[str]
    ) -> None:
        written.path(file_of("x")).write_bytes(b"\xff\xfe")

        assert written.run_to_out("--check") == 1

        assert "platform-x.md is missing or unreadable" in capsys.readouterr().err

    def test_a_folder_counts_as_unreadable(
        self, written: Cli, capsys: pytest.CaptureFixture[str]
    ) -> None:
        written.path(file_of("x")).unlink()
        written.path(file_of("x")).mkdir()

        assert written.run_to_out("--check") == 1

        assert "platform-x.md is missing or unreadable" in capsys.readouterr().err

    def test_the_default_folder_is_the_one_checked(
        self,
        cli: Cli,
        script: Script,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        folder = tmp_path / "references"
        monkeypatch.setattr(script.module, "DEFAULT_OUTPUT_DIR", folder)

        assert cli.run("--check") == 1

        assert f"{folder / MAIN} is missing or unreadable" in capsys.readouterr().err


class TestRefusals:
    def test_a_broken_specs_file_exits_2_and_names_the_row(
        self, cli: Cli, capsys: pytest.CaptureFixture[str]
    ) -> None:
        doc = make_doc()
        doc["platforms"]["instagram_reels"][0]["unit"] = "kbps"
        cli.specs.write_text(text_of(doc), encoding="utf-8")

        assert cli.run_to_out() == 2

        assert capsys.readouterr().err.startswith(
            "render_platform_specs: instagram_reels.fps_range[S3]: unit 'kbps' is not one of fps"
        )
        assert not cli.out.exists()

    def test_the_check_refuses_broken_specs_too(self, cli: Cli) -> None:
        cli.specs.write_text("{", encoding="utf-8")

        assert cli.run_to_out("--check") == 2

    def test_a_missing_specs_file_exits_2(
        self, cli: Cli, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        missing = tmp_path / "none.json"

        assert cli.script.run("--specs", str(missing), "--output", str(cli.out)) == 2

        assert f"cannot read the platform specs {missing}" in capsys.readouterr().err

    def test_an_unknown_option_exits_2(self, cli: Cli) -> None:
        with pytest.raises(SystemExit) as stopped:
            cli.run("--nope")

        assert stopped.value.code == 2

    def test_the_specs_default_to_the_shipped_file(
        self, script: Script, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        out = tmp_path / "references"
        shipped = script.render(PlatformSpecs.load())

        assert script.run("--output", str(out)) == 0

        assert {path.name: path.read_text(encoding="utf-8") for path in out.iterdir()} == shipped
        assert capsys.readouterr().out == "".join(f"wrote {out / name}\n" for name in shipped)


class TestMain:
    def test_the_arguments_default_to_the_command_line(
        self, cli: Cli, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        argv = ["render_platform_specs", "--specs", str(cli.specs), "--output", str(cli.out)]
        monkeypatch.setattr(sys, "argv", argv)

        assert cli.script.module.main() == 0
        assert cli.names() == sorted(FILE_NAMES)

    def test_only_bugs_reach_stderr_unless_verbose_is_asked_for(
        self, cli: Cli, logging_calls: list[dict[str, Any]]
    ) -> None:
        cli.run_to_out()
        cli.run_to_out("-v")

        assert [call["level"] for call in logging_calls] == [logging.ERROR, logging.DEBUG]


class TestScriptAsProgram:
    def test_it_runs_without_the_package_on_the_path(self, tmp_path: Path) -> None:
        out = tmp_path / "references"
        command = [sys.executable, "-I", str(SCRIPT), "--output", str(out)]

        written = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)
        checked = subprocess.run(
            [*command, "--check"], capture_output=True, text=True, timeout=60, check=False
        )

        assert (written.returncode, written.stderr) == (0, "")
        assert written.stdout.count("wrote ") == len(FILE_NAMES)
        assert (checked.returncode, checked.stdout, checked.stderr) == (0, "", "")
        assert sorted(path.name for path in out.iterdir()) == sorted(FILE_NAMES)
        assert (out / MAIN).read_text(encoding="utf-8").startswith("# Platform delivery specs\n")

    def test_its_exit_status_reaches_the_shell(self, tmp_path: Path) -> None:
        missing = tmp_path / "none"
        command = [sys.executable, "-I", str(SCRIPT), "--output", str(missing), "--check"]

        checked = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)

        assert checked.returncode == 1
        assert f"{missing / MAIN} is missing or unreadable" in checked.stderr
