"""dvr-deliver --profile platforms: one folder per video with a file for each platform."""

from __future__ import annotations

import logging
import os
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Protocol

from dvrkit.cli_io import shown_path, write_new_text
from dvrkit.covers import COVER_SUFFIX, CoverMaker, SubjectBox, grid_line
from dvrkit.deliver import Report
from dvrkit.deliver_film import VIDEO_SUFFIX, delivery_folder
from dvrkit.deliver_platform_model import DEFAULT_MIN_FREE_GIB, PlatformReport, PlatformRequest
from dvrkit.film_folder import DELIVERY_FOLDER, FilmFolderError, free_stem
from dvrkit.platform_specs import UPLOAD_PLATFORMS
from dvrkit.upload_listing import LISTING_NAME, read_listing
from dvrkit.upload_notes import CoverNote, NoteFile, UploadNotes
from dvrkit.validate import require_non_negative

__all__ = [
    "HORIZONTAL",
    "DeliveredFile",
    "FolderDeliverer",
    "FolderReport",
    "FolderRequest",
    "place_folder",
]

LOG = logging.getLogger(__name__)

# The landscape cut is a plain file named for the site it goes to, with no preset behind it.
HORIZONTAL = "youtube"
NOTES_NAME = "upload.md"


class PlainDelivering(Protocol):
    def deliver(
        self, master: Path, out: Path, cover: Path, cover_at: float | None = None
    ) -> Report: ...


class PlatformDelivering(Protocol):
    def deliver(self, request: PlatformRequest) -> PlatformReport: ...


@dataclass(frozen=True)
class FolderRequest:
    """What one delivery folder is asked to hold: the vertical cut and, maybe, a landscape one."""

    master: Path
    film: Path
    horizontal: Path | None = None
    cover_at: float | None = None
    min_free_gib: float = DEFAULT_MIN_FREE_GIB
    # A picture for the cover of a platform, and where its subject sits; a platform without one
    # gets the frame of the cut at cover_at.
    covers: Mapping[str, Path] = field(default_factory=dict)
    boxes: Mapping[str, SubjectBox] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name in ("master", "film"):
            value = getattr(self, name)
            if not isinstance(value, Path):
                raise ValueError(f"{name} must be a Path, got {value!r}")
        if self.horizontal is not None and not isinstance(self.horizontal, Path):
            raise ValueError(f"horizontal must be a Path or None, got {self.horizontal!r}")
        if self.cover_at is not None:
            require_non_negative(self.cover_at, "cover time")
        require_non_negative(self.min_free_gib, "the space to keep free in GiB")
        for name in (*self.covers, *self.boxes):
            if name not in UPLOAD_PLATFORMS:
                raise ValueError(f"covers belong to {', '.join(UPLOAD_PLATFORMS)}, got {name!r}")


@dataclass(frozen=True)
class DeliveredFile:
    """One file of the folder: where it went and the report of its delivery."""

    platform: str
    video: Path
    report: PlatformReport | Report
    cover: CoverNote | None = None
    cover_ok: bool = True

    @property
    def report_ok(self) -> bool:
        if isinstance(self.report, PlatformReport):
            return self.report.ok
        return not self.report.problems

    @property
    def ok(self) -> bool:
        return self.report_ok and self.cover_ok


@dataclass(frozen=True)
class FolderReport:
    folder: Path
    files: tuple[DeliveredFile, ...]
    notes: Path

    @property
    def ok(self) -> bool:
        return all(each.ok for each in self.files)


def qc_line(delivered: DeliveredFile) -> str:
    """One line for the notes: what the file measured and whether it passed."""
    report = delivered.report
    plain = report.delivery if isinstance(report, PlatformReport) else report
    shape = plain.delivered
    loud = plain.delivered_loudness
    measured = (
        f"{shape.width}x{shape.height} {shape.fps:.2f} fps, {shape.duration:.2f} s, "
        f"{loud.integrated:.1f} LUFS, true peak {loud.true_peak:.1f} dBTP"
    )
    if delivered.report_ok:
        return f"{measured}; ok"
    if isinstance(report, PlatformReport) and report.failed_checks:
        return f"{measured}; FAILED: {', '.join(report.failed_checks)}"
    return f"{measured}; FAILED: {len(plain.problems)} QC problem(s)"


def place_folder(film: Path, video_id: str) -> Path:
    """A new folder named for the video in the delivery/ folder of the film; made here."""
    if not isinstance(film, Path):
        raise ValueError(f"film must be a Path, got {film!r}")
    if not video_id:
        raise FilmFolderError("the master has no name to name the folder of a delivery by")
    base = delivery_folder(Path(os.path.realpath(film)))
    name = free_stem(base, video_id)
    folder = base / name
    try:
        folder.mkdir()
    except OSError as error:
        raise FilmFolderError(
            f"the folder {shown_path(folder)} cannot be made ({error.strerror or error})"
        ) from error
    LOG.info("the delivery of %s goes to %s", video_id, folder)
    return folder


