"""dvr-music-plan: the sections file it reads, the request it writes and how it ends."""

from __future__ import annotations

import io
import json
import logging
import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from dvrkit import music_plan_cli
from dvrkit.music_plan import INSTRUMENTAL, Request, Section
from dvrkit.music_plan_cli import (
    PROG,
    build_parser,
    execute,
    main,
    read_sections,
    write_request,
)
from dvrkit.strict_json import RepeatedKeyError, StrictJsonError

LOGGER = "dvrkit.music_plan_cli"
SOURCE_FOLDER = Path(music_plan_cli.__file__).resolve().parents[1]
KEYS = "name, bars, direction, styles and optionally adherence"
SECTIONS: list[dict[str, Any]] = [
    {
        "name": "Intro",
        "bars": 2,
        "direction": "a single deep impact, then a dark drone",
        "styles": ["dark", "sparse"],
    },
    {
        "name": "Verse",
        "bars": 3,
        "direction": "minimal and restrained",
        "styles": ["minimal"],
        "adherence": "medium",
    },
]
# At 120 BPM a bar lasts 2000 ms: the two sections last 4000 and 6000 ms, a sixth of a minute.
REQUEST: Request = {
    "composition_plan": {
        "chunks": [
            {
                "text": "[Intro]\n{a single deep impact, then a dark drone}",
                "duration_ms": 4000,
                "positive_styles": ["dark", "sparse"],
                "negative_styles": list(INSTRUMENTAL),
                "context_adherence": "high",
            },
            {
                "text": "[Verse]\n{minimal and restrained}",
                "duration_ms": 6000,
                "positive_styles": ["minimal"],
                "negative_styles": list(INSTRUMENTAL),
                "context_adherence": "medium",
            },
        ]
    },
    "seed": 3,
    "output_format": "mp3_48000_192",
}
MINUTES = "0.16667\n"
Program = Callable[..., "subprocess.CompletedProcess[str]"]
Run = Callable[[list[str]], tuple[int, str, str]]


def exactly(message: str) -> str:
    """A pattern that matches the whole of `message` and nothing else."""
    return f"^{re.escape(message)}$"


def setting(arguments: list[str], option: str, value: str) -> list[str]:
    """A copy of the arguments with the value of `option` replaced."""
    changed = list(arguments)
    changed[changed.index(option) + 1] = value
    return changed


def without(arguments: list[str], option: str) -> list[str]:
    """A copy of the arguments with `option` and its value taken out."""
    at = arguments.index(option)
    return arguments[:at] + arguments[at + 2 :]


@pytest.fixture
def write_sections(tmp_path: Path) -> Callable[..., Path]:
    """Writes a sections file: JSON for anything but text and bytes, which go in as they are."""

    def write(content: object = SECTIONS, name: str = "sections.json") -> Path:
        path = tmp_path / name
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content if isinstance(content, str) else json.dumps(content))
        return path

    return write


@pytest.fixture
def sections_path(write_sections: Callable[..., Path]) -> Path:
    return write_sections()


@pytest.fixture
def out_path(tmp_path: Path) -> Path:
    return tmp_path / "request.json"


@pytest.fixture
def arguments(sections_path: Path, out_path: Path) -> list[str]:
    return ["--sections", str(sections_path), "--seed", "3", "--bpm", "120", "--out", str(out_path)]


@pytest.fixture
def run() -> Run:
    def run_command(argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        code = execute(build_parser().parse_args(argv), out, err)
        return code, out.getvalue(), err.getvalue()

    return run_command


@pytest.fixture
def logging_calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: calls.append(kwargs))
    return calls


