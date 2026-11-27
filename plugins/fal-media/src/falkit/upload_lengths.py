"""The lengths of the videos that went up through falkit, found in the upload records by address."""

from __future__ import annotations

import logging

from falkit.errors import FalError
from falkit.estimate_core import ReferenceLengths
from falkit.plan_media import MediaChecker
from falkit.plan_model import Plan
from falkit.upload_records import Records, UploadRecordsFactory

LOG = logging.getLogger(__name__)


class UploadedLengths:
    """What the price rules know of a reference video: the seconds ffprobe measured at upload."""

    def __init__(self, records: UploadRecordsFactory) -> None:
        # The file is opened by the first address that could be in it, and read once.
        self._open = records
        self._rows: Records | None = None

    def seconds_of(self, url: str) -> float | None:
        """None for an address that was not recorded; no length is believed from a damaged file."""
        # A form such as @tail:clip:3 is no address and never was recorded.
        if not url.startswith("https://"):
            return None
        found = self._records().for_url(url)
        return None if found is None else found.duration_s

    def _records(self) -> Records:
        if self._rows is None:
            self._rows = self._read()
        return self._rows

    def _read(self) -> Records:
        """The rows of the file; none at all when it cannot be trusted, so every video counts."""
        try:
            rows = self._open().read()
        except FalError as error:
            LOG.warning(
                "the upload records cannot be read, so every video counts at the limit: %s", error
            )
            return Records()
        if not rows.intact:
            LOG.warning("the upload records are damaged, so every video counts at the limit")
            return Records()
        return rows


class PlanFileLengths:
    """Adds to known lengths the seconds ffprobe reads from the local file a `@file:` text names."""

    def __init__(self, plan: Plan, media: MediaChecker, inner: ReferenceLengths) -> None:
        self._plan = plan
        self._media = media
        self._inner = inner

    def seconds_of(self, url: str) -> float | None:
        if url.startswith("@file:"):
            return self._media.local_seconds(self._plan, url)
        return self._inner.seconds_of(url)
