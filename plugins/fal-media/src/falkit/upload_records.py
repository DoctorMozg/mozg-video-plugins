"""What went up to fal, in one append-only file: found again by the hash of its source bytes."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final
from urllib.parse import urlsplit

from falkit.clock import Clock
from falkit.config import SHA_SHOWN, UPLOADS_LOCK_NAME, UPLOADS_NAME, data_home
from falkit.fetch_policy import UrlRefusedError, check_download_url, display_url
from falkit.ledger_events import MAX_LINE_BYTES
from falkit.ledger_file import FileLock, LedgerFile, LedgerLock
from falkit.strict_json import loads_strict
from falkit.text import clipped, quoted
from falkit.validate import is_number, is_sha256, is_whole, require_non_negative, require_positive

LOG = logging.getLogger(__name__)

RECORD_VERSION: Final = 1
WHAT: Final = "upload records"
SECONDS_DECIMALS: Final = 3


class RecordError(ValueError):
    """A record or a row of the file that breaks the format; the message names the field."""


def require_file_url(url: object) -> str:
    """The public address of an upload: one of fal's, with a path and no query or fragment."""
    checked = check_download_url(url)
    # A signed address carries its signature in the query, and none may be stored or shown.
    if "?" in checked or "#" in checked or not urlsplit(checked).path.strip("/"):
        raise UrlRefusedError(
            f"{display_url(checked)} is refused: a file address has a path and no query or fragment"
        )
    return checked


def _sha256(value: object, name: str) -> str:
    if not is_sha256(value):
        raise RecordError(f"{name} must be 64 lowercase hex digits, got {quoted(value)}")
    return value


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RecordError(f"{name} must be a non-empty text, got {quoted(value)}")
    return value


def _size(value: object, name: str) -> int:
    if not is_whole(value) or value < 1:
        raise RecordError(f"{name} must be a whole number of bytes, 1 or more, got {quoted(value)}")
    return value


def _require_window(start: float, end: float) -> None:
    try:
        require_non_negative(start, "start")
        require_positive(end, "end")
    except ValueError as error:
        raise RecordError(str(error)) from error
    if end <= start:
        raise RecordError(f"end must be after start, got {start:g} to {end:g}")


@dataclass(frozen=True)
class FileOrigin:
    """A local file named in a plan; `source_sha256` is the hash of that file as it lay there."""

    path: str
    source_sha256: str

    def __post_init__(self) -> None:
        _text(self.path, "path")
        _sha256(self.source_sha256, "source_sha256")


@dataclass(frozen=True)
class TailOrigin:
    """The last seconds of a request's video; `source_sha256` is the hash of the fetched file."""

    request: str
    seconds: float
    source_sha256: str

    def __post_init__(self) -> None:
        _text(self.request, "request")
        _sha256(self.source_sha256, "source_sha256")
        try:
            require_positive(self.seconds, "seconds")
        except ValueError as error:
            raise RecordError(str(error)) from error


@dataclass(frozen=True)
class SliceOrigin:
    """A cut of a local sound file; `source_sha256` hashes the whole file as it lay there."""

    path: str
    start: float
    end: float
    source_sha256: str

    def __post_init__(self) -> None:
        _text(self.path, "path")
        _sha256(self.source_sha256, "source_sha256")
        _require_window(self.start, self.end)


@dataclass(frozen=True)
class PartOrigin:
    """A cut of the sound of a request's output; `source_sha256` hashes the fetched file."""

    request: str
    start: float
    end: float
    source_sha256: str

    def __post_init__(self) -> None:
        _text(self.request, "request")
        _sha256(self.source_sha256, "source_sha256")
        _require_window(self.start, self.end)


@dataclass(frozen=True)
class FrameOrigin:
    """The frame at a second of a request's video; `source_sha256` hashes the fetched file."""

    request: str
    seconds: float
    source_sha256: str

    def __post_init__(self) -> None:
        _text(self.request, "request")
        _sha256(self.source_sha256, "source_sha256")
        try:
            require_non_negative(self.seconds, "seconds")
        except ValueError as error:
            raise RecordError(str(error)) from error


Origin = FileOrigin | TailOrigin | SliceOrigin | PartOrigin | FrameOrigin


@dataclass(frozen=True)
class PreparedRecord:
    """A file made ready for its upload, and what it was made from."""

    sha256: str
    size: int
    path: str
    origin: Origin

    def __post_init__(self) -> None:
        _sha256(self.sha256, "sha256")
        _size(self.size, "bytes")
        _text(self.path, "path")


