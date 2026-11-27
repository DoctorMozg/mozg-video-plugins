"""What a request still needs before its local forms can go up, and the files made for it."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from falkit.errors import FalError
from falkit.inputs_values import shown
from falkit.media_cut import PreparedMedia
from falkit.media_forms import FrameForm, MediaForm, PartForm, SliceForm, TailForm
from falkit.media_links import NO_FOLDER, FetchedSource, local_path
from falkit.plan_input import media_in
from falkit.plan_status import PlanStatus
from falkit.text import quoted
from falkit.upload_records import Records, UploadRecords

LOG = logging.getLogger(__name__)


class MediaMaker(Protocol):
    """What makes the files that go up; `MediaCutter` does it with ffmpeg."""

    def cut_tail(self, source: FetchedSource, request: str, seconds: float) -> PreparedMedia: ...

    def cut_frame(self, source: FetchedSource, request: str, seconds: float) -> PreparedMedia: ...

    def cut_slice(self, path: Path, start: float, end: float) -> PreparedMedia: ...

    def cut_part(
        self, source: FetchedSource, request: str, start: float, end: float
    ) -> PreparedMedia: ...

    def clean_copy(self, path: Path) -> PreparedMedia: ...


@dataclass(frozen=True)
class FormUse:
    """A local form in the input of a request: where it stands, and the text as written."""

    request: str
    place: str
    text: str


@dataclass(frozen=True)
class PendingUpload:
    """A file that has to go up, and every form of the request that it stands for."""

    media: PreparedMedia
    uses: tuple[FormUse, ...]


@dataclass(frozen=True)
class RecordedUse:
    """A form whose upload is already recorded, the address it is sent as, and its age."""

    use: FormUse
    url: str
    # When the upload went up and how long before this run; None where no row gives the address.
    uploaded_at: float | None = None
    age_s: float | None = None


@dataclass(frozen=True)
class Preparation:
    """What a run made ready for one request, what was already up, and what could not be done."""

    request: str
    pending: tuple[PendingUpload, ...] = ()
    recorded: tuple[RecordedUse, ...] = ()
    problems: tuple[str, ...] = ()


class MediaPreparer:
    """Makes the files for the forms of one request that have no upload yet."""

    def __init__(self, maker: MediaMaker, records: UploadRecords) -> None:
        if not isinstance(records, UploadRecords):
            raise ValueError(f"records must be UploadRecords, got {quoted(records)}")
        self._maker = maker
        self._records = records

    def prepare(self, status: PlanStatus, request: str) -> Preparation:
        """A form with a recorded upload is left alone, whatever the file is now."""
        if not isinstance(status, PlanStatus):
            raise ValueError(f"status must be a PlanStatus, got {quoted(status)}")
        item = status.status_of(request)
        if item is None:
            raise ValueError(f"the plan has no request {quoted(request)}")
        recorded: list[RecordedUse] = []
        problems: list[str] = []
        files: dict[str, tuple[PreparedMedia, list[FormUse]]] = {}
        made: dict[str, PreparedMedia | str] = {}
        known: Records | None = None
        for use in media_in(item.step.input):
            here = FormUse(request, use.path, use.text)
            if use.form is None:
                # The grammar's fault is worded as a sentence of its own, as the media check has it.
                problems.append(f"{request}: {use.path} {use.problem or 'is no local form'}")
                continue
            url = item.media.get(use.text)
            if url is not None:
                known = self._records.read() if known is None else known
                recorded.append(self._recorded(here, url, known))
                continue
            # The same form in two places is made once, and fails once.
            if use.text not in made:
                made[use.text] = self._make(status, use.form)
            outcome = made[use.text]
            if isinstance(outcome, str):
                problems.append(f"{request}: {use.path} holds {shown(use.text)}, but {outcome}")
            else:
                # Two forms that come out as the same bytes are one upload.
                files.setdefault(outcome.record.sha256, (outcome, []))[1].append(here)
        pending = tuple(PendingUpload(media, tuple(uses)) for media, uses in files.values())
        LOG.info(
            "request %s: %d file(s) to upload, %d form(s) already up, %d problem(s)",
            request,
            len(pending),
            len(recorded),
            len(problems),
        )
        return Preparation(request, pending, tuple(recorded), tuple(problems))

    def _recorded(self, use: FormUse, url: str, known: Records) -> RecordedUse:
        record = known.for_url(url)
        if record is None or record.uploaded_at is None:
            return RecordedUse(use, url)
        age = self._records.now() - record.uploaded_at
        LOG.info("%s reuses the upload %s, %.0f s old", use.text, url, age)
        return RecordedUse(use, url, record.uploaded_at, age)

    def _make(self, status: PlanStatus, form: MediaForm) -> PreparedMedia | str:
        """The file for a form, with its row noted; the text of what stopped it otherwise."""
        try:
            made = self._cut(status, form)
            if isinstance(made, PreparedMedia):
                self._records.add_prepared(made.record)
        except FalError as error:
            LOG.warning("%s could not be made ready: %s", form.text, error)
            return str(error)
        return made

    def _cut(self, status: PlanStatus, form: MediaForm) -> PreparedMedia | str:
        if isinstance(form, TailForm | PartForm | FrameForm):
            return self._cut_fetched(status, form)
        path = local_path(form, status.plan.folder)
        if path is None:
            return NO_FOLDER
        if isinstance(form, SliceForm):
            return self._maker.cut_slice(path, form.start, form.end)
        return self._maker.clean_copy(path)

    def _cut_fetched(
        self, status: PlanStatus, form: TailForm | PartForm | FrameForm
    ) -> PreparedMedia | str:
        """A tail, a part or a frame is cut from the fetched file of the request it names."""
        source = status.sources.get(form.source)
        if source is None:
            return f"request {form.source} has no fetched file yet: run falkit fetch for it"
        if isinstance(form, TailForm):
            return self._maker.cut_tail(source, form.source, form.seconds)
        if isinstance(form, FrameForm):
            return self._maker.cut_frame(source, form.source, form.seconds)
        return self._maker.cut_part(source, form.source, form.start, form.end)
