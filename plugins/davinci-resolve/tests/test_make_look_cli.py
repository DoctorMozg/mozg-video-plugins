"""dvr-make-look: the options it takes, the file it writes and the exit status it ends with."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from dvrkit import make_look_cli
from dvrkit.make_look import LOOK_RANGES, Look, LookCube
from dvrkit.make_look_cli import build_parser, main

SOURCE_FOLDER = Path(make_look_cli.__file__).resolve().parents[1]
LOGGER = "dvrkit.make_look"
SMALL = 3
SMALL_ARG = str(SMALL)
# One option at a time: what is typed and the look that must come of it.
SINGLE_OPTIONS = [
    pytest.param(["--contrast", "1.3"], {"contrast": 1.3}, id="contrast"),
    pytest.param(["--shadow-extra", "0.2"], {"shadow_extra": 0.2}, id="shadow-extra"),
    pytest.param(["--saturation", "0.8"], {"saturation": 0.8}, id="saturation"),
    pytest.param(["--warmth", "0.1"], {"warmth": 0.1}, id="warmth"),
    pytest.param(["--warmth", "-0.1"], {"warmth": -0.1}, id="negative warmth"),
    pytest.param(["--shadow-desat", "0.5"], {"shadow_desat": 0.5}, id="shadow-desat"),
    pytest.param(["--shadow-cool", "0.02"], {"shadow_cool": 0.02}, id="shadow-cool"),
    pytest.param(["--shoulder-knee", "0.6"], {"shoulder_knee": 0.6}, id="shoulder-knee"),
    pytest.param(
        ["--shoulder-knee", "3", "--shoulder-ceiling", "9"],
        {"shoulder_knee": 3.0, "shoulder_ceiling": 9.0},
        id="shoulder-ceiling",
    ),
    pytest.param(
        ["--shoulder-knee", "0.6", "--shoulder-hold", "0.7"],
        {"shoulder_knee": 0.6, "shoulder_hold": 0.7},
        id="shoulder-hold",
    ),
]
EVERY_OPTION = [
    "--contrast=1.2",
    "--shadow-extra=0.1",
    "--saturation=0.9",
    "--warmth=-0.05",
    "--shadow-desat=0.4",
    "--shadow-cool=0.01",
    "--shoulder-knee=3",
    "--shoulder-ceiling=9",
    "--shoulder-hold=0.6",
]
EVERY_OPTION_LOOK = Look(
    contrast=1.2,
    shadow_extra=0.1,
    saturation=0.9,
    warmth=-0.05,
    shadow_desat=0.4,
    shadow_cool=0.01,
    shoulder_knee=3.0,
    shoulder_ceiling=9.0,
    shoulder_hold=0.6,
)
OUT_OF_RANGE = [
    ("--contrast", "2.1", "contrast must be within 0.5..2, got 2.1"),
    ("--contrast", "0.4", "contrast must be within 0.5..2, got 0.4"),
    ("--shadow-extra", "0.7", "shadow_extra must be within 0..0.6, got 0.7"),
    ("--saturation", "1.6", "saturation must be within 0..1.5, got 1.6"),
    ("--saturation", "-0.1", "saturation must be within 0..1.5, got -0.1"),
    ("--warmth", "0.21", "warmth must be within -0.2..0.2, got 0.21"),
    ("--warmth", "-0.21", "warmth must be within -0.2..0.2, got -0.21"),
    ("--shadow-desat", "1.1", "shadow_desat must be within 0..1, got 1.1"),
    ("--shadow-cool", "0.06", "shadow_cool must be within 0..0.05, got 0.06"),
    ("--shoulder-knee", "0.1", "shoulder_knee must be within 0.2..50, got 0.1"),
    ("--shoulder-ceiling", "101", "shoulder_ceiling must be within 0.5..100, got 101.0"),
    ("--shoulder-hold", "1.5", "shoulder_hold must be within 0..1, got 1.5"),
]
# Whole entries of the help, with the words of every line joined by single spaces.
HELP_ENTRIES = [
    "out .cube file to write; must not exist",
    "--title TITLE TITLE line of the file (default: the file name without its extension)",
    "--size SIZE points per side, 2 to 256 (default 33)",
    "--contrast CONTRAST gain around mid grey (0.5 to 2, default 1)",
    "--shadow-extra SHADOW_EXTRA extra gain under mid grey, which darkens the blacks "
    "(0 to 0.6, default 0)",
    "--saturation SATURATION colour kept at the end, 0 is black and white (0 to 1.5, default 1)",
    "--warmth WARMTH red gain up and blue gain down in linear light, negative cools "
    "(-0.2 to 0.2, default 0)",
    "--shadow-desat SHADOW_DESAT share of the colour taken out of the darks (0 to 1, default 0)",
    "--shadow-cool SHADOW_COOL blue added to the darks, in Intermediate codes "
    "(0 to 0.05, default 0)",
    "--shoulder-knee SHOULDER_KNEE linear level where highlights start to roll off, "
    "under --shoulder-ceiling (0.2 to 50, default off)",
    "--shoulder-ceiling SHOULDER_CEILING linear level the roll-off levels out at "
    "(0.5 to 100, default 0.99)",
    "--shoulder-hold SHOULDER_HOLD share of the highlight hue the roll-off keeps, "
    "0 rolls each channel alone (0 to 1, default 0)",
]
RunProgram = Callable[..., subprocess.CompletedProcess[str]]


def render(look: Look, title: str, size: int = SMALL) -> str:
    return LookCube(look, size).render(title)


def refusal(message: str) -> str:
    return f"dvr-make-look: {message}\n"


@pytest.fixture
def target(tmp_path: Path) -> Path:
    return tmp_path / "look.cube"


@pytest.fixture(autouse=True)
def logging_calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Records how the command set logging up, so no test changes the logging of the others."""
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: calls.append(kwargs))
    return calls