@dataclass(frozen=True)
class UploadRecord:
    """Bytes that went up: their hash and size, the public address, and what they were."""

    sha256: str
    size: int
    url: str
    duration_s: float | None
    origin: Origin
    # When its row was written, None before that; the moment is not part of what went up.
    uploaded_at: float | None = field(default=None, compare=False)

    def __post_init__(self) -> None:
        _sha256(self.sha256, "sha256")
        _size(self.size, "bytes")
        if self.uploaded_at is not None and not is_number(self.uploaded_at):
            raise RecordError(f"uploaded_at must be a number, got {quoted(self.uploaded_at)}")
        try:
            require_file_url(self.url)
            if self.duration_s is not None:
                require_non_negative(self.duration_s, "duration_s")
        except (UrlRefusedError, ValueError) as error:
            raise RecordError(str(error)) from error


# What was cut, the hash of the source, then the numbers that pick the part: none for a whole
# file, the seconds of a tail or of a frame, the start and the end of a slice or of a part.
LookupKey = tuple[str, str, tuple[float, ...]]


def _file_key(source_sha256: str) -> LookupKey:
    return ("file", source_sha256, ())


def _tail_key(source_sha256: str, seconds: float) -> LookupKey:
    return ("tail", source_sha256, (round(seconds, SECONDS_DECIMALS),))


def _frame_key(source_sha256: str, seconds: float) -> LookupKey:
    # A frame and a tail at the same second of one file are different bytes.
    return ("frame", source_sha256, (round(seconds, SECONDS_DECIMALS),))


def _window_key(source_sha256: str, start: float, end: float) -> LookupKey:
    # A part is cut as a slice is, so the same bytes and window are one upload under either form.
    return ("window", source_sha256, (round(start, SECONDS_DECIMALS), round(end, SECONDS_DECIMALS)))


def _key_of(origin: Origin) -> LookupKey:
    """What a plan finds an upload by: origins with one key stand for the same bytes."""
    if isinstance(origin, TailOrigin):
        return _tail_key(origin.source_sha256, origin.seconds)
    if isinstance(origin, FrameOrigin):
        return _frame_key(origin.source_sha256, origin.seconds)
    if isinstance(origin, SliceOrigin | PartOrigin):
        return _window_key(origin.source_sha256, origin.start, origin.end)
    return _file_key(origin.source_sha256)


@dataclass(frozen=True)
class Records:
    """Every readable row of the file, oldest first, and what could not be read."""

    uploads: tuple[UploadRecord, ...] = ()
    prepared: tuple[PreparedRecord, ...] = ()
    # Each is "line N: why", the line counted from 1; the cut-off last row has its own field.
    damaged: tuple[str, ...] = ()
    torn_tail: str | None = None

    @property
    def intact(self) -> bool:
        return not self.damaged and self.torn_tail is None

    def _every(self, key: LookupKey) -> tuple[UploadRecord, ...]:
        """Each upload of the bytes under this key, the newest first."""
        return tuple(row for row in reversed(self.uploads) if _key_of(row.origin) == key)

    def _newest(self, key: LookupKey) -> UploadRecord | None:
        return next(iter(self._every(key)), None)

    def for_file(self, source_sha256: str) -> UploadRecord | None:
        """The newest upload of a file named in a plan, whatever path the plan gave it."""
        return self._newest(_file_key(source_sha256))

    def every_for_file(self, source_sha256: str) -> tuple[UploadRecord, ...]:
        """Every upload of a file named in a plan, the newest first."""
        return self._every(_file_key(source_sha256))

    def for_tail(self, source_sha256: str, seconds: float) -> UploadRecord | None:
        """The newest upload of the last `seconds` of the fetched file with this hash."""
        return self._newest(_tail_key(source_sha256, seconds))

    def every_for_tail(self, source_sha256: str, seconds: float) -> tuple[UploadRecord, ...]:
        """Every upload of the last `seconds` of the fetched file with this hash, newest first."""
        return self._every(_tail_key(source_sha256, seconds))

    def for_slice(self, source_sha256: str, start: float, end: float) -> UploadRecord | None:
        """The newest upload of the cut from `start` to `end` seconds of the file with this hash."""
        return self._newest(_window_key(source_sha256, start, end))

    def every_for_slice(
        self, source_sha256: str, start: float, end: float
    ) -> tuple[UploadRecord, ...]:
        """Every upload of the cut from `start` to `end` of the file with this hash, newest first"""
        return self._every(_window_key(source_sha256, start, end))

    def for_part(self, source_sha256: str, start: float, end: float) -> UploadRecord | None:
        """The newest upload of the cut from `start` to `end` of the fetched file with this hash."""
        return self._newest(_window_key(source_sha256, start, end))

    def every_for_part(
        self, source_sha256: str, start: float, end: float
    ) -> tuple[UploadRecord, ...]:
        """Every upload of the cut from `start` to `end` of the fetched file, newest first."""
        return self._every(_window_key(source_sha256, start, end))

    def for_frame(self, source_sha256: str, seconds: float) -> UploadRecord | None:
        """The newest upload of the frame at `seconds` of the fetched file with this hash."""
        return self._newest(_frame_key(source_sha256, seconds))

    def every_for_frame(self, source_sha256: str, seconds: float) -> tuple[UploadRecord, ...]:
        """Every upload of the frame at `seconds` of the fetched file, newest first."""
        return self._every(_frame_key(source_sha256, seconds))

    def for_url(self, url: str) -> UploadRecord | None:
        """The newest upload that gave this public address."""
        return next((record for record in reversed(self.uploads) if record.url == url), None)

    def origins_of(self, sha256: str) -> tuple[Origin, ...]:
        """Every source a prepared file with this hash was made from, the oldest note first."""
        # Two photos that differ only in metadata are one file once cleaned, and each finds it.
        found: dict[LookupKey, Origin] = {}
        for record in self.prepared:
            if record.sha256 == sha256:
                key = _key_of(record.origin)
                found.pop(key, None)
                found[key] = record.origin
        return tuple(found.values())


