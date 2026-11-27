"""The strings of a plan input that stand for media: `@tail:`, `@file:`, `@slice:`, `@part:`,
`@frame:`."""

from __future__ import annotations

import re
from dataclasses import dataclass

from falkit.inputs_values import shown

TAIL_PREFIX = "@tail:"
FILE_PREFIX = "@file:"
SLICE_PREFIX = "@slice:"
PART_PREFIX = "@part:"
FRAME_PREFIX = "@frame:"
# What Linux takes as a path; a longer text is a mistake, and no file system could name it.
MAX_PATH_CHARS = 4096
# A frame lasts about 40 ms at 24 fps, the slowest rate the vendor allows: finer is false precision.
_SECONDS = re.compile(r"[0-9]{1,5}(?:\.[0-9]{1,3})?")
_NO_NUMBER = "no number such as 3 or 2.5 (up to 5 digits and 3 decimals)"


class FormError(ValueError):
    """A string that starts like a media form but breaks the grammar of it; the message says how."""


def _length(start: float, end: float) -> float:
    return round(end - start, 3)


def seconds_text(seconds: float) -> str:
    """Seconds as a plan writes them: no trailing zeros, three decimals at most."""
    return f"{seconds:.3f}".rstrip("0").rstrip(".")


@dataclass(frozen=True)
class TailForm:
    """`@tail:<request id>:<seconds>`: the last seconds of the video an earlier request made."""

    source: str
    seconds: float
    text: str


@dataclass(frozen=True)
class FileForm:
    """`@file:<path>`: a local file; a relative path counts from the folder of the plan file."""

    path: str
    text: str


@dataclass(frozen=True)
class SliceForm:
    """`@slice:<path>:<from>:<to>`: the sound of a local file between two seconds of it."""

    path: str
    start: float
    end: float
    text: str

    @property
    def length(self) -> float:
        return _length(self.start, self.end)


@dataclass(frozen=True)
class PartForm:
    """`@part:<request id>:<from>:<to>`: the sound of an earlier request's output, from and to."""

    source: str
    start: float
    end: float
    text: str

    @property
    def length(self) -> float:
        return _length(self.start, self.end)


@dataclass(frozen=True)
class FrameForm:
    """`@frame:<request id>:<seconds>`: the frame at that second of an earlier request's video."""

    source: str
    seconds: float
    text: str


MediaForm = TailForm | FileForm | SliceForm | PartForm | FrameForm


def starts_a_form(text: object) -> bool:
    """Whether a value is a text that begins with the mark of a local form."""
    return isinstance(text, str) and text.startswith(
        (TAIL_PREFIX, FILE_PREFIX, SLICE_PREFIX, PART_PREFIX, FRAME_PREFIX)
    )


def read_frame(text: str) -> FrameForm | None:
    """The frame a string names; None for any other string, FormError for a malformed frame."""
    if not text.startswith(FRAME_PREFIX):
        return None
    # An id never holds a colon, so the last one is the divide between the id and the seconds.
    source, colon, seconds = text.removeprefix(FRAME_PREFIX).rpartition(":")
    if not colon:
        raise FormError(
            f"holds {shown(text)}, which has no seconds: write {FRAME_PREFIX}<request id>:<seconds>"
        )
    if not _SECONDS.fullmatch(seconds):
        raise FormError(f"holds {shown(text)}, whose seconds are {_NO_NUMBER}")
    # Second 0 is the first frame, so unlike a tail a frame may name it.
    return FrameForm(source, float(seconds), text)


def read_form(text: str) -> MediaForm | None:
    """The form a string is; None for any other string, FormError for a form that is malformed."""
    if text.startswith(TAIL_PREFIX):
        return _tail(text)
    if text.startswith(FILE_PREFIX):
        return _file(text)
    if text.startswith(SLICE_PREFIX):
        return _slice(text)
    if text.startswith(PART_PREFIX):
        return _part(text)
    return read_frame(text)


def _tail(text: str) -> TailForm:
    # An id never holds a colon, so the last one is the divide between the id and the seconds.
    source, colon, seconds = text.removeprefix(TAIL_PREFIX).rpartition(":")
    if not colon:
        raise FormError(
            f"holds {shown(text)}, which has no seconds: write {TAIL_PREFIX}<request id>:<seconds>"
        )
    if not _SECONDS.fullmatch(seconds):
        raise FormError(f"holds {shown(text)}, whose seconds are {_NO_NUMBER}")
    if float(seconds) <= 0:
        raise FormError(f"holds {shown(text)}, which asks for 0 seconds: a tail needs more")
    return TailForm(source, float(seconds), text)


def _file(text: str) -> FileForm:
    path = _checked_path(text, text.removeprefix(FILE_PREFIX), f"{FILE_PREFIX}<path>")
    return FileForm(path, text)


def _slice(text: str) -> SliceForm:
    usage = f"{SLICE_PREFIX}<path>:<from>:<to>"
    path, start, end = _windowed(text, SLICE_PREFIX, usage)
    path = _checked_path(text, path, usage)
    first, last = _window(text, start, end)
    return SliceForm(path, first, last, text)


def _part(text: str) -> PartForm:
    source, start, end = _windowed(text, PART_PREFIX, f"{PART_PREFIX}<request id>:<from>:<to>")
    first, last = _window(text, start, end)
    # An empty or odd id is left to the check of the order, which names it, as it is for a tail.
    return PartForm(source, first, last, text)


def _windowed(text: str, prefix: str, usage: str) -> tuple[str, str, str]:
    """The three parts of `<prefix><what>:<from>:<to>`; the last two colons divide them."""
    rest, colon, end = text.removeprefix(prefix).rpartition(":")
    what, other_colon, start = rest.rpartition(":")
    if not colon or not other_colon:
        raise FormError(f"holds {shown(text)}, which has no seconds: write {usage}")
    return what, start, end


def _window(text: str, start: str, end: str) -> tuple[float, float]:
    for name, seconds in (("from", start), ("to", end)):
        if not _SECONDS.fullmatch(seconds):
            raise FormError(f"holds {shown(text)}, whose {name} second is {_NO_NUMBER}")
    if float(end) <= float(start):
        raise FormError(
            f"holds {shown(text)}, which ends at or before its start: <to> must be after <from>"
        )
    return float(start), float(end)


def _checked_path(text: str, path: str, usage: str) -> str:
    if not path.strip():
        raise FormError(f"holds {shown(text)}, which names no file: write {usage}")
    if "\0" in path:
        raise FormError(f"holds {shown(text)}, whose path has a NUL character")
    if len(path) > MAX_PATH_CHARS:
        raise FormError(
            f"holds a path of {len(path)} characters, and a path has at most {MAX_PATH_CHARS}"
        )
    return path
