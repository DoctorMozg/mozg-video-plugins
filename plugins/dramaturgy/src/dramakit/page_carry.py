"""The states an episode of a series starts in, or that ended with their episode: what the review
page tells of the canon the episode begins from."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from pathlib import Path

from dramakit.package import Package
from dramakit.series_canon import CanonIndex
from dramakit.series_model import SeriesCharacter, SeriesPlace, SeriesProp
from dramakit.series_subject import load_bible

LOG = logging.getLogger(__name__)


def carried_states(package: Package, package_dir: Path) -> list[dict[str, object]]:
    """Each state an earlier episode started that holds as this episode begins (carried), and each
    that ended before it (reverted). Empty for a film of no series, and when the bible the brief
    names is not beside the package.
    """
    link = package.brief.series
    if link is None:
        return []
    path = package_dir / link.bible
    if not path.is_file():
        LOG.warning("the bible %s is not there, so no state is told as carried", path)
        return []
    _, bible = load_bible(path, f"brief.series.bible names ({link.bible})")
    index, start = CanonIndex(bible), link.story_time.start
    found: list[dict[str, object]] = []
    everyone: Sequence[SeriesCharacter | SeriesPlace | SeriesProp] = (
        *bible.cast,
        *bible.places,
        *bible.props,
    )
    for subject in everyone:
        current = index.state_of(subject.id, start)
        for state in subject.states:
            if state.episode is None or state.episode >= link.episode:
                continue
            if current is not None and current.id == state.id:
                status = "carried"
            elif state.until is not None and state.until <= start:
                status = "reverted"
            else:
                continue
            found.append(
                {
                    "subject": subject.id,
                    "state": state.id,
                    "status": status,
                    "episode": state.episode,
                }
            )
    return found
