"""The box structure of an MP4 or MOV file, read from box headers; media data is never read."""

from __future__ import annotations

import logging
import os
import stat
import struct
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO, Literal

from dvrkit.errors import ResolveError
from dvrkit.report import clipped
from dvrkit.validate import require_whole

LOG = logging.getLogger(__name__)

# A file this deep or this crowded with boxes is hostile, not a video.
MAX_DEPTH = 12
MAX_BOXES = 200_000
# The most bytes read of one box that is decoded (tkhd, elst, hdlr, stsd, keys, ftyp).
MAX_PAYLOAD = 1 << 20
MAX_LISTED_TOP_BOXES = 64
MAX_BRANDS = 64
MAX_KEYS = 256
KEY_LIMIT = 120
MAX_UUID_BOXES = 64
SHOWN_LIMIT = 120

HEADER = 8
LARGE_HEADER = 16
UUID_BYTES = 16

EMPTY_FILE = "empty_file"
NOT_MP4 = "not_mp4"
TRUNCATED = "truncated"
BOX_OVERRUNS = "box_overruns"
BOX_TOO_SMALL = "box_too_small"
BAD_PAYLOAD = "bad_payload"
TOO_DEEP = "too_deep"
TOO_MANY_BOXES = "too_many_boxes"
PROBLEM_CODES = (
    EMPTY_FILE,
    NOT_MP4,
    TRUNCATED,
    BOX_OVERRUNS,
    BOX_TOO_SMALL,
    BAD_PAYLOAD,
    TOO_DEEP,
    TOO_MANY_BOXES,
)

TrackKind = Literal["video", "audio", "timecode", "other"]
Family = Literal["mp4", "mov", "3gp"]

_HANDLER_KINDS: dict[str, TrackKind] = {"vide": "video", "soun": "audio", "tmcd": "timecode"}
_QUICKTIME_BRAND = "qt  "
_ISO_BRANDS = frozenset(
    {"isom", "iso2", "iso3", "iso4", "iso5", "iso6", "iso7", "iso8", "iso9", "mp41", "mp42"}
    | {"avc1", "mmp4", "M4V ", "M4A ", "M4B ", "f4v ", "dash", "msdh", "msix", "XAVC"}
)
# What a file may start with; anything else is not an MP4 or MOV and is not walked further.
_KNOWN_FIRST = frozenset(
    {"ftyp", "moov", "mdat", "free", "skip", "wide", "junk", "pnot", "styp", "sidx", "moof", "uuid"}
)
# Boxes whose children the walk follows; ilst is read by name and mvex only noted.
_CONTAINERS = frozenset({"moov", "trak", "edts", "mdia", "minf", "stbl", "udta", "meta"})
_INDEX_NAME_PREFIX = "\x00\x00\x00"


class Mp4ReadError(ResolveError):
    """The file could not be opened or read at all; damage inside a readable file is a Problem."""


@dataclass(frozen=True)
class EditEntry:
    """One line of an edit list; a media time of -1 is an empty edit, a delay before the track."""

    segment_duration: int
    media_time: int
    media_rate: float


@dataclass(frozen=True)
class Track:
    """One trak box: what it holds and the edit lists it carries, normally none or one."""

    index: int
    track_id: int | None = None
    handler: str | None = None
    sample_format: str | None = None
    edit_lists: tuple[tuple[EditEntry, ...], ...] = ()

    @property
    def kind(self) -> TrackKind:
        found = _HANDLER_KINDS.get(self.handler or "")
        if found is not None:
            return found
        return "timecode" if self.sample_format == "tmcd" else "other"

    @property
    def edit_list_count(self) -> int:
        return len(self.edit_lists)


@dataclass(frozen=True)
class UuidBox:
    """A uuid box and the box it sits in ("root" for the top level); its type is 32 hex digits."""

    parent: str
    extended_type: str
    size: int


@dataclass(frozen=True)
class TopBox:
    type: str
    offset: int
    size: int


