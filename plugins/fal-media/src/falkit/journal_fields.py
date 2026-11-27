"""What each kind of journal row must hold and may hold, besides the head every row has."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Final, Literal, get_args

from falkit.cover_span import Cover
from falkit.file_review import VERDICTS
from falkit.text import quoted
from falkit.validate import is_number, is_sha256, is_whole

RowKind = Literal["sent", "outcome", "verdict"]
ROW_KINDS: tuple[RowKind, ...] = get_args(RowKind)

# What became of a call: its files passed, a file was set aside, it failed, or the filter refused.
Result = Literal["verified", "unplayable", "failed", "filtered"]
RESULTS: tuple[Result, ...] = get_args(Result)

Source = Literal["agent", "user", "judge"]
SOURCES: tuple[Source, ...] = get_args(Source)
# Who may sign `falkit review`: the judge's verdicts reach the journal only through `falkit judge`.
REVIEWERS: tuple[Source, ...] = ("agent", "user")

# The QC dispositions a verdict can set; `open` is the absence of a decision, so no row states it.
Disposition = Literal["will_fix", "best_possible", "creative_intent"]
DISPOSITIONS: tuple[Disposition, ...] = get_args(Disposition)
# A redo awaits the retake; a pass accepts the file as it is, as the best possible or as meant.
DISPOSITIONS_OF: Final[Mapping[str, tuple[Disposition, ...]]] = {
    "pass": ("best_possible", "creative_intent"),
    "redo": ("will_fix",),
}

BILLABLE_TOOLS: Final = ("run_model", "submit_job")


class JournalRowError(ValueError):
    """A row that breaks the format of the journal; the message names the field."""


Check = Callable[[object, str], object]


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise JournalRowError(f"{name} must be a non-empty text, got {quoted(value)}")
    return value


def _sha256(value: object, name: str) -> str:
    if not is_sha256(value):
        raise JournalRowError(f"{name} must be 64 lowercase hex digits, got {quoted(value)}")
    return value


def _flag(value: object, name: str) -> bool:
    if not isinstance(value, bool):
        raise JournalRowError(f"{name} must be true or false, got {quoted(value)}")
    return value


def _whole(value: object, name: str) -> int:
    if not is_whole(value) or value < 1:
        raise JournalRowError(f"{name} must be a whole number, 1 or more, got {quoted(value)}")
    return value


def _choice(*options: str) -> Check:
    def check(value: object, name: str) -> str:
        if value not in options:
            raise JournalRowError(
                f"{name} must be one of {', '.join(options)}, got {quoted(value)}"
            )
        return str(value)

    return check


def _object(value: object, name: str) -> Mapping[str, object]:
    if not isinstance(value, dict):
        raise JournalRowError(f"{name} must be an object, got {quoted(value)}")
    return value


def _list_of(check: Check) -> Check:
    def each(value: object, name: str) -> list[object]:
        if not isinstance(value, list):
            raise JournalRowError(f"{name} must be a list, got {quoted(value)}")
        for index, item in enumerate(value):
            check(item, f"{name}[{index}]")
        return value

    return each


def _cover(value: object, name: str) -> Mapping[str, object]:
    """The shot of an insert and the span of the file it plays over."""
    body = _object(value, name)
    if set(body) != {"insert", "from_s", "to_s"} or Cover.of_field(body) is None:
        raise JournalRowError(
            f"{name} must hold insert, from_s and to_s with the span from 0 s or later, "
            f"got {quoted(body)}"
        )
    return body


def _error(value: object, name: str) -> Mapping[str, object]:
    body = _object(value, name)
    _text(body.get("kind"), f"{name}.kind")
    return body


def _span(value: object, name: str) -> Mapping[str, object]:
    """A stretch of a file in seconds from its first frame, as the user chose it."""
    body = _object(value, name)
    start, end = body.get("from_s"), body.get("to_s")
    if set(body) != {"from_s", "to_s"} or not (is_number(start) and is_number(end)):
        raise JournalRowError(f"{name} must hold from_s and to_s in seconds, got {quoted(body)}")
    if start < 0 or end <= start:
        raise JournalRowError(f"{name} must start at 0 s or later and end after it starts")
    return body


# Per kind: the fields a row must have, and the ones it may have; any other field is refused.
SPECS: Final[Mapping[str, tuple[Mapping[str, Check], Mapping[str, Check]]]] = {
    "sent": (
        {"tool": _choice(*BILLABLE_TOOLS), "input": _object, "input_sha256": _sha256},
        {"asked": _flag},
    ),
    "outcome": (
        {"result": _choice(*RESULTS)},
        {
            "error": _error,
            "files": _list_of(_object),
            "problems": _list_of(_text),
            "context": _object,
            "take": _whole,
            # The prompt the endpoint's rewriter ran; read by an older falkit as a damaged row.
            "expanded_prompt": _text,
        },
    ),
    "verdict": (
        {"by": _choice(*SOURCES), "verdict": _choice(*VERDICTS), "file_sha256": _sha256},
        {
            "reason": _text,
            "tags": _list_of(_text),
            "file": _text,
            "disposition": _choice(*DISPOSITIONS),
            "codes": _list_of(_text),
            # Read by an older falkit as a damaged row, so the two must be updated together.
            "usable": _list_of(_span),
            # Who set those stretches: a --use, the measured window, or the whole take.
            "usable_source": _choice("user", "agent", "measure", "kept"),
            # The joint of a pair judgement; the same lockstep holds.
            "join": _text,
            # The insert that hides the fault of a pass; the same lockstep holds.
            "under_insert": _cover,
        },
    ),
}


def check_fields(kind: str, fields: Mapping[str, object]) -> None:
    """Refuses a row of this kind that lacks a field, carries a wrong one or an unknown one."""
    if kind not in SPECS:
        raise JournalRowError(f"kind must be one of {', '.join(ROW_KINDS)}, got {quoted(kind)}")
    required, optional = SPECS[kind]
    missing = [name for name in required if name not in fields]
    if missing:
        raise JournalRowError(f"a {kind} row needs {', '.join(missing)}")
    unknown = sorted(set(fields) - set(required) - set(optional))
    if unknown:
        raise JournalRowError(f"a {kind} row has unexpected fields: {', '.join(unknown)}")
    for name, value in fields.items():
        (required.get(name) or optional[name])(value, name)
