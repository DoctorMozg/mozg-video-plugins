"""Upload records for the tests: hashes, addresses and rows that need no real upload."""

from __future__ import annotations

import hashlib
from pathlib import Path

from fal_ledger_docs import NOON
from falkit.media_files import sha256_of
from falkit.upload_records import (
    FileOrigin,
    Origin,
    PartOrigin,
    PreparedRecord,
    SliceOrigin,
    TailOrigin,
    UploadRecord,
    UploadRecords,
)

FILE_URL = "https://v3.fal.media/files/zebra/plate.png"
OTHER_URL = "https://v3.fal.media/files/lion/other.png"
VIDEO_URL = "https://v3.fal.media/files/panda/tail.mp4"
SOUND_URL = "https://v3.fal.media/files/koala/slice.wav"
PART_URL = "https://v3.fal.media/files/otter/part.wav"


def sha(label: str) -> str:
    """A stable hash for a name, so a test reads `sha("plate")` and not 64 digits."""
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


PLATE = sha("plate")
FILE_ORIGIN = f'{{"kind":"file","path":"/work/plates/plate.png","source_sha256":"{PLATE}"}}'
TAIL_ORIGIN = (
    f'{{"kind":"tail","request":"s02","seconds":3.0,"source_sha256":"{sha("s02 output")}"}}'
)
SLICE_ORIGIN = (
    '{"kind":"slice","path":"/work/song.wav","start":12.5,"end":20.5,'
    f'"source_sha256":"{sha("song")}"}}'
)
PART_ORIGIN = (
    '{"kind":"part","request":"voice","start":0.5,"end":4.0,'
    f'"source_sha256":"{sha("voice output")}"}}'
)


def upload_row(origin: str = FILE_ORIGIN, **fields: object) -> bytes:
    """An `uploaded` row as the module writes it, for a test that reads one back."""
    shown = {"bytes": 1234, "duration_s": "null", "sha256": f'"{PLATE}"', "url": f'"{FILE_URL}"'}
    shown.update({name: str(value) for name, value in fields.items()})
    body = f'"bytes":{shown["bytes"]},"duration_s":{shown["duration_s"]},"origin":{origin},'
    body += f'"sha256":{shown["sha256"]},"url":{shown["url"]}'
    return f'{{"v":1,"kind":"uploaded","t":{NOON},{body}}}\n'.encode()


def a_file(path: str = "/work/plates/plate.png", source: str = "plate") -> FileOrigin:
    return FileOrigin(path, sha(source))


def a_tail(request: str = "s02", seconds: float = 3.0, source: str = "s02 output") -> TailOrigin:
    return TailOrigin(request, seconds, sha(source))


def a_slice(
    path: str = "/work/song.wav", start: float = 12.5, end: float = 20.5, source: str = "song"
) -> SliceOrigin:
    return SliceOrigin(path, start, end, sha(source))


def a_part(
    request: str = "voice", start: float = 0.5, end: float = 4.0, source: str = "voice output"
) -> PartOrigin:
    return PartOrigin(request, start, end, sha(source))


def an_upload(
    origin: Origin | None = None,
    url: str = FILE_URL,
    label: str = "plate",
    size: int = 1234,
    duration_s: float | None = None,
) -> UploadRecord:
    """An upload of the bytes named `label`."""
    return UploadRecord(sha(label), size, url, duration_s, origin or a_file())


def upload_file(records: UploadRecords, path: Path, url: str = FILE_URL) -> None:
    """Records that the bytes now in `path` went up and were given `url`."""
    digest = sha256_of(path)[0]
    records.add_upload(an_upload(FileOrigin(str(path), digest), url, label=path.name))


def a_prepared(
    origin: Origin | None = None,
    label: str = "stripped plate",
    size: int = 1200,
    path: str = "/home/media/file-1.png",
) -> PreparedRecord:
    return PreparedRecord(sha(label), size, path, origin or a_file())


def unchecked_upload(**fields: object) -> UploadRecord:
    """An upload built from values that may be wrong, to see what the record says to them."""
    values: dict[str, object] = {
        "sha256": sha("plate"),
        "size": 1234,
        "url": FILE_URL,
        "duration_s": None,
        "origin": a_file(),
    }
    return UploadRecord(**(values | fields))  # type: ignore[arg-type]


def unchecked_prepared(**fields: object) -> PreparedRecord:
    values: dict[str, object] = {
        "sha256": sha("stripped plate"),
        "size": 1200,
        "path": "/home/media/file-1.png",
        "origin": a_file(),
    }
    return PreparedRecord(**(values | fields))  # type: ignore[arg-type]


def many_uploads(count: int) -> list[UploadRecord]:
    """Uploads of different bytes under different addresses, as several processes would write."""
    return [
        an_upload(
            a_file(f"/work/{number}.png", f"file {number}"), f"{FILE_URL}/{number}", f"b{number}"
        )
        for number in range(count)
    ]


def rows_in(records: UploadRecords) -> list[bytes]:
    """The lines of the records file as written, without their newlines."""
    path: Path = records.path
    return path.read_bytes().splitlines() if path.exists() else []


def put_raw(records: UploadRecords, data: bytes) -> None:
    """Adds bytes to the records file as they are: a damaged line, or a cut-off last row."""
    records.path.parent.mkdir(parents=True, exist_ok=True)
    with records.path.open("ab") as handle:
        handle.write(data)