@dataclass(frozen=True)
class Problem:
    """Something wrong with the structure, named by one of PROBLEM_CODES."""

    code: str
    message: str
    offset: int | None = None


@dataclass(frozen=True, kw_only=True)
class Mp4Layout:
    """What the walk found; `problems` is empty for a file whose structure is sound."""

    size_bytes: int = 0
    major_brand: str | None = None
    minor_version: int | None = None
    compatible_brands: tuple[str, ...] = ()
    top_boxes: tuple[TopBox, ...] = ()
    top_box_count: int = 0
    moov_offset: int | None = None
    mdat_offset: int | None = None
    # Where the payload of the first mdat starts: the place to look for an encoder's own text.
    media_start: int | None = None
    fragmented: bool = False
    tracks: tuple[Track, ...] = ()
    uuid_boxes: tuple[UuidBox, ...] = ()
    metadata_keys: tuple[str, ...] = ()
    problems: tuple[Problem, ...] = ()

    @property
    def moov_first(self) -> bool | None:
        """True when the index precedes the media data; None when either box is missing."""
        if self.moov_offset is None or self.mdat_offset is None:
            return None
        return self.moov_offset < self.mdat_offset

    @property
    def edit_list_count(self) -> int:
        return sum(track.edit_list_count for track in self.tracks)

    @property
    def timecode_tracks(self) -> tuple[Track, ...]:
        return tuple(track for track in self.tracks if track.kind == "timecode")

    @property
    def family(self) -> Family | None:
        """mp4, mov or 3gp from the ftyp brands; None when there is no ftyp or no known brand."""
        major = self.major_brand
        if major is None:
            return None
        if major == _QUICKTIME_BRAND:
            return "mov"
        if major.startswith(("3gp", "3g2")):
            return "3gp"
        if major in _ISO_BRANDS or _ISO_BRANDS.intersection(self.compatible_brands):
            return "mp4"
        return None


@dataclass(frozen=True)
class _Box:
    """A box header that passed the size checks; `end` is clamped to what the parent holds."""

    type: str
    offset: int
    header: int
    end: int
    uuid: str | None

    @property
    def payload(self) -> int:
        return self.offset + self.header

    @property
    def size(self) -> int:
        return self.end - self.offset


@dataclass
class _TrackDraft:
    track_id: int | None = None
    handler: str | None = None
    sample_format: str | None = None
    edit_lists: list[tuple[EditEntry, ...]] = field(default_factory=list)

    def build(self, index: int) -> Track:
        return Track(
            index=index,
            track_id=self.track_id,
            handler=self.handler,
            sample_format=self.sample_format,
            edit_lists=tuple(self.edit_lists),
        )


def _text4(raw: bytes) -> str:
    # Latin-1 maps every byte, so a box type with 0xA9 (the copyright sign) reads without error.
    return raw.decode("latin-1")


