"""Reads data/names.json into the name lists and reports every faulty part of the file."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from dramakit.errors import DataFileError
from dramakit.jsondata import (
    as_list,
    as_object,
    as_text,
    as_texts,
    broken,
    guarded,
    read_each,
    read_fact,
)
from dramakit.names import NameList, NameSet
from dramakit.strict_json import read_json_file

LOG = logging.getLogger(__name__)

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "data" / "names.json"

NamesSource = Callable[[], NameSet]

_TOP_KEYS = ("name", "language", "what", "lists")
_LIST_KEYS = ("id", "what", "evidence")
_LIST_OPTIONAL_KEYS = ("given", "family", "full")


def load_names(path: Path | None = None) -> NameSet:
    """Loads the shipped name lists, or the file at `path`; a broken file raises DataFileError."""
    target = DEFAULT_PATH if path is None else path
    try:
        data = read_json_file(target, "the names file")
    except (OSError, ValueError) as error:
        raise DataFileError(str(error)) from error
    names = parse_names(data, str(target))
    LOG.info("loaded %d name lists for %s from %s", len(names.lists), names.language, target)
    return names


def parse_names(data: object, source: str) -> NameSet:
    """Builds the name set from decoded JSON; `source` only names the file in messages."""
    try:
        top = as_object(data, "the file", _TOP_KEYS)
    except ValueError as error:
        raise broken(source, [str(error)]) from error
    problems: list[str] = []
    name = guarded(problems, lambda: as_text(top["name"], "name"), "")
    language = guarded(problems, lambda: as_text(top["language"], "language"), "")
    what = guarded(problems, lambda: as_text(top["what"], "what"), "")
    raw_lists: list[object] = guarded(problems, lambda: as_list(top["lists"], "lists"), [])
    lists = read_each(problems, "lists", raw_lists, _name_list)
    if problems:
        raise broken(source, problems)
    try:
        return NameSet(name=name, language=language, what=what, lists=tuple(lists))
    except ValueError as error:
        raise broken(source, [str(error)]) from error


def _name_list(raw: object) -> NameList:
    obj = as_object(raw, "the list", _LIST_KEYS, _LIST_OPTIONAL_KEYS)
    return NameList(
        id=as_text(obj["id"], "id"),
        fact=read_fact(obj, "the list"),
        given=as_texts(obj.get("given", []), "given"),
        family=as_texts(obj.get("family", []), "family"),
        full=as_texts(obj.get("full", []), "full"),
    )