@pytest.fixture
def read_only_folder(tmp_path: Path) -> Iterator[Path]:
    folder = tmp_path / "locked"
    folder.mkdir()
    folder.chmod(0o555)
    try:
        if os.access(folder, os.W_OK):
            pytest.skip("this account can write into a read-only folder, as root can")
        yield folder
    finally:
        folder.chmod(0o755)


@pytest.fixture
def run_program(tmp_path: Path) -> RunProgram:
    """Runs the module as a program from the test's own folder, so nothing lands anywhere else."""

    def run(*args: str) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, "PYTHONPATH": str(SOURCE_FOLDER)}
        command = [sys.executable, "-B", "-m", "dvrkit.make_look_cli", *args]
        return subprocess.run(
            command, capture_output=True, text=True, env=env, timeout=60, check=False, cwd=tmp_path
        )

    return run


class TestParser:
    def test_every_look_option_defaults_to_the_value_that_changes_nothing(self) -> None:
        parsed = vars(build_parser().parse_args(["look.cube"]))

        assert {name: parsed[name] for name in LOOK_RANGES} == {
            "contrast": 1.0,
            "shadow_extra": 0.0,
            "saturation": 1.0,
            "warmth": 0.0,
            "shadow_desat": 0.0,
            "shadow_cool": 0.0,
            "shoulder_knee": None,
            "shoulder_ceiling": 0.99,
            "shoulder_hold": 0.0,
        }

    def test_the_file_the_size_and_the_title_have_their_own_defaults(self) -> None:
        parsed = build_parser().parse_args(["look.cube"])

        assert parsed.out == Path("look.cube")
        assert parsed.size == 33
        assert parsed.title is None

    @pytest.mark.parametrize(("argv", "values"), SINGLE_OPTIONS)
    def test_an_option_gives_its_value_as_a_float(
        self, argv: list[str], values: dict[str, float]
    ) -> None:
        parsed = build_parser().parse_args(["look.cube", *argv])

        for name, value in values.items():
            assert getattr(parsed, name) == value
            assert type(getattr(parsed, name)) is float

    def test_the_size_is_a_whole_number_and_the_title_is_kept_as_typed(self) -> None:
        parsed = build_parser().parse_args(["look.cube", "--size", "17", "--title", "A  Title"])

        assert (parsed.size, parsed.title) == (17, "A  Title")

    def test_the_largest_size_passes_the_parser(self) -> None:
        assert build_parser().parse_args(["look.cube", "--size", "256"]).size == 256

    def test_the_options_may_stand_before_the_file(self) -> None:
        parsed = build_parser().parse_args(["--contrast", "1.5", "--size", "5", "look.cube"])

        assert (parsed.out, parsed.contrast, parsed.size) == (Path("look.cube"), 1.5, 5)

    @pytest.mark.parametrize(
        ("argv", "complaint"),
        [
            ([], "the following arguments are required: out"),
            (["a.cube", "b.cube"], "unrecognized arguments: b.cube"),
            (["a.cube", "--contrast", "high"], "invalid float value: 'high'"),
            (["a.cube", "--contrast"], "expected one argument"),
            (["a.cube", "--size", "3.5"], "invalid int value: '3.5'"),
            (["a.cube", "--size", "big"], "invalid int value: 'big'"),
            (["a.cube", "--size"], "expected one argument"),
            (["a.cube", "--title"], "expected one argument"),
            (["a.cube", "--shoulder_knee", "3"], "unrecognized arguments: --shoulder_knee 3"),
            (["a.cube", "--lift", "0.1"], "unrecognized arguments: --lift 0.1"),
        ],
    )
    def test_a_usage_mistake_exits_two_with_the_usage_line(
        self, capsys: pytest.CaptureFixture[str], argv: list[str], complaint: str
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(argv)

        shown = capsys.readouterr()
        assert stop.value.code == 2
        assert shown.out == ""
        assert shown.err.startswith("usage: dvr-make-look ")
        assert complaint in shown.err


class TestHelp:
    @pytest.fixture
    def help_text(self, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> str:
        # A wide terminal keeps argparse from breaking lines, so a whole entry is one run of words.
        monkeypatch.setenv("COLUMNS", "1000")
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(["--help"])

        assert stop.value.code == 0
        return " ".join(capsys.readouterr().out.split())

    def test_it_says_what_each_exit_status_means(self, help_text: str) -> None:
        assert "Exit status: 0 the file was written, 2 nothing was written." in help_text
        assert "Nothing is overwritten." in help_text

    @pytest.mark.parametrize("entry", HELP_ENTRIES)
    def test_every_argument_is_described_with_its_range_and_default(
        self, help_text: str, entry: str
    ) -> None:
        assert entry in help_text


class TestWritesTheFile:
    def test_a_file_with_no_options_is_the_neutral_cube_of_the_default_size(
        self, target: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code = main([str(target)])

        assert code == 0
        assert target.read_text(encoding="ascii") == render(Look(), "look", 33)
        assert capsys.readouterr().out == ""

    @pytest.mark.parametrize(
        ("name", "title"), [("warm.cube", "warm"), ("my look.cube", "my look"), ("a.b.cube", "a.b")]
    )
    def test_the_title_is_the_file_name_without_its_extension(
        self, tmp_path: Path, name: str, title: str
    ) -> None:
        assert main([str(tmp_path / name), "--size", SMALL_ARG]) == 0

        assert (tmp_path / name).read_text().splitlines()[0] == f'TITLE "{title}"'

    def test_a_title_option_wins_over_the_file_name(self, target: Path) -> None:
        assert main([str(target), "--size", SMALL_ARG, "--title", "Soft Teal"]) == 0

        assert target.read_text().splitlines()[0] == 'TITLE "Soft Teal"'

    def test_the_size_option_sets_the_lattice(self, target: Path) -> None:
        assert main([str(target), "--size", "5"]) == 0

        lines = target.read_text().splitlines()
        assert lines[1] == "LUT_3D_SIZE 5"
        assert len(lines) == 4 + 5**3

    @pytest.mark.parametrize(("argv", "values"), SINGLE_OPTIONS)
    def test_each_option_reaches_the_look_the_file_is_made_from(
        self, target: Path, argv: list[str], values: dict[str, float]
    ) -> None:
        assert main([str(target), "--size", SMALL_ARG, *argv]) == 0

        written = target.read_text()
        assert written == render(Look(**values), "look")
        assert written != render(Look(), "look")

    def test_all_options_at_once_reach_their_own_values_and_none_is_crossed(
        self, target: Path
    ) -> None:
        assert main([str(target), "--size", SMALL_ARG, *EVERY_OPTION]) == 0

        assert target.read_text() == render(EVERY_OPTION_LOOK, "look")

    def test_the_edges_of_a_range_are_taken(self, target: Path) -> None:
        argv = ["--contrast=2", "--saturation=0", "--warmth=-0.2", "--shadow-cool=0.05"]

        assert main([str(target), "--size", SMALL_ARG, *argv]) == 0

        edge = Look(contrast=2.0, saturation=0.0, warmth=-0.2, shadow_cool=0.05)
        assert target.read_text() == render(edge, "look")

    def test_a_ceiling_alone_is_fine_while_there_is_no_knee(self, target: Path) -> None:
        assert main([str(target), "--size", SMALL_ARG, "--shoulder-ceiling", "9"]) == 0

        assert target.read_text() == render(Look(), "look")

    def test_a_relative_file_is_written_in_the_folder_the_command_runs_from(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)

        assert main(["here.cube", "--size", SMALL_ARG]) == 0

        assert (tmp_path / "here.cube").read_text() == render(Look(), "here")

    def test_it_says_nothing_on_stdout_and_one_info_line_through_the_logger(
        self, target: Path, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.DEBUG, logger=LOGGER):
            code = main([str(target), "--size", SMALL_ARG])

        records = [record for record in caplog.records if record.name == LOGGER]
        assert (code, capsys.readouterr().out) == (0, "")
        assert [(r.levelno, r.getMessage()) for r in records] == [
            (logging.INFO, f"wrote {target} (3 points per side)")
        ]

    def test_logging_is_set_up_for_plain_messages_on_stderr(
        self, target: Path, logging_calls: list[dict[str, Any]]
    ) -> None:
        main([str(target), "--size", SMALL_ARG])

        expected = {"level": logging.INFO, "format": "%(message)s", "stream": sys.stderr}
        assert logging_calls == [expected]

    def test_the_arguments_default_to_the_command_line(
        self, target: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("sys.argv", ["dvr-make-look", str(target), "--size", SMALL_ARG])

        assert main() == 0
        assert target.read_text() == render(Look(), "look")


class TestRefusals:
    @pytest.mark.parametrize(("option", "value", "message"), OUT_OF_RANGE)
    def test_a_value_out_of_range_exits_two_names_it_and_writes_nothing(
        self,
        target: Path,
        capsys: pytest.CaptureFixture[str],
        option: str,
        value: str,
        message: str,
    ) -> None:
        # Joined with an equals sign, because a negative number could be taken for an option.
        code = main([str(target), "--size", SMALL_ARG, f"{option}={value}"])

        shown = capsys.readouterr()
        assert (code, shown.out, shown.err) == (2, "", refusal(message))
        assert not target.exists()

    @pytest.mark.parametrize("value", ["nan", "inf", "-inf"])
    def test_a_value_that_is_no_number_is_refused_and_named(
        self, target: Path, capsys: pytest.CaptureFixture[str], value: str
    ) -> None:
        code = main([str(target), "--size", SMALL_ARG, f"--contrast={value}"])

        shown = capsys.readouterr()
        assert (code, shown.out) == (2, "")
        assert shown.err.startswith("dvr-make-look: contrast must be ")
        assert shown.err.count("\n") == 1
        assert not target.exists()

    def test_a_knee_at_or_over_the_ceiling_is_refused_with_both_values(
        self, target: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code = main([str(target), "--size", SMALL_ARG, "--shoulder-knee", "3"])

        shown = capsys.readouterr()
        assert (code, shown.out) == (2, "")
        assert shown.err == refusal("shoulder_knee 3.0 must stay below shoulder_ceiling 0.99")
        assert not target.exists()

    @pytest.mark.parametrize("size", ["1", "0", "-3"])
    def test_a_size_under_two_is_refused_and_named(
        self, target: Path, capsys: pytest.CaptureFixture[str], size: str
    ) -> None:
        code = main([str(target), f"--size={size}"])

        shown = capsys.readouterr()
        assert (code, shown.out) == (2, "")
        assert shown.err.startswith("dvr-make-look: size must be ")
        assert not target.exists()

    def test_a_size_over_the_limit_is_refused_before_the_cube_is_computed(
        self, target: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code = main([str(target), "--size", "257"])

        shown = capsys.readouterr()
        assert (code, shown.out) == (2, "")
        assert shown.err == refusal("size must be at most 256, got 257")
        assert not target.exists()

    @pytest.mark.parametrize(
        ("title", "message"),
        [
            ('a"b', "title must not contain a double quote, got 'a\"b'"),
            (
                "two\nlines",
                "title must not contain a line break or control character, got 'two\\nlines'",
            ),
            ("café", "title must be ASCII, as the file is written in ASCII, got 'café'"),
        ],
    )
    def test_a_title_that_would_break_the_file_is_refused(
        self, target: Path, capsys: pytest.CaptureFixture[str], title: str, message: str
    ) -> None:
        code = main([str(target), "--size", SMALL_ARG, "--title", title])

        shown = capsys.readouterr()
        assert (code, shown.out, shown.err) == (2, "", refusal(message))
        assert not target.exists()

    def test_a_blank_title_is_refused_and_named(
        self, target: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code = main([str(target), "--size", SMALL_ARG, "--title", "  "])

        assert code == 2
        assert capsys.readouterr().err.startswith("dvr-make-look: title must be ")
        assert not target.exists()

    def test_a_file_name_beyond_ascii_needs_a_title_of_its_own(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        wanted = tmp_path / "взгляд.cube"

        code = main([str(wanted), "--size", SMALL_ARG])

        shown = capsys.readouterr()
        assert (code, shown.out) == (2, "")
        assert shown.err == refusal(
            "title must be ASCII, as the file is written in ASCII, got 'взгляд'"
        )
        assert not wanted.exists()

        assert main([str(wanted), "--size", SMALL_ARG, "--title", "gaze"]) == 0
        assert wanted.read_text().splitlines()[0] == 'TITLE "gaze"'

    def test_an_existing_file_is_refused_and_left_as_it_is(
        self, target: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        target.write_text("keep me")

        code = main([str(target), "--size", SMALL_ARG])

        shown = capsys.readouterr()
        assert (code, shown.out) == (2, "")
        assert shown.err == refusal(f"{target} already exists and was not touched")
        assert target.read_text() == "keep me"

    def test_a_folder_in_the_way_is_refused_like_a_file(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code = main([str(tmp_path), "--size", SMALL_ARG])

        shown = capsys.readouterr()
        assert (code, shown.out) == (2, "")
        assert shown.err == refusal(f"{tmp_path} already exists and was not touched")

    def test_a_missing_folder_is_named_and_not_created(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        missing = tmp_path / "no" / "such"

        code = main([str(missing / "look.cube"), "--size", SMALL_ARG])

        shown = capsys.readouterr()
        assert (code, shown.out) == (2, "")
        assert shown.err == refusal(
            f"{missing} is not an existing folder, so look.cube cannot be written there"
        )
        assert not (tmp_path / "no").exists()

    def test_a_read_only_folder_is_refused_with_the_error_of_the_system(
        self, read_only_folder: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code = main([str(read_only_folder / "look.cube"), "--size", SMALL_ARG])

        shown = capsys.readouterr()
        assert (code, shown.out) == (2, "")
        assert shown.err.startswith("dvr-make-look: ")
        assert "Permission denied" in shown.err
        assert shown.err.count("\n") == 1
        assert list(read_only_folder.iterdir()) == []

    def test_a_refused_call_logs_no_success_line(
        self, target: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        target.touch()

        with caplog.at_level(logging.DEBUG, logger=LOGGER):
            main([str(target), "--size", SMALL_ARG])

        assert [record for record in caplog.records if record.name == LOGGER] == []

    def test_a_failure_nobody_expected_is_not_swallowed(
        self, target: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def explode(cube: LookCube, path: Path, title: str) -> None:
            raise RuntimeError("the disk caught fire")

        monkeypatch.setattr(LookCube, "write", explode)

        with pytest.raises(RuntimeError, match="the disk caught fire"):
            main([str(target), "--size", SMALL_ARG])

    def test_a_usage_mistake_exits_before_anything_is_set_up(
        self, target: Path, logging_calls: list[dict[str, Any]]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            main([str(target), "--size", "big"])

        assert stop.value.code == 2
        assert logging_calls == []
        assert not target.exists()


class TestAsProgram:
    """The module run the way the shell does: no wrapper script stands between."""

    def test_a_written_file_ends_with_status_zero_and_one_line_on_stderr(
        self, tmp_path: Path, run_program: RunProgram
    ) -> None:
        done = run_program("look.cube", "--size", SMALL_ARG, "--contrast", "1.2")

        assert done.returncode == 0
        assert done.stdout == ""
        assert done.stderr == "wrote look.cube (3 points per side)\n"
        assert (tmp_path / "look.cube").read_text() == render(Look(contrast=1.2), "look")

    def test_the_default_size_is_written_when_none_is_given(
        self, tmp_path: Path, run_program: RunProgram
    ) -> None:
        done = run_program("look.cube")

        assert done.returncode == 0
        assert done.stderr == "wrote look.cube (33 points per side)\n"
        assert len((tmp_path / "look.cube").read_text().splitlines()) == 4 + 33**3

    def test_an_existing_file_ends_with_status_two_and_the_reason(
        self, tmp_path: Path, run_program: RunProgram
    ) -> None:
        (tmp_path / "look.cube").write_text("keep me")

        done = run_program("look.cube", "--size", SMALL_ARG)

        assert done.returncode == 2
        assert done.stdout == ""
        assert done.stderr == refusal("look.cube already exists and was not touched")
        assert (tmp_path / "look.cube").read_text() == "keep me"

    def test_a_value_out_of_range_ends_with_status_two_and_nothing_written(
        self, tmp_path: Path, run_program: RunProgram
    ) -> None:
        done = run_program("look.cube", "--contrast", "3")

        assert done.returncode == 2
        assert done.stdout == ""
        assert done.stderr == refusal("contrast must be within 0.5..2, got 3.0")
        assert list(tmp_path.iterdir()) == []

    def test_a_missing_argument_ends_with_status_two_and_the_usage(
        self, run_program: RunProgram
    ) -> None:
        done = run_program()

        assert done.returncode == 2
        assert done.stdout == ""
        assert done.stderr.startswith("usage: dvr-make-look ")
        assert "the following arguments are required: out" in done.stderr

    def test_the_help_ends_with_status_zero(self, run_program: RunProgram) -> None:
        done = run_program("--help")

        assert done.returncode == 0
        assert done.stdout.startswith("usage: dvr-make-look ")
        assert done.stderr == ""
