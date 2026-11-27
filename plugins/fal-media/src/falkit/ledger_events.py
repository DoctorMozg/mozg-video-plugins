"""The rows of the ledger: eighteen kinds of event, each a JSON line checked both ways."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from functools import cache
from types import MappingProxyType
from typing import Literal, cast, get_args

from falkit.config import plugin_version
from falkit.file_review import VERDICTS
from falkit.strict_json import loads_strict
from falkit.text import quoted
from falkit.validate import is_number, is_sha256, is_whole, require_non_negative, require_positive

FORMAT_VERSION = 1
# A row stays far below this; a bigger one is a bug in the writer and would be hard to read back.
MAX_LINE_BYTES = 256 * 1024
MAX_URLS = 100
# The start of the year 9999: the latest time that every time zone can still show as a day.
MAX_TIME_SECONDS = 253_370_764_800.0

EventKind = Literal[
    "budget",
    "denied",
    "reserved",
    "pending",
    "status",
    "completed",
    "fetched",
    "verified",
    "refused",
    "failed",
    "cancelled",
    "orphaned",
    "released",
    "settled",
    "reviewed",
    "adopted",
    "breaker",
    "note",
]
EVENT_KINDS: tuple[EventKind, ...] = get_args(EventKind)

# Where a failure was seen: on the billable call itself, or on fetching what the job made.
Phase = Literal["call", "result"]
PHASES: tuple[Phase, ...] = get_args(Phase)

ErrorKind = Literal[
    "content_policy",
    "model_moderated",
    "no_media_generated",
    "validation",
    "server",
    "timeout",
    "auth",
    "lock",
    "unclassified",
]
ERROR_KINDS: tuple[ErrorKind, ...] = get_args(ErrorKind)
# A refusal is final and no sign of a broken setup: the model answered, it just said no.
REFUSAL_KINDS: frozenset[str] = frozenset({"content_policy", "model_moderated"})
# These mean the sign-in or the account is in trouble, so a run of them stops new spending.
STRIKE_KINDS: frozenset[str] = frozenset({"auth", "lock", "unclassified"})
BILLABLE_TOOLS = ("run_model", "submit_job")
# A retake allowance rides on the budget row: a new kind would read as damage to an older falkit.
ALLOWANCE_FIELDS = ("allow_usd", "allow_tries", "allow_until", "allow_reason")

# `w` names the falkit that wrote the row, so a reader can say "upgrade" instead of "damaged".
_HEAD = ("v", "w", "kind", "t")
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_RELEASE = re.compile(r"([0-9]+)\.([0-9]+)\.([0-9]+)")

Check = Callable[[object, str], object]


class InvalidEventError(ValueError):
    """A row that is not one of the eighteen kinds, lacks a field it needs, or is not JSON."""


class NewerRowError(InvalidEventError):
    """A row this falkit cannot read that a later falkit wrote: an upgrade reads it."""

    def __init__(self, message: str, written_by: str) -> None:
        super().__init__(message)
        self.written_by = written_by


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InvalidEventError(f"{name} must be a non-empty text, got {quoted(value)}")
    return value


def _words(value: object, name: str) -> str:
    if not isinstance(value, str):
        raise InvalidEventError(f"{name} must be a text, got {quoted(value)}")
    return value


def _usd(value: object, name: str) -> float:
    try:
        return require_non_negative(value, name)
    except ValueError as error:
        raise InvalidEventError(str(error)) from error


def _positive_usd(value: object, name: str) -> float:
    try:
        return require_positive(value, name)
    except ValueError as error:
        raise InvalidEventError(str(error)) from error


def _count(value: object, name: str) -> int:
    if not is_whole(value) or value < 1:
        raise InvalidEventError(f"{name} must be a whole number, 1 or more, got {quoted(value)}")
    return int(value)


def _sha256(value: object, name: str) -> str:
    if not is_sha256(value):
        raise InvalidEventError(f"{name} must be 64 lowercase hex digits, got {quoted(value)}")
    return value


def _day(value: object, name: str) -> str:
    if isinstance(value, str) and _DAY.fullmatch(value):
        try:
            date.fromisoformat(value)
        except ValueError:
            pass
        else:
            return value
    raise InvalidEventError(f"{name} must be a day as YYYY-MM-DD, got {quoted(value)}")


def require_day(value: object, name: str) -> str:
    """A day as YYYY-MM-DD, by the rule the ledger holds its own days to."""
    return _day(value, name)


def _flag(value: object, name: str) -> bool:
    if not isinstance(value, bool):
        raise InvalidEventError(f"{name} must be true or false, got {quoted(value)}")
    return value


def _choice(*options: str) -> Check:
    def check(value: object, name: str) -> str:
        if value not in options:
            allowed = ", ".join(options)
            raise InvalidEventError(f"{name} must be one of {allowed}, got {quoted(value)}")
        return value

    return check


def _object(value: object, name: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise InvalidEventError(f"{name} must be an object, got {quoted(value)}")
    return value


def _objects(value: object, name: str) -> list[dict[str, object]]:
    if not isinstance(value, list):
        raise InvalidEventError(f"{name} must be a list of objects, got {quoted(value)}")
    return [_object(item, f"{name}[{index}]") for index, item in enumerate(value)]


def _urls(value: object, name: str) -> list[dict[str, object]]:
    items = _objects(value, name)
    if len(items) > MAX_URLS:
        raise InvalidEventError(f"{name} holds {len(items)} urls, more than {MAX_URLS}")
    for index, item in enumerate(items):
        _text(item.get("path"), f"{name}[{index}].path")
        _text(item.get("url"), f"{name}[{index}].url")
    return items


def _each(check: Check) -> Check:
    """A check that every item of a list passes `check`."""

    def validate(value: object, name: str) -> list[object]:
        if not isinstance(value, list):
            raise InvalidEventError(f"{name} must be a list, got {quoted(value)}")
        for index, item in enumerate(value):
            check(item, f"{name}[{index}]")
        return value

    return validate


def _step(value: object, name: str) -> str | int:
    """One step of the place of a flagged input: a field name or the index of a list item."""
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    if isinstance(value, str) and value.strip():
        return value
    raise InvalidEventError(f"{name} must be a field name or a list index, got {quoted(value)}")


# What an `error` may hold besides its kind; `loc` and `categories` come from a flagged input.
_ERROR_FIELDS: Mapping[str, Check] = {
    "message_redacted": _words,
    "loc": _each(_step),
    "categories": _each(_text),
}


def _error(value: object, name: str) -> dict[str, object]:
    body = _object(value, name)
    unknown = sorted(set(body) - {"kind", *_ERROR_FIELDS})
    if unknown:
        raise InvalidEventError(f"{name} has unexpected fields: {', '.join(unknown)}")
    _choice(*ERROR_KINDS)(body.get("kind"), f"{name}.kind")
    for field, check in _ERROR_FIELDS.items():
        if field in body:
            check(body[field], f"{name}.{field}")
    return body


# Rows about one call carry the id of the billable call; `via` is the id of the poll that saw it.
_ENTRY: Mapping[str, Check] = {"tool_use_id": _text}
_VIA: Mapping[str, Check] = {"via": _text}
_URL_FIELDS: Mapping[str, Check] = {
    "request_id": _text,
    "status_url": _text,
    "response_url": _text,
    "cancel_url": _text,
}

# Per kind: the fields a row must have, and the ones it may have. Any other field is kept as is.
SPECS: Mapping[str, tuple[Mapping[str, Check], Mapping[str, Check]]] = {
    "budget": (
        {"total_usd": _positive_usd},
        {
            "daily_usd": _positive_usd,
            "confirm_above_usd": _usd,
            "since": _day,
            "allow_usd": _positive_usd,
            "allow_tries": _count,
            "allow_until": _day,
            "allow_reason": _text,
        },
    ),
    "denied": (
        {"tool": _text, "rule": _text, "message": _words},
        {
            "endpoint": _text,
            "tool_use_id": _text,
            "input_sha256": _sha256,
            "usd_worst_case": _usd,
        },
    ),
    "reserved": (
        {
            **_ENTRY,
            "tool": _choice(*BILLABLE_TOOLS),
            "endpoint": _text,
            "input_sha256": _sha256,
            "usd_reserved": _usd,
        },
        {
            "cwd": _text,
            "marker": _text,
            "late": _flag,
            "asked": _flag,
            "session": _text,
            "approval": _text,
        },
    ),
    "pending": (_ENTRY, {**_URL_FIELDS, **_VIA, "adopted": _flag}),
    "status": ({**_ENTRY, "status": _text}, {"request_id": _text, **_VIA}),
    "completed": (_ENTRY, {"request_id": _text, "urls": _urls, "body": _words, **_VIA}),
    "fetched": ({**_ENTRY, "files": _objects}, {}),
    "verified": (_ENTRY, {"usd_charged": _usd, "files": _objects}),
    "refused": ({**_ENTRY, "phase": _choice(*PHASES), "error": _error}, _VIA),
    "failed": ({**_ENTRY, "phase": _choice(*PHASES), "error": _error}, _VIA),
    "cancelled": (_ENTRY, {"request_id": _text, **_VIA}),
    "orphaned": ({**_ENTRY, "reason": _text}, {}),
    "released": ({**_ENTRY, "reason": _text}, {"at_session_end": _flag}),
    "settled": ({**_ENTRY, "usd": _usd}, {"reason": _text}),
    "reviewed": (
        {**_ENTRY, "file_sha256": _sha256, "verdict": _choice(*VERDICTS)},
        {"reason": _text},
    ),
    "adopted": (
        {
            **_ENTRY,
            "plan_id": _text,
            "step_id": _text,
            "input_sha256": _sha256,
            "reason": _text,
        },
        # A lone call adopted on the user's word has no old plan file.
        {
            "from_plan_id": _text,
            "from_file_sha256": _sha256,
            "from_file": _text,
            "fix_step": _text,
            "redraw_step": _text,
        },
    ),
    "breaker": ({"action": _choice("reset")}, {"reason": _text}),
    "note": ({"topic": _text}, {"text": _words}),
}


@dataclass(frozen=True)
class Event:
    """One checked row. Only `build_event` and `decode_event` make one, so its fields are valid."""

    kind: EventKind
    t: float
    fields: Mapping[str, object]

    def text(self, name: str) -> str:
        return cast(str, self.fields[name])

    def maybe_text(self, name: str) -> str | None:
        return cast("str | None", self.fields.get(name))

    def number(self, name: str) -> float:
        return cast(float, self.fields[name])

    def maybe_number(self, name: str) -> float | None:
        return cast("float | None", self.fields.get(name))

    def flag(self, name: str) -> bool:
        return cast(bool, self.fields.get(name, False))

    def objects(self, name: str) -> tuple[Mapping[str, object], ...]:
        return tuple(cast("list[dict[str, object]]", self.fields.get(name, [])))

    def maybe_object(self, name: str) -> Mapping[str, object] | None:
        return cast("dict[str, object] | None", self.fields.get(name))


def build_event(kind: str, t: float, fields: Mapping[str, object]) -> Event:
    """Checks one row: a known kind, a finite time, every required field and every typed one."""
    if kind not in SPECS:
        raise InvalidEventError(f"{quoted(kind)} is not a ledger event kind")
    if not is_number(t) or not 0 <= t <= MAX_TIME_SECONDS:
        raise InvalidEventError(f"t must be a time in seconds, 0 or more, got {quoted(t)}")
    clash = sorted(set(fields) & set(_HEAD))
    if clash:
        raise InvalidEventError(f"{', '.join(clash)} cannot be used as a field name")
    required, optional = SPECS[kind]
    checked: dict[str, object] = {}
    for name, check in required.items():
        if fields.get(name) is None:
            raise InvalidEventError(f"a {kind} event needs {name}")
        checked[name] = check(fields[name], name)
    for name, value in fields.items():
        # None means "not known", so it is dropped instead of being stored as null.
        if name in required or value is None:
            continue
        checked[name] = optional[name](value, name) if name in optional else value
    return Event(cast(EventKind, kind), round(float(t), 3), MappingProxyType(checked))


def encode_event(event: Event) -> bytes:
    """The row as one line of compact ASCII JSON ending in a newline."""
    body: dict[str, object] = {
        "v": FORMAT_VERSION,
        "w": writer_version(),
        "kind": event.kind,
        "t": event.t,
    }
    body.update(sorted(event.fields.items()))
    try:
        line = json.dumps(body, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as error:
        raise InvalidEventError(
            f"the {event.kind} event cannot be written as JSON: {error}"
        ) from error
    data = line.encode("ascii") + b"\n"
    if len(data) > MAX_LINE_BYTES:
        raise InvalidEventError(
            f"the {event.kind} event is {len(data)} bytes, over the limit of {MAX_LINE_BYTES}"
        )
    return data


def decode_event(data: bytes) -> Event:
    """Reads one line back; anything but a valid row of this version raises InvalidEventError."""
    try:
        document = loads_strict(data.decode("utf-8"))
    except ValueError as error:
        raise InvalidEventError(f"the line is not valid JSON: {error}") from error
    if not isinstance(document, dict):
        raise InvalidEventError(f"the line must hold an object, got {quoted(document)}")
    try:
        return _decoded(document)
    except InvalidEventError as error:
        newer = _newer_writer(document.get("w"))
        if newer is None:
            raise
        # The upgrade comes first, so a reason clipped for display still says it.
        raise NewerRowError(
            f"the row was written by falkit {newer}, newer than this falkit "
            f"{writer_version()}: upgrade fal-media to read it ({error})",
            newer,
        ) from error


def _decoded(document: Mapping[str, object]) -> Event:
    version = document.get("v")
    if isinstance(version, bool) or version != FORMAT_VERSION:
        raise InvalidEventError(
            f"the line has the format version {quoted(version)}, not {FORMAT_VERSION}"
        )
    kind = document.get("kind")
    if not isinstance(kind, str):
        raise InvalidEventError(f"the line has no event kind, got {quoted(kind)}")
    fields = {name: value for name, value in document.items() if name not in _HEAD}
    return build_event(kind, cast(float, document.get("t")), fields)


@cache
def writer_version() -> str:
    """The version of this falkit, read once from the plugin manifest."""
    return plugin_version()


def release_of(text: object) -> tuple[int, int, int] | None:
    """A version such as 0.41.1 as numbers to compare, or None for anything else."""
    found = _RELEASE.fullmatch(text) if isinstance(text, str) else None
    return None if found is None else (int(found[1]), int(found[2]), int(found[3]))


def _newer_writer(written_by: object) -> str | None:
    """The writer's version when it is a release later than this falkit, else None."""
    theirs, ours = release_of(written_by), release_of(writer_version())
    if theirs is None or ours is None or theirs <= ours:
        return None
    return cast(str, written_by)
