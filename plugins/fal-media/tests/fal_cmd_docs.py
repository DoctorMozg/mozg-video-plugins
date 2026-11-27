"""Runs a falkit command the way the command line does, in process, and reads what it printed."""

from __future__ import annotations

import io
import json
from collections.abc import Mapping
from typing import NamedTuple

from falkit.cli import build_parser, execute
from falkit.command import Command


class Result(NamedTuple):
    status: int
    out: str
    err: str


def run(command: Command, *argv: str) -> Result:
    """Parses the line as `falkit` would and runs the command on it."""
    args = build_parser([command]).parse_args([command.name, *argv])
    out, err = io.StringIO(), io.StringIO()
    status = execute(command, args, out, err)
    return Result(status, out.getvalue(), err.getvalue())


def document_of(result: Result) -> dict[str, object]:
    document = json.loads(result.out)
    assert isinstance(document, dict)
    return document


def object_at(document: Mapping[str, object], key: str) -> dict[str, object]:
    """The object under a key of a printed document."""
    found = document[key]
    assert isinstance(found, dict)
    return found


def objects_at(document: Mapping[str, object], key: str) -> list[dict[str, object]]:
    """The list of objects under a key of a printed document."""
    found = document[key]
    assert isinstance(found, list)
    assert all(isinstance(item, dict) for item in found)
    return found