def _origin_fields(origin: Origin) -> dict[str, object]:
    if isinstance(origin, TailOrigin):
        return {
            "kind": "tail",
            "request": origin.request,
            "seconds": round(origin.seconds, SECONDS_DECIMALS),
            "source_sha256": origin.source_sha256,
        }
    if isinstance(origin, SliceOrigin):
        return {
            "kind": "slice",
            "path": origin.path,
            "start": round(origin.start, SECONDS_DECIMALS),
            "end": round(origin.end, SECONDS_DECIMALS),
            "source_sha256": origin.source_sha256,
        }
    if isinstance(origin, FrameOrigin):
        return {
            "kind": "frame",
            "request": origin.request,
            "seconds": round(origin.seconds, SECONDS_DECIMALS),
            "source_sha256": origin.source_sha256,
        }
    if isinstance(origin, PartOrigin):
        return {
            "kind": "part",
            "request": origin.request,
            "start": round(origin.start, SECONDS_DECIMALS),
            "end": round(origin.end, SECONDS_DECIMALS),
            "source_sha256": origin.source_sha256,
        }
    return {"kind": "file", "path": origin.path, "source_sha256": origin.source_sha256}


def _encode(kind: str, t: float, fields: Mapping[str, object]) -> bytes:
    body: dict[str, object] = {"v": RECORD_VERSION, "kind": kind, "t": round(t, 3)}
    body.update(sorted(fields.items()))
    try:
        line = json.dumps(body, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as error:
        raise RecordError(f"the {kind} row cannot be written as JSON: {error}") from error
    data = line.encode("ascii") + b"\n"
    if len(data) > MAX_LINE_BYTES:
        raise RecordError(
            f"the {kind} row is {len(data)} bytes, over the limit of {MAX_LINE_BYTES}"
        )
    return data


def _mapping(value: object, name: str) -> Mapping[str, object]:
    if not isinstance(value, dict):
        raise RecordError(f"{name} must be an object, got {quoted(value)}")
    return value


def _seconds(raw: Mapping[str, object], name: str) -> float:
    value = raw.get(name)
    if not is_number(value):
        raise RecordError(f"{name} must be a number, got {quoted(value)}")
    return float(value)


def _origin_from(value: object) -> Origin:
    raw = _mapping(value, "origin")
    kind = raw.get("kind")
    source = _sha256(raw.get("source_sha256"), "source_sha256")
    if kind == "file":
        return FileOrigin(_text(raw.get("path"), "path"), source)
    if kind == "tail":
        seconds = _seconds(raw, "seconds")
        return TailOrigin(_text(raw.get("request"), "request"), seconds, source)
    if kind == "slice":
        start, end = _seconds(raw, "start"), _seconds(raw, "end")
        return SliceOrigin(_text(raw.get("path"), "path"), start, end, source)
    if kind == "part":
        start, end = _seconds(raw, "start"), _seconds(raw, "end")
        return PartOrigin(_text(raw.get("request"), "request"), start, end, source)
    if kind == "frame":
        seconds = _seconds(raw, "seconds")
        return FrameOrigin(_text(raw.get("request"), "request"), seconds, source)
    raise RecordError(
        f"origin kind must be 'file', 'tail', 'slice', 'part' or 'frame', got {quoted(kind)}"
    )


def _decode(raw: bytes) -> UploadRecord | PreparedRecord:
    try:
        document = loads_strict(raw.decode("utf-8"))
    except ValueError as error:
        raise RecordError(f"the line is not valid JSON: {error}") from error
    row = _mapping(document, "the row")
    if row.get("v") != RECORD_VERSION:
        raise RecordError(f"v must be {RECORD_VERSION}, got {quoted(row.get('v'))}")
    written = row.get("t")
    if not is_number(written):
        raise RecordError(f"t must be a number, got {quoted(written)}")
    kind = row.get("kind")
    if kind == "uploaded":
        duration = row.get("duration_s")
        if duration is not None and not is_number(duration):
            raise RecordError(f"duration_s must be a number or null, got {quoted(duration)}")
        return UploadRecord(
            _sha256(row.get("sha256"), "sha256"),
            _size(row.get("bytes"), "bytes"),
            _text(row.get("url"), "url"),
            None if duration is None else float(duration),
            _origin_from(row.get("origin")),
            float(written),
        )
    if kind == "prepared":
        return PreparedRecord(
            _sha256(row.get("sha256"), "sha256"),
            _size(row.get("bytes"), "bytes"),
            _text(row.get("path"), "path"),
            _origin_from(row.get("origin")),
        )
    raise RecordError(f"kind must be 'uploaded' or 'prepared', got {quoted(kind)}")


def parse_records(data: bytes) -> Records:
    """Reads the whole file; a bad line is noted and skipped, so no row around it is lost."""
    if not isinstance(data, bytes):
        raise ValueError(f"data must be bytes, got {type(data).__name__}")
    lines = data.split(b"\n")
    # The last piece is empty when the file ends with a newline, else it may be a cut-off row.
    tail = lines.pop()
    uploads: list[UploadRecord] = []
    prepared: list[PreparedRecord] = []
    damaged: list[str] = []
    torn_tail: str | None = None
    for number, raw in enumerate([*lines, tail], start=1):
        if not raw.strip():
            continue
        try:
            record = _decode(raw)
        except RecordError as error:
            note = f"line {number}: {clipped(str(error))}"
            if number > len(lines):
                torn_tail = note
            else:
                damaged.append(note)
            continue
        if isinstance(record, UploadRecord):
            uploads.append(record)
        else:
            prepared.append(record)
    return Records(tuple(uploads), tuple(prepared), tuple(damaged), torn_tail)


class UploadRecords:
    """The file of upload records in the fal-media home, with the lock that guards its writes."""

    def __init__(
        self, home: Path, clock: Clock = time.time, lock: LedgerLock | None = None
    ) -> None:
        if not isinstance(home, Path):
            raise ValueError(f"home must be a Path, got {quoted(home)}")
        self._file = LedgerFile(home / UPLOADS_NAME, what=WHAT)
        self._lock = lock if lock is not None else FileLock(home / UPLOADS_LOCK_NAME, what=WHAT)
        self._clock = clock

    @classmethod
    def at_default_home(cls) -> UploadRecords:
        """The records that the commands share with the hooks."""
        return cls(data_home())

    @property
    def path(self) -> Path:
        return self._file.path

    def now(self) -> float:
        """The clock the rows are written by, so the age of an upload is counted on it."""
        return self._clock()

    def read(self) -> Records:
        """The rows as they are; no lock is taken, as a row is written whole in one call."""
        records = parse_records(self._file.read())
        if not records.intact:
            LOG.warning(
                "%s has %d damaged line(s)%s",
                self._file.path,
                len(records.damaged),
                " and a cut-off row" if records.torn_tail is not None else "",
            )
        return records

    def add_prepared(self, record: PreparedRecord) -> bool:
        """Writes the row unless the newest one about these bytes already says the same."""
        if not isinstance(record, PreparedRecord):
            raise ValueError(f"record must be a PreparedRecord, got {quoted(record)}")
        with self._lock.hold():
            newest = next(
                (row for row in reversed(self.read().prepared) if row.sha256 == record.sha256), None
            )
            if newest == record:
                LOG.debug("the prepared file %s is already recorded", record.sha256[:SHA_SHOWN])
                return False
            fields = {
                "sha256": record.sha256,
                "bytes": record.size,
                "path": record.path,
                "origin": _origin_fields(record.origin),
            }
            self._file.append(_encode("prepared", self._clock(), fields))
        LOG.info("recorded the prepared file %s", record.sha256[:SHA_SHOWN])
        return True

    def add_upload(self, record: UploadRecord) -> None:
        """Writes the row; two uploads of one file are two rows, and the newer one is the answer."""
        if not isinstance(record, UploadRecord):
            raise ValueError(f"record must be an UploadRecord, got {quoted(record)}")
        fields = {
            "sha256": record.sha256,
            "bytes": record.size,
            "url": record.url,
            "duration_s": record.duration_s,
            "origin": _origin_fields(record.origin),
        }
        with self._lock.hold():
            self._file.append(_encode("uploaded", self._clock(), fields))
        LOG.info(
            "recorded the upload of %s (%d bytes) as %s",
            record.sha256[:SHA_SHOWN],
            record.size,
            display_url(record.url),
        )


# A command takes this instead of the records, so a wrong option fails before any file is opened.
UploadRecordsFactory = Callable[[], UploadRecords]
