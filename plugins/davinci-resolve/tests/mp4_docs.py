"""Byte-level builders of MP4 boxes, so that the box walker is tested on exactly the bytes meant."""

from __future__ import annotations

import struct
from collections.abc import Iterable, Sequence

EDIT = tuple[int, int]
UUID = bytes(range(16))


def box(kind: str, payload: bytes = b"") -> bytes:
    return struct.pack(">I", 8 + len(payload)) + kind.encode("latin-1") + payload


def full_box(kind: str, payload: bytes = b"", version: int = 0) -> bytes:
    return box(kind, bytes([version, 0, 0, 0]) + payload)


def large_box(kind: str, payload: bytes = b"") -> bytes:
    """A box that spells its size in the 64-bit field."""
    return (
        struct.pack(">I", 1)
        + kind.encode("latin-1")
        + struct.pack(">Q", 16 + len(payload))
        + payload
    )


def open_ended_box(kind: str, payload: bytes = b"") -> bytes:
    """A box with size 0: it runs to the end of whatever holds it."""
    return struct.pack(">I", 0) + kind.encode("latin-1") + payload


def uuid_box(extended: bytes = UUID, payload: bytes = b"") -> bytes:
    return struct.pack(">I", 24 + len(payload)) + b"uuid" + extended + payload


def ftyp(major: str = "isom", minor: int = 512, brands: Sequence[str] = ("isom", "mp41")) -> bytes:
    body = major.encode("latin-1") + struct.pack(">I", minor)
    return box("ftyp", body + b"".join(name.encode("latin-1") for name in brands))


def tkhd(track_id: int, version: int = 0) -> bytes:
    times = struct.pack(">QQ", 0, 0) if version else struct.pack(">II", 0, 0)
    return full_box("tkhd", times + struct.pack(">I", track_id) + bytes(60), version)


def elst(entries: Iterable[EDIT], version: int = 0, rate: tuple[int, int] = (1, 0)) -> bytes:
    """An edit list of (segment duration, media time) pairs, all at the media rate given."""
    rows = list(entries)
    layout = ">Qqhh" if version else ">Iihh"
    body = struct.pack(">I", len(rows))
    body += b"".join(struct.pack(layout, length, start, *rate) for length, start in rows)
    return full_box("elst", body, version)


def hdlr(handler: str) -> bytes:
    return full_box("hdlr", bytes(4) + handler.encode("latin-1") + bytes(12) + b"name\x00")


def stsd(sample_format: str) -> bytes:
    entry = box(sample_format, bytes(8))
    return full_box("stsd", struct.pack(">I", 1) + entry)


def trak(
    handler: str = "vide",
    sample_format: str = "avc1",
    track_id: int = 1,
    edits: Sequence[EDIT] | None = None,
) -> bytes:
    """A track; `edits` None writes no edts box at all, an empty list writes an empty one."""
    sample_table = box("stbl", stsd(sample_format))
    media = box("mdia", hdlr(handler) + box("minf", sample_table))
    edit_box = b"" if edits is None else box("edts", elst(edits))
    return box("trak", tkhd(track_id) + edit_box + media)


def moov(*children: bytes) -> bytes:
    return box("moov", b"".join(children))


def mdta_meta(*names: str) -> bytes:
    """Metadata in the Apple key table style: a keys box and numbered items that hold the values."""
    entries = b"".join(
        struct.pack(">I", 8 + len(name.encode())) + b"mdta" + name.encode() for name in names
    )
    keys = full_box("keys", struct.pack(">I", len(names)) + entries)
    atom = data_atom()
    items = b"".join(
        struct.pack(">I", 8 + len(atom)) + struct.pack(">I", number) + atom
        for number in range(1, len(names) + 1)
    )
    return full_box("meta", hdlr("mdta") + keys + box("ilst", items))


def data_atom() -> bytes:
    return box("data", bytes(8) + b"v")


def itunes_meta(*names: str, quicktime: bool = False) -> bytes:
    """Metadata in the iTunes style: items named by four characters, with or without a full box."""
    items = b"".join(box(name, data_atom()) for name in names)
    body = hdlr("mdir") + box("ilst", items)
    return box("meta", body) if quicktime else full_box("meta", body)


def nested(path: Sequence[str], payload: bytes) -> bytes:
    """The payload inside boxes of the given types, outermost first."""
    for kind in reversed(path):
        payload = box(kind, payload)
    return payload


def media_data(size: int = 32) -> bytes:
    return box("mdat", bytes(size))


def healthy(*extra_in_moov: bytes) -> bytes:
    """What a good delivery looks like to the walker: the index first, two tracks, no edit list."""
    tracks = trak("vide", "avc1", 1) + trak("soun", "mp4a", 2)
    return ftyp() + moov(tracks, *extra_in_moov) + box("free") + media_data()
