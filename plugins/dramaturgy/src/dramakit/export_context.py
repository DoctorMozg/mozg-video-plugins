"""What the passes that build an export share: the package, where it lies, the problems."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

from dramakit.export_frame import Frame, FrameError, frame_of
from dramakit.export_handles import HandleLayout
from dramakit.export_index import PackageIndex
from dramakit.export_model import IdBook, Tally
from dramakit.export_refs import Folders
from dramakit.package import Brief, Package, VocalStem
from dramakit.package_song import check_vocal_stem
from dramakit.package_takes import Takes
from dramakit.subject import Subject, Unavailable
from dramakit.text import is_blank


@dataclass(frozen=True)
class ExportContext:
    """One package being turned into a document; every pass reads it and adds to the same tally."""

    subject: Subject
    index: PackageIndex
    tally: Tally
    folders: Folders

    @property
    def package(self) -> Package:
        return self.subject.package

    @property
    def brief(self) -> Brief:
        return self.subject.package.brief

    @cached_property
    def layout(self) -> HandleLayout:
        """The handles each generated shot asks for, told once for the whole export."""
        return HandleLayout(self.subject)

    @cached_property
    def takes(self) -> Takes:
        """The takes as the requests ask for them: the planned windows moved by the handles."""
        return Takes(self.package, self.layout.of)

    @cached_property
    def vocal_stem(self) -> VocalStem | None:
        """The vocal stem of the song, None when the brief records none. Once the package folder
        is known, a stem whose file is gone or whose bytes changed is refused; it is hashed once.
        """
        song = self.brief.song
        stem = None if song is None else song.vocal_stem
        # A stem that names no file is a problem the manifest tells, not a file to hash.
        if stem is not None and not is_blank(stem.file):
            path = self.folders.located(stem.file)
            if path is not None:
                check_vocal_stem(path, stem)
        return stem

    def frame(self) -> Frame | None:
        """The picture size of the brief, or None with a problem at the field that gives none.
        A tier that the generator was measured to return at the ratio is the size measured.
        """
        try:
            asked = frame_of(self.brief.resolution, self.brief.aspect_ratio)
        except FrameError as error:
            self.tally.problem(f"brief.{error.field}", str(error))
            return None
        if not asked.derived:
            return asked
        try:
            measured = self.subject.generator.size_of(asked.tier, self.brief.aspect_ratio)
        except Unavailable:
            return asked
        return asked if measured is None else Frame(measured.width, measured.height)


@dataclass(frozen=True)
class PlanContext(ExportContext):
    """The context of a generation plan, which also knows the ids it has taken."""

    ids: IdBook
