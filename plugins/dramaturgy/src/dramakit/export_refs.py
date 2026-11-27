"""The media a request points at: the marker in the input, and the token the prompt names it by."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from dramakit.profile_values import RequestShape
from dramakit.validate import require_non_negative, require_number, require_text

LOG = logging.getLogger(__name__)


def _seconds(value: float) -> str:
    """A second to the millisecond with no trailing zeros, so 12.0 is 12 and 12.5 is 12.5."""
    return f"{round(value, 3) + 0.0:.3f}".rstrip("0").rstrip(".")


class RefKind(StrEnum):
    """The value is the word of the prompt token, such as the Image of `@Image1`."""

    IMAGE = "Image"
    VIDEO = "Video"
    AUDIO = "Audio"

    @property
    def profile_word(self) -> str:
        """The word a profile row uses for the kind: image, video or audio."""
        return self.value.lower()


@dataclass(frozen=True)
class MediaRef:
    """A file a request takes in: where the plan finds it, and the token a prompt calls it by."""

    kind: RefKind
    marker: str
    token: str
    # The request whose output the marker stands for; None for a local file.
    needs: str | None = None


class MediaRefs:
    """The references of one request in the order they are sent, which is the order they are named.
    A token is the position among the references of its kind and never changes afterwards.
    """

    def __init__(self, shape: RequestShape) -> None:
        self._shape = shape
        self._items: list[MediaRef] = []

    def add(self, kind: RefKind, marker: str, needs: str | None = None) -> MediaRef:
        """The reference to a marker; the same marker added twice is one reference."""
        require_text(marker, "the marker of a reference")
        for item in self._items:
            if item.kind is kind and item.marker == marker:
                return item
        token = self._shape.token_of(kind.value, self.count(kind) + 1)
        added = MediaRef(kind, marker, token, needs)
        self._items.append(added)
        LOG.debug("reference %s is %s", token, marker)
        return added

    def count(self, kind: RefKind) -> int:
        return sum(1 for item in self._items if item.kind is kind)

    def markers(self, kind: RefKind) -> list[str]:
        return [item.marker for item in self._items if item.kind is kind]

    def needs(self) -> tuple[str, ...]:
        """The requests whose output the references wait for, each once, in sending order."""
        return tuple(dict.fromkeys(item.needs for item in self._items if item.needs is not None))

    def __len__(self) -> int:
        return len(self._items)


@dataclass(frozen=True)
class Folders:
    """Where the package file and the document made from it lie, to restate a package path from
    there. A run without a package folder looks at no file.
    """

    package: Path | None = None
    output: Path | None = None

    def __post_init__(self) -> None:
        for name, folder in (("package", self.package), ("output", self.output)):
            if folder is not None and not folder.is_absolute():
                raise ValueError(f"the {name} folder must be an absolute path, got {str(folder)!r}")

    def file_marker(self, file: str) -> str:
        """The `@file:` marker of a file the package names relative to its own file.
        Without both folders the plan is taken to lie beside the package, and the path stays.
        """
        require_text(file, "the file of an asset")
        return f"@file:{self._restated(file)}"

    def slice_marker(self, file: str, from_s: float, to_s: float) -> str:
        """The `@slice:` marker of the stretch `from_s` to `to_s` of a song, the path restated as
        `file_marker` restates it and the seconds written to the millisecond.
        """
        require_text(file, "the file of a song")
        start, end = (
            require_non_negative(from_s, "the start of a slice"),
            require_number(to_s, "the end of a slice"),
        )
        if not end > start:
            raise ValueError(f"a slice must end after it starts, got {from_s} to {to_s}")
        return f"@slice:{self._restated(file)}:{_seconds(start)}:{_seconds(end)}"

    def part_marker(self, request_id: str, from_s: float, to_s: float) -> str:
        """The `@part:` marker of the stretch `from_s` to `to_s` of the sound of the output of an
        earlier request, the seconds written as `slice_marker` writes them.
        """
        require_text(request_id, "the id of a request")
        start, end = (
            require_non_negative(from_s, "the start of a part"),
            require_number(to_s, "the end of a part"),
        )
        if not end > start:
            raise ValueError(f"a part must end after it starts, got {from_s} to {to_s}")
        return f"@part:{request_id}:{_seconds(start)}:{_seconds(end)}"

    def _restated(self, file: str) -> str:
        if self.package is not None and self.output is not None and not Path(file).is_absolute():
            return Path(os.path.relpath(self.package / file, self.output)).as_posix()
        return file

    def manifest_file(self, file: str) -> str:
        """A package file as a manifest writes it: relative to the folder of the manifest while the
        file lies below it, else absolute, since the checker warns of a path that climbs out.
        """
        require_text(file, "the file of a stem")
        # Without both folders the manifest is taken to lie beside the package.
        if self.package is None or self.output is None:
            return file
        where = Path(os.path.normpath(self.package / file))
        if where.is_relative_to(self.output):
            return where.relative_to(self.output).as_posix()
        return where.as_posix()

    def film_folder(self, film: str) -> str:
        """The film's folder as a written document names it: `brief.film_folder` counts from the
        package file, the document from its own folder, so a plan in drama/export/r1 reads ../../..
        """
        require_text(film, "the folder of the film")
        return self.from_document(film)

    def from_document(self, path: str) -> str:
        """A path the package names from its own folder, named from the folder of the document."""
        if self.package is None or self.output is None or Path(path).is_absolute():
            return path
        return Path(os.path.relpath(os.path.normpath(self.package / path), self.output)).as_posix()

    def located(self, file: str) -> Path | None:
        """Where a package file lies on disk, or None while the package folder is not known."""
        require_text(file, "the file of a stem")
        return None if self.package is None else self.package / file