class _Walk:
    """One pass over one file; the state is what the pass has found so far."""

    def __init__(self, stream: BinaryIO, size: int, max_depth: int, max_boxes: int) -> None:
        self._stream = stream
        self._size = size
        self._max_depth = max_depth
        self._max_boxes = max_boxes
        self._count = 0
        self._halted = False
        self._problems: list[Problem] = []
        self._top: list[TopBox] = []
        self._top_count = 0
        self._brands: tuple[str, int, tuple[str, ...]] | None = None
        self._moov: int | None = None
        self._mdat: int | None = None
        self._media_start: int | None = None
        self._fragmented = False
        self._tracks: list[Track] = []
        self._draft: _TrackDraft | None = None
        self._uuids: list[UuidBox] = []
        self._keys: list[str] = []
        self._readers: dict[tuple[str, str], Callable[[_Box], None]] = {
            ("root", "ftyp"): self._ftyp,
            ("moov", "mvex"): self._mvex,
            ("trak", "tkhd"): self._tkhd,
            ("edts", "elst"): self._elst,
            ("mdia", "hdlr"): self._handler,
            ("stbl", "stsd"): self._sample_entry,
            ("meta", "keys"): self._mdta_keys,
            ("meta", "ilst"): self._item_names,
        }

    def run(self) -> Mp4Layout:
        if self._size == 0:
            self._problem(EMPTY_FILE, "the file is empty (0 bytes)", None)
        elif self._starts_like_mp4():
            for box in self._boxes(0, self._size, ()):
                self._root(box)
        major, minor, compatible = self._brands or (None, None, ())
        layout = Mp4Layout(
            size_bytes=self._size,
            major_brand=major,
            minor_version=minor,
            compatible_brands=compatible,
            top_boxes=tuple(self._top),
            top_box_count=self._top_count,
            moov_offset=self._moov,
            mdat_offset=self._mdat,
            media_start=self._media_start,
            fragmented=self._fragmented,
            tracks=tuple(self._tracks),
            uuid_boxes=tuple(self._uuids),
            metadata_keys=tuple(self._keys),
            problems=tuple(self._problems),
        )
        LOG.info(
            "walked %d byte(s): %d top-level box(es), %d track(s), %d problem(s)",
            self._size,
            self._top_count,
            len(self._tracks),
            len(self._problems),
        )
        return layout

    def _read(self, offset: int, length: int) -> bytes:
        self._stream.seek(offset)
        return self._stream.read(length)

    def _problem(self, code: str, message: str, offset: int | None) -> None:
        LOG.warning("%s: %s", code, message)
        self._problems.append(Problem(code, message, offset))

    def _starts_like_mp4(self) -> bool:
        head = self._read(0, HEADER)
        if len(head) < HEADER:
            message = f"the file is {len(head)} byte(s), less than one {HEADER}-byte box header"
            self._problem(TRUNCATED, message, 0)
            return False
        kind = _text4(head[4:])
        if kind not in _KNOWN_FIRST:
            message = f"the file does not start like an MP4 or MOV: its first box is {kind!r}"
            self._problem(NOT_MP4, message, 0)
            return False
        return True

    def _boxes(self, start: int, end: int, path: tuple[str, ...]) -> Iterator[_Box]:
        position = start
        while position < end and not self._halted:
            if end - position < HEADER:
                self._stray(position, end)
                return
            self._count += 1
            if self._count > self._max_boxes:
                self._halted = True
                message = f"more than {self._max_boxes} boxes; the walk stops at {position}"
                self._problem(TOO_MANY_BOXES, message, position)
                return
            box = self._header(position, end, path)
            if box is None:
                return
            yield box
            position = box.end

    def _stray(self, position: int, end: int) -> None:
        # Zero padding after the last box is common and harmless; anything else is damage.
        if any(self._read(position, end - position)):
            message = f"{end - position} stray byte(s) at {position} are too few for a box header"
            self._problem(TRUNCATED, message, position)

    def _header(self, position: int, end: int, path: tuple[str, ...]) -> _Box | None:
        head = self._read(position, HEADER)
        if len(head) < HEADER:
            self._problem(TRUNCATED, f"the file ends inside the box header at {position}", position)
            return None
        (size,) = struct.unpack(">I", head[:4])
        kind = _text4(head[4:])
        header = HEADER
        if size == 1:
            if end - position < LARGE_HEADER:
                message = f"box {kind!r} at {position} is cut short inside its 64-bit size"
                self._problem(BOX_TOO_SMALL, message, position)
                return None
            (size,) = struct.unpack(">Q", self._read(position + HEADER, 8))
            header = LARGE_HEADER
        elif size == 0:
            size = end - position
        uuid = None
        if kind == "uuid":
            if end - position < header + UUID_BYTES:
                message = f"box 'uuid' at {position} is cut short inside its extended type"
                self._problem(BOX_TOO_SMALL, message, position)
                return None
            uuid = self._read(position + header, UUID_BYTES).hex()
            header += UUID_BYTES
        if size < header:
            message = f"box {kind!r} at {position} declares {size} byte(s), less than its header"
            self._problem(BOX_TOO_SMALL, message, position)
            return None
        stop = position + size
        if stop > end:
            code = BOX_OVERRUNS if path else TRUNCATED
            holder = f"its parent {path[-1]!r}" if path else "the file"
            message = f"box {kind!r} at {position} declares {size} byte(s), but {holder} holds "
            self._problem(code, f"{message}only {end - position} from there", position)
            stop = end
        return _Box(kind, position, header, stop, uuid)

    def _root(self, box: _Box) -> None:
        self._top_count += 1
        if len(self._top) < MAX_LISTED_TOP_BOXES:
            self._top.append(TopBox(box.type, box.offset, box.size))
        if box.type == "moov" and self._moov is None:
            self._moov = box.offset
        elif box.type == "mdat" and self._mdat is None:
            self._mdat = box.offset
            self._media_start = box.payload
        elif box.type == "moof":
            self._fragmented = True
        self._visit(box, ())

    def _visit(self, box: _Box, path: tuple[str, ...]) -> None:
        parent = path[-1] if path else "root"
        if box.uuid is not None and len(self._uuids) < MAX_UUID_BOXES:
            self._uuids.append(UuidBox(parent, box.uuid, box.size))
        if box.type in _CONTAINERS:
            self._descend(box, path)
            return
        read = self._readers.get((parent, box.type))
        if read is not None:
            read(box)

    def _descend(self, box: _Box, path: tuple[str, ...]) -> None:
        here = (*path, box.type)
        if len(here) > self._max_depth:
            message = f"box {box.type!r} at {box.offset} is nested {len(here)} deep, over the limit"
            self._problem(TOO_DEEP, message, box.offset)
            return
        is_track = box.type == "trak" and path[-1:] == ("moov",)
        if is_track:
            self._draft = _TrackDraft()
        for child in self._boxes(self._children_start(box), box.end, here):
            self._visit(child, here)
        if is_track and self._draft is not None:
            self._tracks.append(self._draft.build(len(self._tracks)))
            self._draft = None

    def _children_start(self, box: _Box) -> int:
        if box.type != "meta":
            return box.payload
        # QuickTime writes meta without the version and flags that ISO puts in front of its boxes.
        quicktime = self._read(box.payload, 8)[4:8] == b"hdlr"
        return box.payload if quicktime else box.payload + 4

    def _payload(self, box: _Box) -> bytes:
        wanted = box.end - box.payload
        if wanted > MAX_PAYLOAD:
            message = (
                f"box {box.type!r} at {box.offset} holds {wanted} bytes; {MAX_PAYLOAD} are read"
            )
            self._problem(BAD_PAYLOAD, message, box.offset)
            wanted = MAX_PAYLOAD
        return self._read(box.payload, wanted)

    def _short(self, box: _Box, what: str) -> None:
        message = f"box {box.type!r} at {box.offset} is too short to hold {what}"
        self._problem(BAD_PAYLOAD, message, box.offset)

    def _ftyp(self, box: _Box) -> None:
        data = self._payload(box)
        if len(data) < 8:
            self._short(box, "a major brand and a version")
            return
        if self._brands is not None:
            return
        (minor,) = struct.unpack(">I", data[4:8])
        rest = data[8:]
        brands = tuple(_text4(rest[at : at + 4]) for at in range(0, len(rest) - 3, 4))
        self._brands = (_text4(data[:4]), minor, brands[:MAX_BRANDS])

    def _mvex(self, box: _Box) -> None:
        del box
        self._fragmented = True

    def _tkhd(self, box: _Box) -> None:
        data = self._payload(box)
        at = 20 if data[:1] == b"\x01" else 12
        if self._draft is None:
            return
        if len(data) < at + 4:
            self._short(box, "a track id")
            return
        (self._draft.track_id,) = struct.unpack(">I", data[at : at + 4])

    def _elst(self, box: _Box) -> None:
        data = self._payload(box)
        if self._draft is None:
            return
        if len(data) < 8 or data[0] not in (0, 1):
            self._short(box, "an edit list of version 0 or 1")
            return
        wide = data[0] == 1
        step = 20 if wide else 12
        (declared,) = struct.unpack(">I", data[4:8])
        held = (len(data) - 8) // step
        if declared > held:
            message = f"box 'elst' at {box.offset} declares {declared} entries but holds {held}"
            self._problem(BAD_PAYLOAD, message, box.offset)
        layout = ">Qqhh" if wide else ">Iihh"
        entries = []
        for at in range(8, 8 + min(declared, held) * step, step):
            duration, media_time, whole, fraction = struct.unpack(layout, data[at : at + step])
            entries.append(EditEntry(duration, media_time, whole + fraction / 65536))
        self._draft.edit_lists.append(tuple(entries))

    def _handler(self, box: _Box) -> None:
        data = self._payload(box)
        if self._draft is None:
            return
        if len(data) < 12:
            self._short(box, "a handler type")
            return
        self._draft.handler = _text4(data[8:12])

    def _sample_entry(self, box: _Box) -> None:
        data = self._payload(box)
        if self._draft is None:
            return
        if len(data) < 8:
            self._short(box, "an entry count")
            return
        (count,) = struct.unpack(">I", data[4:8])
        if count >= 1 and len(data) >= 16:
            self._draft.sample_format = _text4(data[12:16])

    def _mdta_keys(self, box: _Box) -> None:
        data = self._payload(box)
        if len(data) < 8:
            self._short(box, "a key count")
            return
        (declared,) = struct.unpack(">I", data[4:8])
        at = 8
        for _ in range(declared):
            if at + 8 > len(data):
                break
            (size,) = struct.unpack(">I", data[at : at + 4])
            if size < 8 or at + size > len(data):
                message = f"box 'keys' at {box.offset} has an entry at {at} that overruns it"
                self._problem(BAD_PAYLOAD, message, box.offset)
                break
            self._add_key(data[at + 8 : at + size].decode("utf-8", errors="replace"))
            at += size

    def _item_names(self, box: _Box) -> None:
        for item in self._boxes(box.payload, box.end, ("meta", "ilst")):
            # Items of a keys table are numbered; only the named ones (iTunes style) are keys.
            if not item.type.startswith(_INDEX_NAME_PREFIX):
                self._add_key(item.type)

    def _add_key(self, name: str) -> None:
        shown = clipped(name, KEY_LIMIT)
        # A blank name says nothing, and a key table may end with one.
        if shown and len(self._keys) < MAX_KEYS and shown not in self._keys:
            self._keys.append(shown)


