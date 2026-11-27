"""Which recorded upload stands for a local form of a plan, found by the bytes it was made of."""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from falkit.config import MAX_DOWNLOAD_BYTES, UPLOAD_MAX_BYTES
from falkit.ledger_entry import Entry
from falkit.media_files import file_problem, sha256_of
from falkit.media_forms import FileForm, FrameForm, MediaForm, PartForm, SliceForm, TailForm
from falkit.moments import ledger_time
from falkit.plan_input import media_in
from falkit.plan_model import Plan
from falkit.text import clipped, quoted
from falkit.upload_records import Records, UploadRecordsFactory
from falkit.validate import is_number, is_sha256

LOG = logging.getLogger(__name__)


NO_FOLDER = (
    "its path is relative, and this plan was not read from a file, "
    "so there is no folder to count it from"
)
_FORM_CHARS = 80


@dataclass(frozen=True)
class FetchedSource:
    """The fetched file of an earlier request: where it lies, and the hash of its bytes."""

    sha256: str
    path: str


class MediaResolver(Protocol):
    """What a plan needs to turn its local forms into addresses; none where nothing was uploaded."""

    def urls_of(self, form: MediaForm, sources: Mapping[str, FetchedSource]) -> tuple[str, ...]: ...


def fetched_source(entry: Entry) -> FetchedSource | None:
    """The first fetched file of a call that names its path and its hash; None where none does."""
    for file in entry.files:
        path, digest = file.get("path"), file.get("sha256")
        if isinstance(path, str) and path.strip() and is_sha256(digest):
            return FetchedSource(digest, path)
    return None


def local_path(form: FileForm | SliceForm, folder: Path | None) -> Path | None:
    """Where a file or slice form points; a relative path counts from the plan file's folder."""
    if not isinstance(form, FileForm | SliceForm):
        raise ValueError(f"form must be a FileForm or a SliceForm, got {quoted(form)}")
    path = Path(form.path)
    if path.is_absolute():
        return Path(os.path.normpath(path))
    if folder is None:
        return None
    return Path(os.path.normpath(folder / path))


class MediaLinks:
    """Finds the upload for each local form of one plan, in the records read at the start."""

    def __init__(self, records: Records, folder: Path | None) -> None:
        if not isinstance(records, Records):
            raise ValueError(f"records must be Records, got {quoted(records)}")
        if folder is not None and not isinstance(folder, Path):
            raise ValueError(f"folder must be a Path or None, got {quoted(folder)}")
        self._records = records
        self._folder = folder
        # The plan names one file in several requests, and a hash of 90 MB is not free.
        self._hashes: dict[tuple[Path, int], str | None] = {}

    @property
    def intact(self) -> bool:
        """False when a line of the records could not be read, so an upload may go unseen."""
        return self._records.intact

    def url_of(self, form: MediaForm, sources: Mapping[str, FetchedSource]) -> str | None:
        """The newest address the bytes of the form went up under; None where nothing was."""
        return next(iter(self.urls_of(form, sources)), None)

    def urls_of(self, form: MediaForm, sources: Mapping[str, FetchedSource]) -> tuple[str, ...]:
        """Every address the bytes of the form went up under, the newest first; none if unsent."""
        if isinstance(form, TailForm):
            source = sources.get(form.source)
            found = (
                () if source is None else self._records.every_for_tail(source.sha256, form.seconds)
            )
        elif isinstance(form, FrameForm):
            source = sources.get(form.source)
            found = (
                () if source is None else self._records.every_for_frame(source.sha256, form.seconds)
            )
        elif isinstance(form, PartForm):
            source = sources.get(form.source)
            found = (
                ()
                if source is None
                else self._records.every_for_part(source.sha256, form.start, form.end)
            )
        elif isinstance(form, SliceForm):
            # Only the cut goes up, so the song itself may be larger than an upload.
            digest = self._hash_of(local_path(form, self._folder), MAX_DOWNLOAD_BYTES)
            found = (
                ()
                if digest is None
                else self._records.every_for_slice(digest, form.start, form.end)
            )
        else:
            digest = self._hash_of(local_path(form, self._folder), UPLOAD_MAX_BYTES)
            found = () if digest is None else self._records.every_for_file(digest)
        return tuple(dict.fromkeys(record.url for record in found))

    def _hash_of(self, path: Path | None, limit: int) -> str | None:
        if path is None:
            return None
        if (path, limit) not in self._hashes:
            self._hashes[path, limit] = self._read_hash(path, limit)
        return self._hashes[path, limit]

    @staticmethod
    def _read_hash(path: Path, limit: int) -> str | None:
        try:
            # A pipe would block the read for good, and a file fal refuses has no upload to find.
            problem = file_problem(path.stat(), limit)
            if problem is not None:
                LOG.debug("%s %s, so no upload of it can exist", path, problem)
                return None
            return sha256_of(path)[0]
        except OSError as error:
            LOG.warning("cannot read %s, so an upload of it cannot be found: %s", path, error)
            return None


def links_for(plan: Plan, records: UploadRecordsFactory) -> MediaLinks | None:
    """The links of a plan that names local media; None for one that does not, records unread."""
    if not isinstance(plan, Plan):
        raise ValueError(f"plan must be a Plan, got {quoted(plan)}")
    if not any(media_in(step.input) for step in plan.steps):
        return None
    LOG.debug("plan %s names local media, so the upload records are read", plan.plan_id)
    return MediaLinks(records().read(), plan.folder)


def upload_age(seconds: float) -> str:
    """How long ago an upload went up, in its two largest units."""
    if not is_number(seconds):
        raise ValueError(f"seconds must be a number, got {quoted(seconds)}")
    minutes = max(int(seconds // 60), 0)
    days, hours, rest = minutes // 1440, minutes // 60 % 24, minutes % 60
    if days:
        return f"{days} d {hours} h"
    if hours:
        return f"{hours} h {rest} min"
    return f"{rest} min" if rest else "under a minute"


def uploaded_text(uploaded_at: float, age_s: float) -> str:
    """When an upload went up and how long ago, as `media prepare` and `plan next` say it."""
    return f"uploaded {ledger_time(uploaded_at)} ({upload_age(age_s)} ago)"


def reuse_notice(step_id: str, media: Mapping[str, str], records: Records, now: float) -> str:
    """A note for stderr on each local form a request sends as an upload made earlier."""
    lines = []
    for form, url in media.items():
        record = records.for_url(url)
        if record is None or record.uploaded_at is None:
            continue
        when = uploaded_text(record.uploaded_at, now - record.uploaded_at)
        shown = clipped(form, _FORM_CHARS)
        lines.append(f"falkit: note: {step_id} sends {shown} as its earlier upload, {when}\n")
    return "".join(lines)
