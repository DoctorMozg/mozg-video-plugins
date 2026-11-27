"""Shape checks for decoded JSON, shared by the loaders of the plugin's data files."""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection, Sequence
from datetime import date
from enum import StrEnum
from typing import TypeVar

from dramakit.band import Band
from dramakit.errors import DataFileError
from dramakit.evidence import Binds, Evidence, EvidenceKind
from dramakit.facts import Fact
from dramakit.validate import is_number, is_whole, require_date

LOG = logging.getLogger(__name__)

# A file with many faults is mended in rounds, and a dozen lines is what one message carries.
_SHOWN_PROBLEMS = 12
_EVIDENCE_KEYS = ("kind", "source", "population", "n", "verified_on")
_BINDS_KEYS = ("model", "language", "voice")

E = TypeVar("E", bound=StrEnum)
T = TypeVar("T")


def describe(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true or false"
    if isinstance(value, dict):
        return "an object"
    if isinstance(value, list):
        return "a list"
    if isinstance(value, str):
        return "text"
    return "a number"


def as_object(
    value: object, what: str, required: Collection[str], optional: Collection[str] = ()
) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"{what} must be an object, got {describe(value)}")
    unknown = sorted(set(value) - set(required) - set(optional))
    if unknown:
        raise ValueError(f"{what} has unknown keys {unknown}")
    missing = sorted(set(required) - set(value))
    if missing:
        raise ValueError(f"{what} is missing {missing}")
    return value


def as_list(value: object, what: str) -> list[object]:
    if not isinstance(value, list):
        raise ValueError(f"{what} must be a list, got {describe(value)}")
    return value


def as_text(value: object, what: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{what} must be text, got {describe(value)}")
    return value


def as_texts(value: object, what: str) -> tuple[str, ...]:
    return tuple(
        as_text(item, f"{what}[{index}]") for index, item in enumerate(as_list(value, what))
    )


def optional_text(obj: dict[str, object], key: str, what: str) -> str | None:
    return None if obj.get(key) is None else as_text(obj[key], f"{what}.{key}")


def as_number(value: object, what: str) -> float:
    if not is_number(value):
        # NaN and infinity are numbers to describe(), which would make the message say nothing.
        shown = repr(value) if isinstance(value, float) else describe(value)
        raise ValueError(f"{what} must be a finite number, got {shown}")
    return float(value)


def optional_number(obj: dict[str, object], key: str, what: str) -> float | None:
    return None if obj.get(key) is None else as_number(obj[key], f"{what}.{key}")


def as_flag(value: object, what: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{what} must be true or false, got {describe(value)}")
    return value


def as_whole(value: object, what: str) -> int:
    if not is_whole(value):
        shown = repr(value) if is_number(value) else describe(value)
        raise ValueError(f"{what} must be a whole number, got {shown}")
    return int(value)


def read_band(value: object, what: str) -> Band:
    obj = as_object(value, what, ("low", "high"))
    low = as_number(obj["low"], f"{what}.low")
    high = as_number(obj["high"], f"{what}.high")
    try:
        return Band(low, high)
    except ValueError as error:
        raise ValueError(f"{what}: {error}") from None


def as_choice(value: object, what: str, kind: type[E]) -> E:
    text = as_text(value, what)
    try:
        return kind(text)
    except ValueError:
        raise ValueError(
            f"{what} must be one of {[member.value for member in kind]}, got {text!r}"
        ) from None


def as_choices(value: object, what: str, kind: type[E]) -> tuple[E, ...]:
    items = as_list(value, what)
    return tuple(as_choice(item, f"{what}[{index}]", kind) for index, item in enumerate(items))


def as_day(value: object, what: str) -> date | None:
    return None if value is None else require_date(as_text(value, what), what)


def read_evidence(value: object, what: str) -> Evidence:
    obj = as_object(value, what, _EVIDENCE_KEYS, ("note",))
    count = obj["n"]
    if count is not None and not is_whole(count):
        raise ValueError(f"{what}.n must be a whole number or null, got {count!r}")
    return Evidence(
        kind=as_choice(obj["kind"], f"{what}.kind", EvidenceKind),
        source=as_text(obj["source"], f"{what}.source"),
        population=as_text(obj["population"], f"{what}.population"),
        n=count,
        verified_on=as_day(obj["verified_on"], f"{what}.verified_on"),
        note=optional_text(obj, "note", what),
    )


def read_evidence_list(value: object, what: str) -> tuple[Evidence, ...]:
    """Every entry of a list of evidence; whether it may be empty is for the owner to say."""
    items = as_list(value, what)
    return tuple(read_evidence(item, f"{what}[{index}]") for index, item in enumerate(items))


def read_fact(obj: dict[str, object], what: str) -> Fact:
    """The statement and the evidence of a row; the caller has shaped `obj` and names its place."""
    return Fact(
        as_text(obj["what"], f"{what}.what"),
        read_evidence_list(obj["evidence"], f"{what}.evidence"),
    )


def read_binds(value: object, what: str = "binds") -> Binds:
    if value is None:
        return Binds()
    obj = as_object(value, what, (), _BINDS_KEYS)
    return Binds(
        model=optional_text(obj, "model", what),
        language=optional_text(obj, "language", what),
        voice=optional_text(obj, "voice", what),
    )


def guarded(problems: list[str], read: Callable[[], T], fallback: T) -> T:
    """Reads one part of a file; a fault is recorded and the fallback stands in for it."""
    try:
        return read()
    except ValueError as error:
        problems.append(str(error))
        return fallback


def read_each(
    problems: list[str], collection: str, items: Sequence[object], read: Callable[[object], T]
) -> list[T]:
    """Reads every item of a list; a faulty one is recorded with its place and id, and skipped."""
    found: list[T] = []
    for index, raw in enumerate(items):
        try:
            found.append(read(raw))
        except ValueError as error:
            problems.append(f"{_place(collection, index, raw)}: {error}")
    return found


def _place(collection: str, index: int, raw: object) -> str:
    name = raw.get("id") if isinstance(raw, dict) else None
    return f"{collection}[{index}]" + (f" ({name})" if isinstance(name, str) else "")


def broken(source: str, problems: list[str]) -> DataFileError:
    shown = "; ".join(problems[:_SHOWN_PROBLEMS])
    more = len(problems) - _SHOWN_PROBLEMS
    LOG.warning("%s has %d problem(s)", source, len(problems))
    return DataFileError(
        f"{source} breaks its own rules ({len(problems)} problem(s)): {shown}"
        + (f"; and {more} more" if more > 0 else "")
    )