class Mp4BoxWalker:
    """Walks the boxes of one file; the limits are arguments so that a test can lower them."""

    def __init__(self, max_depth: int = MAX_DEPTH, max_boxes: int = MAX_BOXES) -> None:
        self._max_depth = require_whole(max_depth, "max_depth", least=1)
        self._max_boxes = require_whole(max_boxes, "max_boxes", least=1)

    def walk(self, path: str | os.PathLike[str]) -> Mp4Layout:
        """The layout of a regular file; a file that cannot be opened is an Mp4ReadError."""
        text = os.fspath(path) if isinstance(path, os.PathLike) else path
        if not isinstance(text, str) or not text:
            raise ValueError(f"path must be a non-empty text or a path, got {path!r}")
        target = Path(text)
        shown = clipped(repr(target.name), SHOWN_LIMIT)
        try:
            # Checked before open(): opening a pipe for reading would wait for a writer.
            if not stat.S_ISREG(target.stat().st_mode):
                raise Mp4ReadError(f"{shown} is not a regular file")
            with target.open("rb") as stream:
                return self.walk_stream(stream)
        except OSError as error:
            raise Mp4ReadError(f"{shown} cannot be read ({error.strerror or error})") from error

    def walk_stream(self, stream: BinaryIO) -> Mp4Layout:
        """The layout of the bytes in a seekable binary stream, from its start."""
        size = stream.seek(0, os.SEEK_END)
        return _Walk(stream, size, self._max_depth, self._max_boxes).run()
