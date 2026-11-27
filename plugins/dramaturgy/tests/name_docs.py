"""Helpers of the names tests: the refusal of a file and the lists of its decoded JSON."""

from __future__ import annotations

from typing import Any, cast

import pytest
from dramakit.errors import DataFileError
from dramakit.names_loader import parse_names

Json = dict[str, Any]

SOURCE = "names.json"


def name_list(data: Json, list_id: str) -> Json:
    """The list of the file with this id, so that a test edits it by name and not by position."""
    return cast(Json, next(item for item in data["lists"] if item["id"] == list_id))


def only_names_of(item: Json, kept: str, name: str) -> Json:
    """Gives the list back with the one name of the one kind, so that a test leaves the rest out."""
    for kind in ("given", "family", "full"):
        item.pop(kind, None)
    item[kept] = [name]
    return item


def refused(data: object) -> str:
    with pytest.raises(DataFileError) as caught:
        parse_names(data, SOURCE)
    return str(caught.value)
