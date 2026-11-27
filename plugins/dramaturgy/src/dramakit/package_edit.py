"""A package file read with its text, and written back with some members set and the rest kept."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import product
from pathlib import Path
from typing import Final

from dramakit.errors import PackageError
from dramakit.queue_file import write_queue_text
from dramakit.strict_json import MAX_JSON_BYTES, StrictJsonError, loads_strict
from dramakit.textfile import decode_utf8, read_capped

LOG = logging.getLogger(__name__)

_WHAT: Final = "the package file"


@dataclass(frozen=True)
class Layout:
    """How `json.dumps` is called to write a document the way a file already has it."""

    indent: int | str | None = 2
    ensure_ascii: bool = False
    final_newline: bool = True

    def render(self, document: object) -> str:
        text = json.dumps(document, indent=self.indent, ensure_ascii=self.ensure_ascii)
        return f"{text}\n" if self.final_newline else text


# The usual layout comes first, and a file that two of them write alike is taken to have it.
_KNOWN: Final = tuple(
    Layout(indent, ensure_ascii, final_newline)
    for indent, ensure_ascii, final_newline in product(
        (2, 4, "\t", None), (False, True), (True, False)
    )
)


@dataclass(frozen=True)
class PackageFile:
    """The package file as it was read: its text, the JSON in it and the layout of the text."""

    path: Path
    text: str
    document: dict[str, object]
    # None where no layout of `json.dumps` writes this text again; a write then changes its form.
    layout: Layout | None


def read_package_file(path: Path) -> PackageFile:
    """Reads the package file once, so the text, the JSON and the layout agree with each other."""
    try:
        data = read_capped(path, _WHAT, MAX_JSON_BYTES, PackageError)
        text = decode_utf8(data, _WHAT, path, PackageError)
        document = loads_strict(text)
    except json.JSONDecodeError as error:
        raise PackageError(f"{_WHAT} {path} is not valid JSON: {error}") from error
    except StrictJsonError as error:
        raise PackageError(f"{_WHAT} {path}: {error}") from error
    except OSError as error:
        raise PackageError(str(error)) from error
    if not isinstance(document, dict):
        raise PackageError(f"{_WHAT} {path} holds a JSON {type(document).__name__}, not an object")
    layout = next((known for known in _KNOWN if known.render(document) == text), None)
    LOG.debug("read %s: %d characters, layout %s", path, len(text), layout)
    return PackageFile(path, text, document, layout)


def write_package_file(original: PackageFile, document: Mapping[str, object]) -> bool:
    """Replaces the file with `document` in one step, in the layout the file had; says whether
    that layout was kept. A file that changed since it was read is left alone.
    """
    layout = original.layout or Layout()
    if original.layout is None:
        LOG.warning("%s is in a layout json cannot write again; using the usual one", original.path)
    # A link to the package file stays a link: the file it points to is the one replaced.
    write_queue_text(original.path.resolve(), layout.render(document), original.text)
    return original.layout is not None


def object_member(owner: Mapping[str, object], name: str) -> dict[str, object]:
    """A member that must itself be an object; the loader has read it, so this only narrows."""
    held = owner.get(name)
    if not isinstance(held, dict):
        raise PackageError(f"{name} of the package file is not a JSON object")
    return held


def with_members(
    owner: Mapping[str, object], members: Mapping[str, object], *, after: str | None = None
) -> dict[str, object]:
    """The object with `members` set: a key it has keeps its place, and the new keys go behind
    `after`, in the order given, when the object has that key, and at the end when it has not.
    """
    result = {key: members.get(key, value) for key, value in owner.items()}
    for key in members:
        if key not in owner:
            result = _inserted(result, key, members[key], after)
            after = key
    return result


def _inserted(
    owner: dict[str, object], key: str, value: object, after: str | None
) -> dict[str, object]:
    if after not in owner:
        return {**owner, key: value}
    placed: dict[str, object] = {}
    for name, held in owner.items():
        placed[name] = held
        if name == after:
            placed[key] = value
    return placed
