"""The input a call sent, its links put back into plan forms, so a take is judged on it whole."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from falkit.ledger_entry import Entry
from falkit.media_forms import FILE_PREFIX
from falkit.plan_input import REF_PREFIX, map_input, ref_key
from falkit.plan_status import StepStatus
from falkit.upload_records import FileOrigin, Records

LOG = logging.getLogger(__name__)

_LINK_STARTS = ("https://", "http://")
_FETCHED = ("fetched", "verified")


@dataclass(frozen=True)
class Restored:
    """The sent input in plan forms; `untraced` holds the links nothing in the records explains."""

    input: Mapping[str, object]
    untraced: tuple[str, ...]


class LinkTracer:
    """Finds what a link of a sent input stood for: a fetched output of a request, or an upload."""

    def __init__(
        self,
        steps: Sequence[StepStatus],
        entries: Sequence[Entry],
        journal_step: Callable[[str], str | None],
        uploads: Callable[[], Records | None],
    ) -> None:
        self._steps = steps
        self._entries = entries
        self._journal_step = journal_step
        self._read_uploads = uploads
        self._uploads: Records | None = None
        self._uploads_read = False

    def form_of(self, link: str) -> str | None:
        output = next((e for e in self._entries if any(o.url == link for o in e.urls)), None)
        if output is not None:
            request = self._request_of(output.tool_use_id)
            if request is not None:
                number = [each.url for each in output.urls].index(link) + 1
                return f"{REF_PREFIX}{ref_key(request, number)}"
            # A call older than the journal names no request, but its fetched file is the picture.
            fetched = _fetched_path(output)
            return None if fetched is None else f"{FILE_PREFIX}{fetched}"
        if not self._uploads_read:
            self._uploads, self._uploads_read = self._read_uploads(), True
        upload = None if self._uploads is None else self._uploads.for_url(link)
        if upload is not None and isinstance(upload.origin, FileOrigin):
            return f"{FILE_PREFIX}{upload.origin.path}"
        return None

    def _request_of(self, call: str) -> str | None:
        # A call that still matches its request knows it; a reworded one is known to the journal.
        for item in self._steps:
            if any(entry.tool_use_id == call for entry in item.entries):
                return item.step.id
        return self._journal_step(call)


def _fetched_path(entry: Entry) -> str | None:
    if entry.state not in _FETCHED:
        return None
    paths = [record.get("path") for record in entry.files]
    return next((path for path in paths if isinstance(path, str) and path.strip()), None)


def restored(sent_input: Mapping[str, object], tracer: LinkTracer) -> Restored:
    """The sent input with every link it can explain written as the `@ref:` or `@file:` it was."""
    untraced: list[str] = []

    def change(_path: str, text: str) -> str:
        if not text.startswith(_LINK_STARTS):
            return text
        form = tracer.form_of(text)
        if form is None:
            untraced.append(text)
            return text
        return form

    found = map_input(sent_input, change)
    if untraced:
        LOG.info("%d link(s) of a sent input are not in the ledger or the uploads", len(untraced))
    return Restored(found, tuple(untraced))
