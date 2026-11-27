"""JSON read as the standard has it: no repeated key and no NaN or infinity."""

from __future__ import annotations

import json
import logging
import math
import re
import sys
from pathlib import Path
from typing import Any, NoReturn

from falkit.validate import is_number, require_text, require_whole

LOG = logging.getLogger(__name__)

# A plan or a data file stays far below this; a bigger file is not one and is not read on.
MAX_JSON_BYTES = 32 * 1024 * 1024

# Digits in the largest float; nearly every integer literal is shorter and skips the range test.
_FLOAT_DIGITS = len(str(int(sys.float_info.max)))

# A fenced block of a reply, with or without a language tag after the opening fence.
_FENCED = re.compile(r"```[A-Za-z0-9_-]*[ \t]*\r?\n(.*?)```", re.DOTALL)


class StrictJsonError(ValueError):
    """Text that the stock parser reads but this one refuses, or a file that holds no JSON."""


class RepeatedKeyError(StrictJsonError):
    """An object names one key twice; the stock parser would keep the last and drop the first."""

    def __init__(self, key: str) -> None:
        super().__init__(f"the key {key!r} appears twice in one object")
        self.key = key


class NonFiniteNumberError(StrictJsonError):
    """NaN, Infinity or a number too large for a float; JSON Schema bounds let all of them by."""

    def __init__(self, literal: str) -> None:
        # Thousands of digits would bury the message, so a long literal is shown by its start.
        shown = literal if len(literal) <= 40 else f"{literal[:12]}... ({len(literal)} characters)"
        super().__init__(f"{shown} is not a finite JSON number")
        self.literal = literal


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    found: dict[str, Any] = {}
    for key, value in pairs:
        if key in found:
            raise RepeatedKeyError(key)
        found[key] = value
    return found


def _refuse_constant(literal: str) -> NoReturn:
    raise NonFiniteNumberError(literal)


def _finite_float(literal: str) -> float:
    value = float(literal)
    if not math.isfinite(value):
        raise NonFiniteNumberError(literal)
    return value


def _float_sized_int(literal: str) -> int:
    # int() refuses more than 4300 digits with a plain ValueError, so the length is measured first.
    if len(literal) < _FLOAT_DIGITS:
        return int(literal)
    if len(literal.lstrip("-")) <= _FLOAT_DIGITS:
        value = int(literal)
        if is_number(value):
            # is_number narrows its argument to float; int() hands back the same parsed int.
            return int(value)
    raise NonFiniteNumberError(literal)


# json.loads builds a new decoder for each call that passes hooks, and replay parses every row.
_DECODER = json.JSONDecoder(
    object_pairs_hook=_unique_keys,
    parse_constant=_refuse_constant,
    parse_float=_finite_float,
    parse_int=_float_sized_int,
)


def loads_strict(text: str) -> object:
    """Parses JSON text; a repeated key, a number no float can hold or absurd nesting is refused."""
    if not isinstance(text, str):
        raise ValueError(f"text must be a str, got {type(text).__name__}")
    if text.startswith("\ufeff"):
        # The one check json.loads makes on text before its decoder runs.
        raise json.JSONDecodeError("Unexpected UTF-8 BOM (decode using utf-8-sig)", text, 0)
    try:
        return _DECODER.decode(text)
    except RecursionError:
        # The stock parser lets this escape, though the text is at fault and not the program.
        raise StrictJsonError("the text is nested too deeply to read") from None


def _read_bytes(path: Path, what: str, max_bytes: int) -> bytes:
    if not path.exists():
        raise FileNotFoundError(f"{what} not found: {path}")
    if not path.is_file():
        raise FileNotFoundError(f"{what} is not a file: {path}")
    try:
        with path.open("rb") as handle:
            # One byte more than allowed shows that the file is too big without reading all of it.
            data = handle.read(max_bytes + 1)
    except OSError as error:
        raise OSError(f"cannot read {what} {path}: {error.strerror or error}") from error
    if len(data) > max_bytes:
        raise StrictJsonError(f"{what} is larger than {max_bytes} bytes: {path}")
    return data


def _loads_fenced(text: str) -> object:
    """The text as JSON, else the first fenced block of it that is JSON; the first fault if none."""
    try:
        return loads_strict(text)
    except json.JSONDecodeError as first:
        for block in _FENCED.findall(text):
            try:
                found = loads_strict(block)
            except (json.JSONDecodeError, StrictJsonError):
                continue
            LOG.debug("the JSON was read from a fenced block of the text")
            return found
        raise first


def read_json_file(
    path: Path, what: str, max_bytes: int = MAX_JSON_BYTES, *, fenced: bool = False
) -> object:
    """Reads a UTF-8 JSON file strictly; every refusal names `what` and the path.

    With `fenced`, a reply saved as it came is read too: JSON in a code fence, prose around it.
    """
    require_text(what, "what")
    require_whole(max_bytes, "max_bytes", 1)
    LOG.debug("reading %s from %s", what, path)
    data = _read_bytes(path, what, max_bytes)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        LOG.warning("%s %s is not UTF-8 text: %s", what, path, error)
        raise StrictJsonError(
            f"{what} {path} is not UTF-8 text: {error.reason} at byte {error.start}"
        ) from error
    try:
        return _loads_fenced(text) if fenced else loads_strict(text)
    except json.JSONDecodeError as error:
        raise StrictJsonError(f"{what} {path} is not valid JSON: {error}") from error
    except StrictJsonError as error:
        raise StrictJsonError(f"{what} {path}: {error}") from error
