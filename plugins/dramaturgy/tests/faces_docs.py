"""A face sheet on disk beside a package, stand-ins for ffmpeg, and runs of `faces crop`."""

from __future__ import annotations

import io
import struct
import zlib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from document_edits import Json
from dramakit.cli import CommandLine
from dramakit.errors import DramaError
from dramakit.faces_cli import faces_command
from dramakit.image_crop import ImageTools
from dramakit.panel_grid import Box, PixelSize
from dramakit.toolchain import Toolchain
from seal_docs import WriteWhole, put_files
from stage_docs import without

Answer = tuple[int, str, str]
Run = Callable[..., Answer]
MakeDocument = Callable[..., Json]
WriteSheet = Callable[..., Path]

STUB = Toolchain({"dramakit": "9.9.9"}, "d" * 64)

SHEET_ID = "fisherman-ref"
SHEET_FILE = "Refs/fisherman-faces.png"
SHEET_SIZE = PixelSize(800, 400)
# Eight panels in two rows; the second row is the expressions, which no view is cut from.
GRID = "2x4"
ROW_OF_VIEWS = "front,three_quarter_left,three_quarter_right,profile_left,,,,"
PLATES = "media/plates"

# The harbour sheet is a kept file of the user's: a plate to generate has no file to cut.
SHEET_EDITS: Json = {"assets[1].source": "user", "assets[1].file": SHEET_FILE}


def panel_colour(panel: int) -> tuple[int, int, int]:
    """A colour of its own for each panel of a test sheet, so a crop shows which panel it is."""
    return 20 + 28 * panel, 235 - 28 * panel, 60 + 10 * panel


def sheet_png(size: PixelSize, rows: int, cols: int, note: str | None = None) -> bytes:
    """An RGB PNG of `size` whose panels are flat colours; `note` goes in a text chunk."""
    columns = [x * cols // size.width for x in range(size.width)]
    scanlines = [
        b"\x00" + b"".join(bytes(panel_colour(row * cols + column)) for column in columns)
        for row in range(rows)
    ]
    image = b"".join(scanlines[y * rows // size.height] for y in range(size.height))
    header = struct.pack(">IIBBBBB", size.width, size.height, 8, 2, 0, 0, 0)
    chunks = [(b"IHDR", header)]
    if note is not None:
        chunks.append((b"tEXt", b"Comment\x00" + note.encode("latin-1")))
    chunks += [(b"IDAT", zlib.compress(image)), (b"IEND", b"")]
    return b"\x89PNG\r\n\x1a\n" + b"".join(_chunk(kind, data) for kind, data in chunks)


def _chunk(kind: bytes, data: bytes) -> bytes:
    checked = zlib.crc32(kind + data)
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", checked)


@dataclass
class FakeTools:
    """Stands in for ffmpeg and ffprobe: a crop writes a few bytes, and a size is the box's."""

    sheet: PixelSize = SHEET_SIZE
    # The call number (from 1) of the crop that fails, or None.
    failing_crop: int | None = None
    crops: list[tuple[Path, Box, Path]] = field(default_factory=list)
    _sizes: dict[Path, PixelSize] = field(default_factory=dict)

    def size(self, path: Path) -> PixelSize:
        return self._sizes.get(path, self.sheet)

    def crop(self, source: Path, box: Box, target: Path) -> None:
        if self.failing_crop == len(self.crops) + 1:
            raise DramaError(f"cannot cut {target.name}: ffmpeg said it is not a picture")
        self.crops.append((source, box, target))
        target.write_bytes(f"the crop at {box}".encode())
        self._sizes[target] = PixelSize(box.width, box.height)

    @property
    def tools(self) -> ImageTools:
        return ImageTools(size=self.size, crop=self.crop)


@pytest.fixture
def fake_tools() -> FakeTools:
    return FakeTools()


@pytest.fixture
def write_sheet(make_document: MakeDocument, write_whole: WriteWhole) -> WriteSheet:
    """Writes the harbour package whose fisherman sheet is a kept file, with the file beside it;
    gives the path of the package file. `edits` change the document, `unsealed` takes the
    provenance out of it.
    """

    def write(*, edits: Json | None = None, unsealed: bool = False) -> Path:
        document = make_document({**SHEET_EDITS, **(edits or {})})
        package = write_whole(without(document, "tail.provenance") if unsealed else document)
        put_files(package.parent, SHEET_FILE)
        return package

    return write


@pytest.fixture
def run_faces(fake_tools: FakeTools) -> Run:
    """Runs `dramakit faces crop` on the arguments after it, with the fake tools unless given."""

    def run(*argv: str, tools: ImageTools | None = None, toolchain: Toolchain = STUB) -> Answer:
        out, err = io.StringIO(), io.StringIO()
        command = faces_command(lambda: toolchain, tools or fake_tools.tools)
        status = CommandLine("dramakit", [command]).run(["faces", "crop", *argv], out, err)
        return status, out.getvalue(), err.getvalue()

    return run


def crop_arguments(package: Path, *, views: str = ROW_OF_VIEWS, grid: str = GRID) -> list[str]:
    return [str(package), "--asset", SHEET_ID, "--grid", grid, "--views", views]


def plate_names(package: Path) -> list[str]:
    """The files in the plates folder of the film, which is the folder of the package file."""
    folder = package.parent / PLATES
    return sorted(each.name for each in folder.iterdir()) if folder.is_dir() else []
