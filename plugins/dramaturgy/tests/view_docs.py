"""Runs the view command and reads a rendered view back: its sections and its table cells."""

from __future__ import annotations

import io
import re
from collections.abc import Callable

import pytest
from dramakit.cli import CommandLine
from dramakit.sources import Sources, shipped_sources
from dramakit.view_cli import view_command

RunView = Callable[..., tuple[int, str, str]]

_CELL_BREAK = re.compile(r"(?<!\\)\|")


@pytest.fixture
def run_view() -> RunView:
    """Runs `dramakit view` on the arguments after the command; `data` serves other data files."""

    def run(*argv: str, data: Sources | None = None) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        command = CommandLine("dramakit", [view_command(data or shipped_sources())])
        status = command.run(["view", *argv], out, err)
        return status, out.getvalue(), err.getvalue()

    return run


def sections(view: str) -> dict[str, list[str]]:
    """The lines that are not blank under each `##` heading, by heading."""
    found: dict[str, list[str]] = {}
    heading = ""
    for line in view.splitlines():
        if line.startswith("## "):
            heading = line[3:]
            found[heading] = []
        elif heading and line:
            found[heading].append(line)
    return found


def cells(row: str) -> list[str]:
    """The cells of a table row, an escaped pipe turned back into a pipe."""
    return [cell.strip().replace("\\|", "|") for cell in _CELL_BREAK.split(row)[1:-1]]


def headings_of(table: list[str]) -> list[str]:
    return cells(table[0])


def table_in(lines: list[str]) -> list[str]:
    """The lines of the table among the lines of a section, which may also hold notes."""
    return [line for line in lines if line.startswith("|")]


def rows_of(lines: list[str]) -> list[dict[str, str]]:
    """The rows of the table among the lines, each as its cells by heading."""
    table = table_in(lines)
    headings = headings_of(table)
    return [dict(zip(headings, cells(row), strict=True)) for row in table[2:]]


def notes_in(lines: list[str]) -> list[str]:
    """The bullet notes among the lines of a section."""
    return [line[2:] for line in lines if line.startswith("- ")]
