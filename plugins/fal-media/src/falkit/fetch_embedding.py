"""A cloned voice is a safetensors embedding with no sound: its layout is checked, not its audio."""

from __future__ import annotations

import json
import logging
import os
import struct
from dataclasses import dataclass
from pathlib import Path

from falkit.errors import FalError
from falkit.strict_json import StrictJsonError, loads_strict
from falkit.text import clipped, quoted

LOG = logging.getLogger(__name__)

EMBEDDING_TYPE = "application/x-safetensors"
EMBEDDING_SUFFIX = ".safetensors"
FORMAT_NAME = "safetensors"
# The reference library refuses a header over 100 MB; an embedding's is a few hundred bytes.
MAX_HEADER_BYTES = 1_000_000
LENGTH_BYTES = 8


class EmbeddingError(FalError):
    """A file that is called a speaker embedding and is not a whole safetensors file."""


@dataclass(frozen=True)
class Embedding:
    """What the header of a safetensors file names."""

    tensors: tuple[str, ...]


def is_embedding(final: Path) -> bool:
    """The file was named `.safetensors`, by its link or by the type the server sent."""
    return final.suffix == EMBEDDING_SUFFIX


def read_embedding(path: Path) -> Embedding:
    """Checks the layout of a safetensors file: its header, and that the tensors fill the rest."""
    if not isinstance(path, Path):
        raise ValueError(f"path must be a Path, got {quoted(path)}")
    size = os.stat(path).st_size
    with path.open("rb") as file:
        prefix = file.read(LENGTH_BYTES)
        if len(prefix) < LENGTH_BYTES:
            raise EmbeddingError(
                f"not a safetensors file: it is shorter than the {LENGTH_BYTES} bytes "
                "of its header length"
            )
        (length,) = struct.unpack("<Q", prefix)
        if not 0 < length <= min(MAX_HEADER_BYTES, size - LENGTH_BYTES):
            raise EmbeddingError(
                f"not a safetensors file: it claims a header of {length} bytes in a file of {size}"
            )
        raw = file.read(length)
    header = _header(raw)
    data_size = size - LENGTH_BYTES - length
    names = _check_tensors(header, data_size)
    LOG.info("%s holds %d tensor(s) in %d bytes", path.name, len(names), size)
    return Embedding(names)


def _header(raw: bytes) -> dict[str, object]:
    try:
        header = loads_strict(raw.decode("utf-8"))
    except (UnicodeDecodeError, StrictJsonError, ValueError, json.JSONDecodeError) as error:
        raise EmbeddingError(
            f"not a safetensors file: its header is not JSON ({clipped(str(error))})"
        ) from error
    if not isinstance(header, dict):
        raise EmbeddingError(
            f"not a safetensors file: its header must be an object, got {quoted(header)}"
        )
    return header


def _check_tensors(header: dict[str, object], data_size: int) -> tuple[str, ...]:
    spans: list[tuple[int, int]] = []
    names: list[str] = []
    for name, entry in header.items():
        if name == "__metadata__":
            continue
        spans.append(_span(name, entry))
        names.append(name)
    if not names:
        raise EmbeddingError("not a safetensors file: its header holds no tensor")
    reached = 0
    for begin, end in sorted(spans):
        if begin != reached:
            raise EmbeddingError(
                f"not a safetensors file: its tensors leave a gap or overlap at byte {reached}"
            )
        reached = end
    if reached != data_size:
        left = "unaccounted for" if reached < data_size else "missing"
        raise EmbeddingError(
            f"not a safetensors file: its tensors end at {reached} of {data_size} data bytes "
            f"({abs(data_size - reached)} bytes {left})"
        )
    return tuple(names)


def _span(name: str, entry: object) -> tuple[int, int]:
    where = quoted(name)
    if not isinstance(entry, dict):
        raise EmbeddingError(f"not a safetensors file: tensor {where} must be an object")
    dtype, shape, offsets = entry.get("dtype"), entry.get("shape"), entry.get("data_offsets")
    if not isinstance(dtype, str) or not dtype:
        raise EmbeddingError(f"not a safetensors file: tensor {where} has no dtype text")
    if not isinstance(shape, list) or not all(_whole(each, 0) for each in shape):
        raise EmbeddingError(
            f"not a safetensors file: tensor {where} has a shape that is no list of sizes"
        )
    if not (
        isinstance(offsets, list)
        and len(offsets) == 2
        and _whole(offsets[0], 0)
        and _whole(offsets[1], 0)
        and offsets[0] <= offsets[1]
    ):
        raise EmbeddingError(
            f"not a safetensors file: tensor {where} has data_offsets that are not "
            "two ascending positions"
        )
    return offsets[0], offsets[1]


def _whole(value: object, least: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= least
