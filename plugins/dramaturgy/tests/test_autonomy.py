"""The `autonomy` command: the run contract the user gave once, shown and recorded."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest
from dramakit.app import build_command_line
from dramakit.autonomy import ASK_EVERYTHING, AUTONOMY_NAME
from dramakit.cli import EXIT_OK, EXIT_USAGE
from stage_docs import write_cut as write_cut  # the fixture

WriteCut = Callable[..., Path]
RunAutonomy = Callable[..., tuple[int, str, str]]
DAY = date(2026, 11, 13)
FULL = ("--gates", "brief-and-final", "--takes", "flagged", "--findings", "auto-fix")


@pytest.fixture
def run() -> RunAutonomy:
    def go(*argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        program = build_command_line(today=lambda: DAY, only="autonomy")
        status = program.run(["autonomy", *argv], out, err)
        return status, out.getvalue(), err.getvalue()

    return go


@pytest.fixture
def package(write_cut: WriteCut) -> Path:
    return write_cut("brief")


class TestShow:
    def test_without_a_contract_every_question_is_asked(
        self, run: RunAutonomy, package: Path
    ) -> None:
        assert run(str(package)) == (EXIT_OK, ASK_EVERYTHING + "\n", "")

    def test_a_recorded_contract_is_shown_with_the_users_words(
        self, run: RunAutonomy, package: Path
    ) -> None:
        run(str(package), *FULL, "--words", "only the brief and the end")

        status, out, _ = run(str(package))

        assert status == EXIT_OK
        assert out == (
            "gates brief-and-final, takes flagged, findings auto-fix; set 2026-11-13, "
            "in the user's words: only the brief and the end\n"
        )


class TestRecord:
    def test_the_file_beside_the_package_holds_the_answers(
        self, run: RunAutonomy, package: Path
    ) -> None:
        status, out, _ = run(str(package), *FULL, "--words", "go")

        assert status == EXIT_OK
        assert out.startswith(f"run contract written to {package.parent / AUTONOMY_NAME}: ")
        assert json.loads((package.parent / AUTONOMY_NAME).read_text()) == {
            "format": 1,
            "gates": "brief-and-final",
            "takes": "flagged",
            "findings": "auto-fix",
            "words": "go",
            "set_on": "2026-11-13",
        }

    def test_a_later_record_replaces_the_earlier(self, run: RunAutonomy, package: Path) -> None:
        run(str(package), *FULL, "--words", "go")
        run(
            str(package),
            *("--gates", "every", "--takes", "every", "--findings", "ask"),
            *("--words", "ask me everything"),
        )

        assert run(str(package))[1].startswith("gates every, takes every, findings ask;")

    def test_a_partial_contract_is_refused_and_nothing_is_written(
        self, run: RunAutonomy, package: Path
    ) -> None:
        status, out, err = run(str(package), "--gates", "final-only", "--words", "go")

        assert (status, out) == (EXIT_USAGE, "")
        assert "--takes, --findings missing" in err
        assert not (package.parent / AUTONOMY_NAME).exists()

    def test_empty_words_are_refused(self, run: RunAutonomy, package: Path) -> None:
        status, _, err = run(str(package), *FULL, "--words", "  ")

        assert status == EXIT_USAGE
        assert "the user's words must be a non-empty text" in err

    def test_a_missing_package_is_refused(self, run: RunAutonomy, tmp_path: Path) -> None:
        status, _, err = run(str(tmp_path / "none.json"), *FULL, "--words", "go")

        assert status == EXIT_USAGE
        assert "no such package file" in err
