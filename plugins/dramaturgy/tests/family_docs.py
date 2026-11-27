"""Helpers of the family table tests: the edits of the small table and the refusal of a file."""

from __future__ import annotations

from typing import Any, cast

import pytest
from dramakit.errors import DataFileError
from dramakit.families_loader import parse_families
from dramakit.rates import RatePack

Json = dict[str, Any]

SOURCE = "families.json"


def parameter(data: Json, name: str) -> Json:
    return cast(Json, data["parameters"][name])


def template(data: Json, index: int = 0) -> Json:
    return cast(Json, data["templates"][index])


def refused(data: object, pack: RatePack) -> str:
    with pytest.raises(DataFileError) as caught:
        parse_families(data, SOURCE, pack)
    return str(caught.value)
