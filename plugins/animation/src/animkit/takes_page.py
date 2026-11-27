"""The animation section of a film's review page: one attempt per exported take, its step the
shot's id, so the page counts an animated shot's take beside fal's."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from pathlib import Path

from animkit.errors import AnimError
from animkit.review_page_io import CONTRACT_VERSION, ReviewFolder
from animkit.takes import ENDPOINT, TakeRecord, numbered

LOG = logging.getLogger(__name__)

SECTION = "animation"


class TakesPage:
    def __init__(self, folder: ReviewFolder, writer: str) -> None:
        self._folder = folder
        self._writer = writer

    def section(self, takes: Sequence[TakeRecord], written_at: str) -> dict[str, object]:
        """The takes as the export numbers them; the newest take of a shot is the one chosen."""
        if not takes:
            raise AnimError("the review page needs at least one take to show")
        listed = numbered(takes)
        newest = {record.shot_id: attempt for record, attempt in listed}
        attempts = [self._attempt(record, n, newest[record.shot_id] == n) for record, n in listed]
        LOG.info("animation section: %d take(s) of %d shot(s)", len(attempts), len(newest))
        return {
            "contract_version": CONTRACT_VERSION,
            "section": SECTION,
            "written_at": written_at,
            "writer": self._writer,
            "needs": [],
            "attempts": attempts,
        }

    def write(self, takes: Sequence[TakeRecord], written_at: str) -> Path:
        return self._folder.write(SECTION, self.section(takes, written_at))

    def _attempt(self, record: TakeRecord, n: int, chosen: bool) -> dict[str, object]:
        return {
            "step": record.shot_id,
            "n": n,
            "kind": "video",
            "shot": record.shot_id,
            "state": "verified",
            "usd": 0,
            "file": self._folder.link(record.take.resolve()),
            "chosen": chosen,
            "endpoint": ENDPOINT,
        }