class TestParser:
    def test_it_is_named_for_the_command(self) -> None:
        assert build_parser().prog == PROG == "dvr-music-plan"

    def test_every_option_comes_with_its_value_typed(self, arguments: list[str]) -> None:
        got = build_parser().parse_args(arguments)
        assert (got.seed, got.bpm) == (3, 120.0)
        assert isinstance(got.bpm, float)
        assert (got.sections.name, got.out.name) == ("sections.json", "request.json")
        assert isinstance(got.sections, Path)
        assert isinstance(got.out, Path)

    def test_the_format_is_mp3_unless_told_otherwise_and_it_is_quiet(
        self, arguments: list[str]
    ) -> None:
        got = build_parser().parse_args(arguments)
        assert (got.output_format, got.verbose) == ("mp3_48000_192", False)

    def test_a_format_and_verbosity_can_be_asked_for(self, arguments: list[str]) -> None:
        got = build_parser().parse_args([*arguments, "--output-format", "pcm_44100", "-v"])
        assert (got.output_format, got.verbose) == ("pcm_44100", True)
        assert build_parser().parse_args([*arguments, "--verbose"]).verbose is True

    @pytest.mark.parametrize("option", ["--sections", "--seed", "--bpm", "--out"])
    def test_each_required_option_is_required(
        self, arguments: list[str], option: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(without(arguments, option))
        assert stop.value.code == 2
        assert f"the following arguments are required: {option}" in capsys.readouterr().err

    @pytest.mark.parametrize(
        ("option", "value", "kind"),
        [("--seed", "many", "int"), ("--seed", "1.5", "int"), ("--bpm", "fast", "float")],
    )
    def test_a_value_of_the_wrong_kind_is_a_usage_mistake(
        self,
        arguments: list[str],
        option: str,
        value: str,
        kind: str,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(setting(arguments, option, value))
        assert stop.value.code == 2
        assert f"argument {option}: invalid {kind} value: '{value}'" in capsys.readouterr().err

    def test_the_help_names_the_keys_of_a_section_and_the_exit_statuses(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(["--help"])
        text = " ".join(capsys.readouterr().out.split())
        assert stop.value.code == 0
        assert f"path of a JSON file holding a list of section objects with the keys {KEYS}" in text
        assert "--sections FILE" in text
        assert "Exit status: 0 written, 2 nothing was written." in text


class TestReadSections:
    def test_the_sections_come_back_in_the_order_of_the_file(self, sections_path: Path) -> None:
        assert read_sections(sections_path) == [
            Section("Intro", 2, "a single deep impact, then a dark drone", ("dark", "sparse")),
            Section("Verse", 3, "minimal and restrained", ("minimal",), "medium"),
        ]

    def test_the_styles_are_kept_as_a_tuple_and_the_adherence_defaults_to_high(
        self, sections_path: Path
    ) -> None:
        first, second = read_sections(sections_path)
        assert first.styles == ("dark", "sparse")
        assert (first.adherence, second.adherence) == ("high", "medium")

    def test_a_section_with_no_styles_is_fine(self, write_sections: Callable[..., Path]) -> None:
        path = write_sections([{"name": "A", "bars": 1, "direction": "d", "styles": []}])
        assert read_sections(path)[0].styles == ()

    def test_text_in_any_script_is_read_as_it_was_written(
        self, write_sections: Callable[..., Path]
    ) -> None:
        entry = {
            "name": "Припев",
            "bars": 2,
            "direction": "ドロップ \U0001f3b5",
            "styles": ["тихо"],
        }
        assert read_sections(write_sections([entry]))[0] == Section(
            "Припев", 2, "ドロップ \U0001f3b5", ("тихо",)
        )

    def test_a_byte_order_mark_in_front_of_the_json_is_ignored(
        self, write_sections: Callable[..., Path]
    ) -> None:
        path = write_sections(b"\xef\xbb\xbf" + json.dumps(SECTIONS).encode())
        assert [part.name for part in read_sections(path)] == ["Intro", "Verse"]

    def test_the_file_may_be_laid_out_any_way_at_all(
        self, write_sections: Callable[..., Path]
    ) -> None:
        path = write_sections("\n\n  " + json.dumps(SECTIONS, indent=4) + "\n\n")
        assert len(read_sections(path)) == 2

    def test_reading_is_logged_with_the_count_and_the_file(
        self, sections_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger=LOGGER)
        read_sections(sections_path)
        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (logging.INFO, f"read 2 sections from {sections_path}")
        ]

    def test_a_file_that_is_not_there_is_an_os_error_naming_it(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError, match=r"nope\.json"):
            read_sections(tmp_path / "nope.json")

    def test_a_folder_is_an_os_error_too(self, tmp_path: Path) -> None:
        with pytest.raises(IsADirectoryError):
            read_sections(tmp_path)

    @pytest.mark.parametrize("raw", [b"\xff\xfe[]", b"[\x80]", "[]".encode("utf-16")])
    def test_bytes_that_are_not_utf8_are_refused_by_name(
        self, write_sections: Callable[..., Path], raw: bytes
    ) -> None:
        path = write_sections(raw)
        with pytest.raises(
            ValueError, match=re.escape(f"{path} is not UTF-8 text: ") + ".+"
        ) as refused:
            read_sections(path)
        assert isinstance(refused.value.__cause__, UnicodeDecodeError)

    @pytest.mark.parametrize("text", ["", "   ", "[", "[1,]", "nope", "{'a': 1}", "[1] [2]"])
    def test_text_that_is_not_json_is_refused_by_name(
        self, write_sections: Callable[..., Path], text: str
    ) -> None:
        path = write_sections(text)
        with pytest.raises(
            ValueError, match=re.escape(f"{path} is not valid JSON: ") + ".+"
        ) as refused:
            read_sections(path)
        assert isinstance(refused.value.__cause__, json.JSONDecodeError)

    def test_json_nested_beyond_what_python_can_read_is_not_valid_either(
        self, write_sections: Callable[..., Path]
    ) -> None:
        path = write_sections("[" * 100_000)
        with pytest.raises(
            ValueError, match=re.escape(f"{path} is not valid JSON: ") + ".+"
        ) as refused:
            read_sections(path)
        assert isinstance(refused.value.__cause__, StrictJsonError)

    @pytest.mark.parametrize(
        ("text", "key"),
        [
            ('[{"name": "A", "name": "B", "bars": 1, "direction": "d", "styles": []}]', "name"),
            ('[{"name": "A", "bars": 1, "bars": 2, "direction": "d", "styles": []}]', "bars"),
            (
                '[{"name": "A", "bars": 1, "direction": "d", "styles": [], "styles": ["x"]}]',
                "styles",
            ),
        ],
        ids=["name", "bars", "styles"],
    )
    def test_a_key_given_twice_in_a_section_is_refused_by_name(
        self, write_sections: Callable[..., Path], text: str, key: str
    ) -> None:
        path = write_sections(text)

        with pytest.raises(
            ValueError, match=exactly(f"{path} repeats the key {key!r} inside one object")
        ) as refused:
            read_sections(path)

        assert isinstance(refused.value.__cause__, RepeatedKeyError)

    @pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity", "1e999"])
    def test_a_number_json_does_not_have_is_refused_before_any_section_is_built(
        self, write_sections: Callable[..., Path], literal: str
    ) -> None:
        text = '[{"name": "A", "bars": ' + literal + ', "direction": "d", "styles": []}]'
        path = write_sections(text)

        with pytest.raises(
            ValueError, match=re.escape(f"{path} is not valid JSON: ") + ".+"
        ) as refused:
            read_sections(path)

        assert isinstance(refused.value.__cause__, StrictJsonError)

    @pytest.mark.parametrize("content", [{"name": "A"}, 5, "text", None, True])
    def test_the_json_must_be_a_list(
        self, write_sections: Callable[..., Path], content: object
    ) -> None:
        path = write_sections(json.dumps(content))
        with pytest.raises(
            ValueError, match=re.escape(f"{path} must hold a JSON list of sections, got ")
        ):
            read_sections(path)

    def test_what_was_found_instead_of_a_list_is_shown_in_short(
        self, write_sections: Callable[..., Path]
    ) -> None:
        path = write_sections({"sections": list(range(1000))})
        with pytest.raises(ValueError, match=r"got \{'sections': \[0, 1, 2, 3, 4, 5, \.\.\.\]\}$"):
            read_sections(path)

    def test_an_empty_list_has_no_sections(self, write_sections: Callable[..., Path]) -> None:
        path = write_sections([])
        with pytest.raises(ValueError, match=exactly(f"{path} lists no sections")):
            read_sections(path)

    @pytest.mark.parametrize(
        ("entry", "shown"),
        [
            (5, "5"),
            ("Intro", "'Intro'"),
            (None, "None"),
            ([1], "[1]"),
            (True, "True"),
            (1.5, "1.5"),
        ],
    )
    def test_every_section_must_be_a_json_object(
        self, write_sections: Callable[..., Path], entry: object, shown: str
    ) -> None:
        path = write_sections([SECTIONS[0], entry])
        message = f"{path}: sections[1]: must be a JSON object with the keys {KEYS}, got {shown}"
        with pytest.raises(ValueError, match=exactly(message)):
            read_sections(path)

    def test_a_long_entry_is_shown_in_short(self, write_sections: Callable[..., Path]) -> None:
        path = write_sections([["x" * 500] * 50])
        with pytest.raises(ValueError, match=r"got \['x+\.\.\.x+', 'x+\.\.\.x+', .*\.\.\.\]$"):
            read_sections(path)

    def test_unknown_keys_are_named_in_alphabetical_order(
        self, write_sections: Callable[..., Path]
    ) -> None:
        stray = {"volume": 1, "colour": "red", "tempo": 3, "mood": "x", "zeta": 0, "alpha": 1}
        path = write_sections([{**SECTIONS[0], **stray}])
        listed = "['alpha', 'colour', 'mood', 'tempo', 'volume', 'zeta']"
        message = f"{path}: sections[0]: unknown keys {listed}; the keys are {KEYS}"
        with pytest.raises(ValueError, match=exactly(message)):
            read_sections(path)

    def test_a_misspelt_key_is_both_unknown_and_missing_and_the_unknown_one_is_reported(
        self, write_sections: Callable[..., Path]
    ) -> None:
        entry = {"name": "A", "bars": 1, "direction": "d", "style": ["x"]}
        path = write_sections([entry])
        with pytest.raises(ValueError, match=r"unknown keys \['style'\]; the keys are"):
            read_sections(path)

    @pytest.mark.parametrize(
        ("gone", "listed"),
        [
            (["name"], "['name']"),
            (["styles"], "['styles']"),
            (["bars", "direction"], "['bars', 'direction']"),
            (["name", "bars", "direction", "styles"], "['name', 'bars', 'direction', 'styles']"),
        ],
    )
    def test_missing_keys_are_named_in_the_order_a_section_is_written(
        self, write_sections: Callable[..., Path], gone: list[str], listed: str
    ) -> None:
        entry = {key: value for key, value in SECTIONS[0].items() if key not in gone}
        path = write_sections([SECTIONS[0], entry])
        message = f"{path}: sections[1]: missing keys {listed}; the keys are {KEYS}"
        with pytest.raises(ValueError, match=exactly(message)):
            read_sections(path)

    def test_an_empty_object_misses_every_required_key(
        self, write_sections: Callable[..., Path]
    ) -> None:
        path = write_sections([{}])
        with pytest.raises(
            ValueError, match=r"missing keys \['name', 'bars', 'direction', 'styles'\]"
        ):
            read_sections(path)

    @pytest.mark.parametrize(
        ("styles", "shown"),
        [
            ("dark", "'dark'"),
            (None, "None"),
            ({"a": 1}, "{'a': 1}"),
            (5, "5"),
            ("x" * 500, "'xxxxxxxxxxxx...xxxxxxxxxxxxx'"),
        ],
        ids=["text", "null", "object", "number", "long text shown in short"],
    )
    def test_the_styles_must_be_a_list(
        self, write_sections: Callable[..., Path], styles: object, shown: str
    ) -> None:
        path = write_sections([{**SECTIONS[0], "styles": styles}])
        message = f"{path}: sections[0]: styles must be a list of text, got {shown}"
        with pytest.raises(ValueError, match=exactly(message)):
            read_sections(path)

    @pytest.mark.parametrize(
        ("change", "complaint"),
        [
            ({"bars": 0}, "Section.bars must be a whole number, 1 or more, got 0"),
            ({"bars": 2.0}, "Section.bars must be a whole number, 1 or more, got 2.0"),
            ({"bars": "2"}, "Section.bars must be a whole number, 1 or more, got '2'"),
            ({"bars": True}, "Section.bars must be a whole number, 1 or more, got True"),
            ({"bars": None}, "Section.bars must be a whole number, 1 or more, got None"),
            ({"name": ""}, "Section.name must be a non-empty text, got ''"),
            ({"name": "A]"}, "Section.name must be one line without [ or ], got 'A]'"),
            ({"direction": "a}"}, "Section.direction must be one line without { or }, got 'a}'"),
            (
                {"direction": "a\nb"},
                "Section.direction must be one line without { or }, got 'a\\nb'",
            ),
            ({"styles": ["ok", 5]}, "Section.styles[1] must be a non-empty text, got 5"),
            ({"adherence": " "}, "Section.adherence must be a non-empty text, got ' '"),
        ],
    )
    def test_a_section_that_is_not_valid_is_refused_with_its_place_in_the_file(
        self, write_sections: Callable[..., Path], change: dict[str, Any], complaint: str
    ) -> None:
        path = write_sections([SECTIONS[1], {**SECTIONS[0], **change}])
        with pytest.raises(
            ValueError, match=exactly(f"{path}: sections[1]: {complaint}")
        ) as refused:
            read_sections(path)
        assert str(refused.value.__cause__) == complaint

    def test_the_first_bad_section_is_the_one_reported(
        self, write_sections: Callable[..., Path]
    ) -> None:
        path = write_sections([SECTIONS[0], {"name": "x"}, 5])
        with pytest.raises(ValueError, match=r"sections\[1\]: missing keys"):
            read_sections(path)


class TestWriteRequest:
    def test_the_request_is_written_as_indented_json_with_a_final_newline(
        self, out_path: Path
    ) -> None:
        write_request(out_path, REQUEST)
        assert out_path.read_text() == json.dumps(REQUEST, indent=2) + "\n"

    def test_the_keys_stay_in_the_order_of_the_request(self, out_path: Path) -> None:
        write_request(out_path, REQUEST)
        assert list(json.loads(out_path.read_text())) == [
            "composition_plan",
            "seed",
            "output_format",
        ]

    def test_a_file_in_the_way_is_refused_and_left_as_it_was(self, out_path: Path) -> None:
        out_path.write_text("precious")
        message = f"{out_path} already exists and is never overwritten; name a new file"
        with pytest.raises(ValueError, match=exactly(message)) as refused:
            write_request(out_path, REQUEST)
        assert isinstance(refused.value.__cause__, FileExistsError)
        assert out_path.read_text() == "precious"

    def test_a_dangling_link_in_the_way_is_not_followed(
        self, tmp_path: Path, out_path: Path
    ) -> None:
        out_path.symlink_to(tmp_path / "elsewhere.json")
        with pytest.raises(ValueError, match="already exists"):
            write_request(out_path, REQUEST)
        assert not (tmp_path / "elsewhere.json").exists()

    def test_a_folder_that_is_not_there_is_an_os_error(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            write_request(tmp_path / "missing" / "request.json", REQUEST)

    def test_writing_is_logged_with_the_file(
        self, out_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger=LOGGER)
        write_request(out_path, REQUEST)
        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (logging.INFO, f"wrote the request to {out_path}")
        ]

    def test_a_refused_write_is_not_logged_as_done(
        self, out_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        out_path.write_text("precious")
        caplog.set_level(logging.DEBUG, logger=LOGGER)
        with pytest.raises(ValueError, match="already exists"):
            write_request(out_path, REQUEST)
        assert caplog.records == []


class TestExecute:
    def test_it_writes_the_request_and_prints_the_minutes_it_will_bill(
        self, arguments: list[str], out_path: Path, run: Run
    ) -> None:
        code, out, err = run(arguments)
        assert (code, out, err) == (0, MINUTES, "")
        assert json.loads(out_path.read_text()) == REQUEST

    def test_the_file_is_the_json_indented_by_two_with_a_final_newline(
        self, arguments: list[str], out_path: Path, run: Run
    ) -> None:
        run(arguments)
        assert out_path.read_text() == json.dumps(REQUEST, indent=2) + "\n"

    def test_the_file_holds_only_ascii_so_that_no_tool_misreads_it(
        self,
        write_sections: Callable[..., Path],
        arguments: list[str],
        out_path: Path,
        run: Run,
    ) -> None:
        sections = [{"name": "Припев", "bars": 2, "direction": "ドロップ", "styles": ["тихо"]}]
        path = write_sections(sections)
        assert run(setting(arguments, "--sections", str(path)))[0] == 0
        written = out_path.read_bytes()
        assert written.isascii()
        chunk = json.loads(written)["composition_plan"]["chunks"][0]
        assert chunk["text"] == "[Припев]\n{ドロップ}"

    @pytest.mark.parametrize(
        ("bpm", "minutes"), [("120", "0.50000\n"), ("136.5", "0.43952\n"), ("60", "1.00000\n")]
    )
    def test_the_minutes_are_printed_to_five_places(
        self,
        write_sections: Callable[..., Path],
        arguments: list[str],
        run: Run,
        bpm: str,
        minutes: str,
    ) -> None:
        demo: list[dict[str, object]] = [
            {"name": "A", "bars": bars, "direction": "d", "styles": []}
            for bars in (2, 3, 2, 2, 2, 2, 2)
        ]
        both = setting(setting(arguments, "--sections", str(write_sections(demo))), "--bpm", bpm)
        assert run(both)[1:] == (minutes, "")

    def test_the_seed_and_the_format_asked_for_are_in_the_file(
        self, arguments: list[str], out_path: Path, run: Run
    ) -> None:
        run([*setting(arguments, "--seed", "0"), "--output-format", "pcm_44100"])
        written = json.loads(out_path.read_text())
        assert (written["seed"], written["output_format"]) == (0, "pcm_44100")

    def test_the_tempo_asked_for_sets_the_lengths(
        self, arguments: list[str], out_path: Path, run: Run
    ) -> None:
        run(setting(arguments, "--bpm", "90"))
        chunks = json.loads(out_path.read_text())["composition_plan"]["chunks"]
        assert [chunk["duration_ms"] for chunk in chunks] == [5333, 8000]

    def test_the_progress_is_logged_for_whoever_asks_with_dash_v(
        self,
        arguments: list[str],
        out_path: Path,
        run: Run,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        caplog.set_level(logging.INFO, logger=LOGGER)
        run(arguments)
        assert caplog.messages[-1] == f"wrote the request to {out_path}"

    def test_a_file_in_the_way_is_never_overwritten(
        self, arguments: list[str], out_path: Path, run: Run
    ) -> None:
        out_path.write_text("precious")
        code, out, err = run(arguments)
        assert (code, out) == (2, "")
        assert (
            err == f"{PROG}: {out_path} already exists and is never overwritten; name a new file\n"
        )
        assert out_path.read_text() == "precious"

    def test_a_folder_in_the_way_is_refused_the_same_way(
        self, arguments: list[str], tmp_path: Path, run: Run
    ) -> None:
        code, out, err = run(setting(arguments, "--out", str(tmp_path)))
        assert (code, out) == (2, "")
        assert (
            err == f"{PROG}: {tmp_path} already exists and is never overwritten; name a new file\n"
        )

    def test_a_folder_that_is_not_there_is_refused_with_the_system_reason(
        self, arguments: list[str], tmp_path: Path, run: Run
    ) -> None:
        target = tmp_path / "missing" / "request.json"
        code, out, err = run(setting(arguments, "--out", str(target)))
        assert (code, out) == (2, "")
        assert err == f"{PROG}: [Errno 2] No such file or directory: '{target}'\n"
        assert not target.parent.exists()

    @pytest.mark.skipif(os.geteuid() == 0, reason="the superuser writes anywhere")
    def test_a_folder_that_cannot_be_written_to_is_refused_with_the_system_reason(
        self, arguments: list[str], tmp_path: Path, run: Run
    ) -> None:
        locked = tmp_path / "locked"
        locked.mkdir(mode=0o500)
        code, out, err = run(setting(arguments, "--out", str(locked / "request.json")))
        assert (code, out) == (2, "")
        assert err.startswith(f"{PROG}: [Errno 13] Permission denied: ")

    def test_a_sections_file_that_is_not_there_is_refused_and_nothing_is_written(
        self,
        arguments: list[str],
        tmp_path: Path,
        out_path: Path,
        run: Run,
    ) -> None:
        gone = tmp_path / "gone.json"
        code, out, err = run(setting(arguments, "--sections", str(gone)))
        assert (code, out) == (2, "")
        assert err == f"{PROG}: [Errno 2] No such file or directory: '{gone}'\n"
        assert not out_path.exists()

    @pytest.mark.skipif(os.geteuid() == 0, reason="the superuser reads anything")
    def test_a_sections_file_that_cannot_be_read_is_refused_with_the_system_reason(
        self, arguments: list[str], sections_path: Path, out_path: Path, run: Run
    ) -> None:
        sections_path.chmod(0)
        code, out, err = run(arguments)
        assert (code, out) == (2, "")
        assert err.startswith(f"{PROG}: [Errno 13] Permission denied: ")
        assert not out_path.exists()

    def test_a_sections_file_that_is_not_json_is_refused_and_nothing_is_written(
        self,
        write_sections: Callable[..., Path],
        arguments: list[str],
        out_path: Path,
        run: Run,
    ) -> None:
        path = write_sections("[{")
        code, out, err = run(setting(arguments, "--sections", str(path)))
        assert (code, out) == (2, "")
        assert err.startswith(f"{PROG}: {path} is not valid JSON: ")
        assert err.count("\n") == 1
        assert not out_path.exists()

    def test_a_bad_section_is_refused_with_its_place_and_nothing_is_written(
        self,
        write_sections: Callable[..., Path],
        arguments: list[str],
        out_path: Path,
        run: Run,
    ) -> None:
        path = write_sections([SECTIONS[0], {**SECTIONS[1], "bars": 0}])
        code, out, err = run(setting(arguments, "--sections", str(path)))
        assert (code, out) == (2, "")
        want = (
            f"{PROG}: {path}: sections[1]: Section.bars must be a whole number, 1 or more, got 0\n"
        )
        assert err == want
        assert not out_path.exists()

    def test_a_tempo_that_makes_a_chunk_too_short_is_refused_and_nothing_is_written(
        self, arguments: list[str], out_path: Path, run: Run
    ) -> None:
        code, out, err = run(setting(arguments, "--bpm", "400"))
        assert (code, out) == (2, "")
        assert err == (
            f"{PROG}: sections[0] ('Intro') would last 1200 ms at 400.0 bpm, "
            "outside 3000-120000 ms; change its bars or the tempo\n"
        )
        assert not out_path.exists()

    @pytest.mark.parametrize("bpm", ["0", "-5", "nan", "inf"])
    def test_a_tempo_that_is_no_positive_number_is_refused(
        self,
        arguments: list[str],
        out_path: Path,
        run: Run,
        bpm: str,
    ) -> None:
        code, out, err = run(setting(arguments, "--bpm", bpm))
        assert (code, out) == (2, "")
        assert err.startswith(f"{PROG}: bpm must be a positive number, got ")
        assert not out_path.exists()

    def test_a_negative_seed_is_refused_and_nothing_is_written(
        self, arguments: list[str], out_path: Path, run: Run
    ) -> None:
        code, out, err = run(setting(arguments, "--seed", "-1"))
        assert (code, out) == (2, "")
        assert err == f"{PROG}: seed must be a whole number, 0 or more, got -1\n"
        assert not out_path.exists()

    def test_a_blank_format_is_refused_and_nothing_is_written(
        self, arguments: list[str], out_path: Path, run: Run
    ) -> None:
        code, out, err = run([*arguments, "--output-format", " "])
        assert (code, out) == (2, "")
        assert err == f"{PROG}: output_format must be a non-empty text, got ' '\n"
        assert not out_path.exists()

    @pytest.mark.parametrize("content", ["[", "[]", "{}", "[5]", '[{"name": "A"}]'])
    def test_every_refusal_is_one_line_on_stderr_and_exit_status_two(
        self,
        write_sections: Callable[..., Path],
        arguments: list[str],
        out_path: Path,
        run: Run,
        content: str,
    ) -> None:
        code, out, err = run(setting(arguments, "--sections", str(write_sections(content))))
        assert (code, out) == (2, "")
        assert err.startswith(f"{PROG}: ")
        assert err.count("\n") == 1
        assert not out_path.exists()


class TestMain:
    def test_it_ends_with_status_zero_and_the_minutes_on_standard_output(
        self,
        arguments: list[str],
        out_path: Path,
        logging_calls: list[dict[str, Any]],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        code = main(arguments)
        shown = capsys.readouterr()
        assert (code, shown.out, shown.err) == (0, MINUTES, "")
        assert json.loads(out_path.read_text()) == REQUEST

    def test_a_refusal_goes_to_standard_error_and_makes_it_end_with_status_two(
        self,
        arguments: list[str],
        out_path: Path,
        logging_calls: list[dict[str, Any]],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        out_path.write_text("precious")
        code = main(arguments)
        shown = capsys.readouterr()
        assert (code, shown.out) == (2, "")
        assert (
            shown.err
            == f"{PROG}: {out_path} already exists and is never overwritten; name a new file\n"
        )

    def test_the_arguments_default_to_the_command_line(
        self,
        arguments: list[str],
        out_path: Path,
        logging_calls: list[dict[str, Any]],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr("sys.argv", [PROG, *arguments])
        assert main() == 0
        assert json.loads(out_path.read_text()) == REQUEST

    def test_only_trouble_is_logged_unless_asked_for_with_dash_v(
        self, arguments: list[str], tmp_path: Path, logging_calls: list[dict[str, Any]]
    ) -> None:
        main(arguments)
        main([*setting(arguments, "--out", str(tmp_path / "second.json")), "-v"])
        assert [call["level"] for call in logging_calls] == [logging.ERROR, logging.DEBUG]
        assert all(call["stream"] is sys.stderr for call in logging_calls)

    def test_a_usage_mistake_exits_before_anything_is_set_up_or_written(
        self,
        arguments: list[str],
        out_path: Path,
        logging_calls: list[dict[str, Any]],
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            main(without(arguments, "--out"))
        assert stop.value.code == 2
        assert logging_calls == []
        assert not out_path.exists()


@pytest.fixture
def run_program(tmp_path: Path) -> Program:
    """Runs the module as a program from the test's own folder, so nothing lands anywhere else."""

    def run_it(*args: str) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, "PYTHONPATH": str(SOURCE_FOLDER)}
        command = [sys.executable, "-B", "-m", "dvrkit.music_plan_cli", *args]
        return subprocess.run(
            command, capture_output=True, text=True, env=env, timeout=60, check=False, cwd=tmp_path
        )

    return run_it


class TestAsProgram:
    """The module run the way the shell does: no wrapper script stands between."""

    def test_a_good_call_writes_the_request_and_prints_only_the_minutes(
        self, tmp_path: Path, sections_path: Path, run_program: Program
    ) -> None:
        done = run_program(
            "--sections", "sections.json", "--seed", "3", "--bpm", "120", "--out", "r.json"
        )
        assert (done.returncode, done.stdout, done.stderr) == (0, MINUTES, "")
        assert json.loads((tmp_path / "r.json").read_text()) == REQUEST

    def test_a_file_in_the_way_ends_with_status_two_and_the_reason(
        self, tmp_path: Path, sections_path: Path, run_program: Program
    ) -> None:
        (tmp_path / "r.json").write_text("precious")
        done = run_program(
            "--sections", "sections.json", "--seed", "3", "--bpm", "120", "--out", "r.json"
        )
        assert done.returncode == 2
        assert done.stdout == ""
        assert (
            done.stderr
            == f"{PROG}: r.json already exists and is never overwritten; name a new file\n"
        )
        assert (tmp_path / "r.json").read_text() == "precious"

    def test_a_missing_sections_file_ends_with_status_two_and_writes_nothing(
        self, tmp_path: Path, run_program: Program
    ) -> None:
        done = run_program(
            "--sections", "gone.json", "--seed", "3", "--bpm", "120", "--out", "r.json"
        )
        assert done.returncode == 2
        assert done.stderr == f"{PROG}: [Errno 2] No such file or directory: 'gone.json'\n"
        assert list(tmp_path.iterdir()) == []

    def test_dash_v_shows_what_was_read_planned_and_written(
        self, sections_path: Path, run_program: Program
    ) -> None:
        done = run_program(
            "--sections", "sections.json", "--seed", "3", "--bpm", "120", "--out", "r.json", "-v"
        )
        assert done.returncode == 0
        assert done.stdout == MINUTES
        assert done.stderr.splitlines() == [
            "INFO dvrkit.music_plan_cli: read 2 sections from sections.json",
            "INFO dvrkit.music_plan: music plan of 2 chunks, 10000 ms in all, at 120.0 bpm",
            "INFO dvrkit.music_plan_cli: wrote the request to r.json",
        ]

    def test_a_missing_option_ends_with_status_two_and_the_usage(
        self, run_program: Program
    ) -> None:
        done = run_program("--seed", "3")
        assert done.returncode == 2
        assert done.stdout == ""
        assert done.stderr.startswith(f"usage: {PROG} ")
        assert "the following arguments are required: --sections, --bpm, --out" in done.stderr

    def test_the_help_ends_with_status_zero(self, run_program: Program) -> None:
        done = run_program("--help")
        assert done.returncode == 0
        assert done.stderr == ""
        assert done.stdout.startswith(f"usage: {PROG} ")
