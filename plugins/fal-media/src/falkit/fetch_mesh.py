"""A mesh is a binary glTF file that ffprobe cannot read, so its layout is checked instead."""

from __future__ import annotations

import json
import logging
import os
import struct
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

from falkit.errors import FalError
from falkit.strict_json import StrictJsonError, loads_strict
from falkit.text import clipped, quoted
from falkit.validate import require_text

LOG = logging.getLogger(__name__)

MESH_SUFFIX = ".glb"
MESH_TYPES = frozenset({"model/gltf-binary"})
FORMAT_NAME = "glb"
# The GLB layout of glTF 2.0: a 12-byte header, then chunks of length, type and data.
MAGIC = b"glTF"
VERSION = 2
HEADER_BYTES = 12
CHUNK_HEADER_BYTES = 8
JSON_CHUNK = 0x4E4F534A
BIN_CHUNK = 0x004E4942
# A mesh's JSON describes nodes and accessors; one over 64 MB is no model fal returned.
MAX_JSON_BYTES = 64_000_000
# A 3D call also returns other formats of the model; each is checked by what opens it.
COMPANION_SUFFIXES = frozenset({".obj", ".mtl", ".fbx", ".usdz"})
FBX_STARTS = (b"Kaydara FBX Binary", b"; FBX")
ZIP_START = b"PK\x03\x04"
# An OBJ names its vertices early; a file with none in its first 64 MB is no model.
MAX_TEXT_SCAN_BYTES = 64_000_000


class MeshError(FalError):
    """A file that is called a mesh and is not a whole binary glTF 2.0 file."""


@dataclass(frozen=True)
class Mesh:
    """What the JSON chunk of a GLB file counts."""

    meshes: int
    materials: int
    has_binary: bool
    # A viewer without one of these drops what it carries, such as WebP textures.
    required_extensions: tuple[str, ...] = ()
    # Kept for the inspection, so the JSON is parsed once; the span is (offset, length).
    document: Mapping[str, object] = field(default_factory=dict, repr=False, compare=False)
    binary_span: tuple[int, int] | None = None


def is_mesh(final: Path) -> bool:
    """The file was named `.glb`, by its link or by the kind of the call."""
    return final.suffix == MESH_SUFFIX


def read_companion(path: Path, suffix: str) -> str:
    """Checks another format of the model, named by `suffix`, by its opening or its keywords."""
    if not isinstance(path, Path):
        raise ValueError(f"path must be a Path, got {quoted(path)}")
    suffix = require_text(suffix, "suffix").lower()
    with path.open("rb") as file:
        if suffix == ".fbx":
            if not file.read(32).startswith(FBX_STARTS):
                raise MeshError("not an FBX file: it has neither the binary nor the text header")
        elif suffix == ".usdz":
            if file.read(4) != ZIP_START:
                raise MeshError("not a USDZ file: it is no zip archive")
        elif suffix in (".obj", ".mtl"):
            _require_keyword(file, b"v " if suffix == ".obj" else b"newmtl ", suffix)
        else:
            raise MeshError(f"no check for a {suffix or 'nameless'} file of a 3D model")
    return suffix.removeprefix(".")


def _require_keyword(file: BinaryIO, keyword: bytes, suffix: str) -> None:
    scanned = 0
    for line in file:
        scanned += len(line)
        if line.lstrip().startswith(keyword):
            return
        if scanned > MAX_TEXT_SCAN_BYTES:
            break
    what = "vertex" if suffix == ".obj" else "material"
    raise MeshError(f"not a {suffix.removeprefix('.').upper()} file: it names no {what}")


def read_mesh(path: Path) -> Mesh:
    """Checks a GLB file: its header, that its chunks fill it exactly, and its JSON chunk."""
    if not isinstance(path, Path):
        raise ValueError(f"path must be a Path, got {quoted(path)}")
    size = os.stat(path).st_size
    with path.open("rb") as file:
        header = file.read(HEADER_BYTES)
        if len(header) < HEADER_BYTES:
            raise MeshError(f"not a GLB file: it is shorter than its {HEADER_BYTES}-byte header")
        magic, version, length = struct.unpack("<4sII", header)
        if magic != MAGIC:
            raise MeshError(f"not a GLB file: it starts with {magic!r}, not {MAGIC!r}")
        if version != VERSION:
            raise MeshError(f"not a glTF 2.0 file: its header says version {version}")
        if length != size:
            raise MeshError(f"not a whole GLB file: its header says {length} bytes, it has {size}")
        document, span = _chunks(file, size)
    mesh = Mesh(
        _count(document, "meshes"),
        _count(document, "materials"),
        span is not None,
        _required_extensions(document),
        document,
        span,
    )
    if not mesh.meshes:
        raise MeshError("not a mesh: the GLB file holds no mesh")
    LOG.info("%s holds %d mesh(es) in %d bytes", path.name, mesh.meshes, size)
    return mesh


def _chunks(file: BinaryIO, size: int) -> tuple[dict[str, object], tuple[int, int] | None]:
    position = HEADER_BYTES
    document: dict[str, object] | None = None
    span: tuple[int, int] | None = None
    while position < size:
        head = file.read(CHUNK_HEADER_BYTES)
        if len(head) < CHUNK_HEADER_BYTES:
            raise MeshError(f"not a whole GLB file: a chunk header is cut at byte {position}")
        length, kind = struct.unpack("<II", head)
        position += CHUNK_HEADER_BYTES + length
        if position > size:
            raise MeshError(f"not a whole GLB file: a chunk runs to byte {position} of {size}")
        if document is None:
            if kind != JSON_CHUNK or length > MAX_JSON_BYTES:
                raise MeshError("not a GLB file: its first chunk is not a JSON chunk")
            document = _document(file.read(length))
        else:
            if kind == BIN_CHUNK and span is None:
                span = (position - length, length)
            file.seek(length, os.SEEK_CUR)
    if document is None:
        raise MeshError("not a GLB file: it has no JSON chunk")
    return document, span


def _document(raw: bytes) -> dict[str, object]:
    try:
        document = loads_strict(raw.decode("utf-8").rstrip(" "))
    except (UnicodeDecodeError, StrictJsonError, ValueError, json.JSONDecodeError) as error:
        raise MeshError(
            f"not a GLB file: its JSON chunk is not JSON ({clipped(str(error))})"
        ) from error
    if not isinstance(document, dict) or not isinstance(document.get("asset"), dict):
        raise MeshError("not a glTF file: its JSON chunk has no asset object")
    return document


def _required_extensions(document: dict[str, object]) -> tuple[str, ...]:
    names = document.get("extensionsRequired", [])
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        raise MeshError(
            f"not a glTF file: extensionsRequired must be a list of names, got {quoted(names)}"
        )
    return tuple(names)


def _count(document: dict[str, object], key: str) -> int:
    entries = document.get(key, [])
    if not isinstance(entries, list):
        raise MeshError(f"not a glTF file: {key} must be a list, got {quoted(entries)}")
    return len(entries)
