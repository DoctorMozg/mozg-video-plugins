"""The canon an episode is checked against: the bible its brief names, indexed by story time, and
whether that bible changed since the episode opened."""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path

from dramakit.package import Brief, SeriesLink, StoryTime
from dramakit.series_canon import CanonIndex
from dramakit.series_loader import SeriesBibleError, bible_of
from dramakit.series_model import Bible
from dramakit.strict_json import MAX_JSON_BYTES, StrictJsonError, loads_strict
from dramakit.textfile import decode_utf8, read_capped

LOG = logging.getLogger(__name__)

_WHAT = "the series bible"


def moment_text(moment: StoryTime) -> str:
    """A story time as a reader is told it: `day 3`, or `day 3, order 2` within the day."""
    return f"day {moment.day}" if moment.order == 0 else f"day {moment.day}, order {moment.order}"


@dataclass(frozen=True)
class CanonFacts:
    """The bible of an episode's series as one run read it: its file, the sha256 of its bytes and
    its canon index."""

    link: SeriesLink
    path: Path
    sha256: str
    index: CanonIndex

    @property
    def bible(self) -> Bible:
        return self.index.bible

    @property
    def episode(self) -> int:
        return self.link.episode

    @property
    def start(self) -> StoryTime:
        """The moment the episode begins in story time; canon is read as of it."""
        return self.link.story_time.start

    @property
    def end(self) -> StoryTime:
        return self.link.story_time.end

    @property
    def changed(self) -> bool:
        """Whether the bible's bytes differ from those the episode opened with."""
        return self.sha256 != self.link.bible_sha

    def drift(self) -> str | None:
        """What a reader is told when the bible changed since the episode opened, or None."""
        if not self.changed:
            return None
        return (
            f"{_WHAT} {self.link.bible} changed since episode {self.episode} opened: its sha256 "
            f"is {self.sha256}, brief.series.bible_sha is {self.link.bible_sha}; canon is read "
            "as the bible stands now"
        )


def read_canon(package_file: Path, brief: Brief) -> CanonFacts | None:
    """The canon of the series the brief names, read from the bible beside the package file; None
    when the brief names no series. A bible that cannot be read, breaks its contract or belongs to
    another series is refused with its path.
    """
    link = brief.series
    if link is None:
        return None
    path = package_file.parent / link.bible
    sha256, bible = load_bible(path, f"brief.series.bible names ({link.bible})")
    if bible.series_id != link.series_id:
        raise SeriesBibleError(
            f"{_WHAT} {path} is the bible of {bible.series_id!r}, "
            f"but brief.series names the series {link.series_id!r}"
        )
    facts = CanonFacts(link, path, sha256, CanonIndex(bible))
    if facts.changed:
        LOG.warning("%s", facts.drift())
    LOG.info("read the canon of %s for episode %d from %s", link.series_id, link.episode, path)
    return facts


def load_bible(path: Path, named: str) -> tuple[str, Bible]:
    """The sha256 of a bible file's bytes and the bible it holds; `named` says what names the
    file, for the refusal of one that cannot be read."""
    try:
        data = read_capped(path, _WHAT, MAX_JSON_BYTES, StrictJsonError)
        document = loads_strict(decode_utf8(data, _WHAT, path, StrictJsonError))
    except (OSError, ValueError) as error:
        raise SeriesBibleError(f"{_WHAT} that {named} cannot be read: {error}") from error
    return hashlib.sha256(data).hexdigest(), bible_of(document, str(path))