class FolderDeliverer:
    """Delivers a cut to every platform of the folder, one file each, and judges each file."""

    def __init__(self, platform: PlatformDelivering, plain: PlainDelivering) -> None:
        self._platform = platform
        self._plain = plain
        self._covers = CoverMaker()

    def deliver(self, request: FolderRequest) -> FolderReport:
        """A file per platform, then the landscape cut when there is one. A file that fails its
        checks is kept and the rest are still made; a refusal stops the run."""
        # A picture that cannot be a cover is refused before any file is made.
        for source in request.covers.values():
            self._covers.check(source)
        folder = place_folder(request.film, request.master.stem)
        delivered: list[DeliveredFile] = []
        try:
            # The grabbed frames are scratch: the covers are made from them or from a given image.
            with tempfile.TemporaryDirectory(prefix="dvr-frames-") as scratch:
                frames = Path(scratch)
                for platform in UPLOAD_PLATFORMS:
                    delivered.append(self._vertical(request, folder, frames, platform))
                if request.horizontal is not None:
                    delivered.append(self._landscape(request, request.horizontal, folder))
        except BaseException:
            self._drop_if_empty(folder)
            raise
        return FolderReport(folder, tuple(delivered), self._write_notes(request, folder, delivered))

    def _vertical(
        self, request: FolderRequest, folder: Path, frames: Path, platform: str
    ) -> DeliveredFile:
        out = folder / f"{platform}{VIDEO_SUFFIX}"
        asked = PlatformRequest(
            master=request.master,
            out=out,
            cover=frames / f"{platform}.png",
            platform=platform,
            cover_at=request.cover_at,
            min_free_gib=request.min_free_gib,
        )
        report = self._platform.deliver(asked)
        cover, cover_ok = self._cover(request, folder, frames, platform, report)
        # The report names the cover that stays, not the scratch frame it was made from.
        shown = replace(report.delivery, cover=folder / cover.name)
        return DeliveredFile(platform, out, replace(report, delivery=shown), cover, cover_ok)

    def _cover(
        self,
        request: FolderRequest,
        folder: Path,
        frames: Path,
        platform: str,
        report: PlatformReport,
    ) -> tuple[CoverNote, bool]:
        """The cover beside the file, from the given picture or else the frame of the cut."""
        out = folder / f"{platform}{COVER_SUFFIX}"
        source = request.covers.get(platform, frames / f"{platform}.png")
        trim = self._covers.fit(source)
        self._covers.make(source, out)
        box = request.boxes.get(platform)
        # The box is in the pixels of the picture it was read from: it follows the trim.
        mapped = None if box is None else trim.map_box(box)
        grid, grid_ok = grid_line(platform, mapped, trim.size)
        # TikTok's API takes a frame of the video, not an image: the second says which one.
        second = None
        if platform == "tiktok":
            second = request.cover_at
            if second is None:
                second = report.delivery.spec.cover_at
        given = platform in request.covers
        return CoverNote(out.name, second, grid, trim.describe(), given), grid_ok

    def _landscape(self, request: FolderRequest, master: Path, folder: Path) -> DeliveredFile:
        out = folder / f"{HORIZONTAL}{VIDEO_SUFFIX}"
        # A landscape frame is kept as it is: it is a seed for a thumbnail, not a 9:16 cover.
        frame = folder / f"{HORIZONTAL}_cover.png"
        report = self._plain.deliver(master, out, frame, request.cover_at)
        second = request.cover_at if request.cover_at is not None else report.spec.cover_at
        return DeliveredFile(HORIZONTAL, out, report, CoverNote(frame.name, second))

    @staticmethod
    def _write_notes(request: FolderRequest, folder: Path, files: list[DeliveredFile]) -> Path:
        delivery = Path(os.path.realpath(request.film)) / DELIVERY_FOLDER
        listing = read_listing(delivery / LISTING_NAME)
        notes = [
            NoteFile(each.platform, each.video.name, qc_line(each), each.cover) for each in files
        ]
        path = folder / NOTES_NAME
        write_new_text(path, UploadNotes(listing).render(folder.name, notes))
        return path

    @staticmethod
    def _drop_if_empty(folder: Path) -> None:
        # Only a folder this run made and left empty: a refusal before any file is written.
        try:
            folder.rmdir()
        except OSError:
            LOG.info("%s keeps the files already delivered", folder)
