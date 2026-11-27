"""A maker of prepared files for the tests: it names the files it would make and fails on demand."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from fal_upload_records_docs import sha
from falkit.media_cut import CutError, PreparedMedia
from falkit.media_files import sha256_of
from falkit.media_links import FetchedSource
from falkit.upload_records import (
    FileOrigin,
    FrameOrigin,
    PartOrigin,
    PreparedRecord,
    SliceOrigin,
    TailOrigin,
)

TAIL_SIZE = 2048
COPY_SIZE = 1200
SLICE_SIZE = 4096
FRAME_SIZE = 3072


class FakeMaker:
    """Answers like `MediaCutter` without cutting; the same bytes give the same copy.

    `failing` maps a request id or a file name to the reason it cannot be made; questions are noted.
    """

    def __init__(self, folder: Path, failing: Mapping[str, str] | None = None) -> None:
        self._folder = folder
        self._failing = failing or {}
        self.tails: list[tuple[FetchedSource, str, float]] = []
        self.files: list[Path] = []
        self.slices: list[tuple[Path, float, float]] = []
        self.parts: list[tuple[FetchedSource, str, float, float]] = []
        self.frames: list[tuple[FetchedSource, str, float]] = []

    def cut_tail(self, source: FetchedSource, request: str, seconds: float) -> PreparedMedia:
        self.tails.append((source, request, seconds))
        self._refuse(request)
        digest = sha(f"tail {source.sha256} {seconds}")
        path = self._folder / f"tail-{digest[:12]}.mp4"
        origin = TailOrigin(request, seconds, source.sha256)
        return PreparedMedia(PreparedRecord(digest, TAIL_SIZE, str(path), origin))

    def cut_frame(self, source: FetchedSource, request: str, seconds: float) -> PreparedMedia:
        self.frames.append((source, request, seconds))
        self._refuse(request)
        digest = sha(f"frame {source.sha256} {seconds}")
        path = self._folder / f"frame-{source.sha256[:12]}-{seconds:g}s.png"
        origin = FrameOrigin(request, seconds, source.sha256)
        return PreparedMedia(PreparedRecord(digest, FRAME_SIZE, str(path), origin))

    def cut_slice(self, path: Path, start: float, end: float) -> PreparedMedia:
        self.slices.append((path, start, end))
        self._refuse(path.name)
        source = sha256_of(path)[0]
        digest = sha(f"slice {source} {start} {end}")
        made = self._folder / f"slice-{source[:12]}-{start:g}-{end:g}.wav"
        origin = SliceOrigin(str(path), start, end, source)
        return PreparedMedia(PreparedRecord(digest, SLICE_SIZE, str(made), origin))

    def cut_part(
        self, source: FetchedSource, request: str, start: float, end: float
    ) -> PreparedMedia:
        self.parts.append((source, request, start, end))
        self._refuse(request)
        digest = sha(f"part {source.sha256} {start} {end}")
        made = self._folder / f"part-{source.sha256[:12]}-{start:g}-{end:g}.wav"
        origin = PartOrigin(request, start, end, source.sha256)
        return PreparedMedia(PreparedRecord(digest, SLICE_SIZE, str(made), origin))

    def clean_copy(self, path: Path) -> PreparedMedia:
        self.files.append(path)
        self._refuse(path.name)
        source = sha256_of(path)[0]
        copy = self._folder / f"file-{source[:12]}{path.suffix}"
        origin = FileOrigin(str(path), source)
        return PreparedMedia(PreparedRecord(sha(f"copy {source}"), COPY_SIZE, str(copy), origin))

    def _refuse(self, name: str) -> None:
        if name in self._failing:
            raise CutError(self._failing[name])
