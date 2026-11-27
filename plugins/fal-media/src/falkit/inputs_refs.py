"""The strings of an input that stand for other media: `@ref:` and the local forms."""

from __future__ import annotations

import re
from typing import TypeGuard

from falkit.inputs_values import shown
from falkit.media_forms import FILE_PREFIX, PART_PREFIX, SLICE_PREFIX, TAIL_PREFIX
from falkit.plan_input import FORM_MARKS

_URL_NAMES = ("url", "urls")
_URL_SUFFIXES = ("_url", "_urls")
_INDEXES = re.compile(r"(?:\[[0-9]+\])+$")


def is_reference(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and value.startswith(FORM_MARKS)


def takes_url(field: str | None) -> bool:
    """The documents mark no URL field with `format`, but every one is named `url` or `*_url(s)`."""
    return field is not None and (field in _URL_NAMES or field.endswith(_URL_SUFFIXES))


def field_of(path: str) -> str:
    """The field that holds the value at a path such as `input/image_urls[1]`: `image_urls`."""
    return _INDEXES.sub("", path).rsplit("/", 1)[-1]


def _stands_for(reference: str) -> str:
    if reference.startswith(TAIL_PREFIX):
        return "the end of the video of another request"
    if reference.startswith(FILE_PREFIX):
        return "a local file"
    if reference.startswith(SLICE_PREFIX):
        return "a slice of a local sound"
    if reference.startswith(PART_PREFIX):
        return "a part of the sound of another request"
    return "the output of another request"


def reference_problem(reference: str) -> str:
    return (
        f"holds the reference {shown(reference)}, "
        f"but only a field that takes a URL can use {_stands_for(reference)}"
    )
