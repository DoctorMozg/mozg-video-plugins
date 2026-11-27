"""Where the package of an episode lies, and whether the bible it opened with is still the bible."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from dramakit.series_model import Bible, Episode
from dramakit.series_terms import EpisodeStatus
from dramakit.strict_json import StrictJsonError, read_json_file

# Where the package of an episode lies in its film folder.
PACKAGE_FILE: Final = Path("drama") / "package.json"


@dataclass(frozen=True)
class StaleEpisode:
    """An open episode whose package names the bible as it stood when the episode opened."""

    number: int
    package: Path
    recorded_sha: str


@dataclass(frozen=True)
class UnreadableEpisode:
    """An open episode whose package cannot be read, so whether it is stale is unknown."""

    number: int
    reason: str


@dataclass(frozen=True)
class EpisodeShas:
    stale: list[StaleEpisode]
    unreadable: list[UnreadableEpisode]


def package_file(bible_path: Path, episode: Episode) -> Path | None:
    """The package of an open or released episode, None while the episode has none to read."""
    if episode.package is not None:
        found = bible_path.parent / episode.package.file
    elif episode.folder is not None:
        found = bible_path.parent / episode.folder / PACKAGE_FILE
    else:
        return None
    return found if found.is_file() else None


def bible_sha(bible_path: Path) -> str:
    return hashlib.sha256(bible_path.read_bytes()).hexdigest()


def recorded_sha(package: Path) -> str | None:
    """The `brief.series.bible_sha` a package records, None when it records none."""
    document = read_json_file(package, "the package")
    brief = document.get("brief") if isinstance(document, dict) else None
    series = brief.get("series") if isinstance(brief, dict) else None
    sha = series.get("bible_sha") if isinstance(series, dict) else None
    return sha if isinstance(sha, str) else None


def stale_episodes(bible_path: Path, bible: Bible) -> EpisodeShas:
    """Open episodes recording an older bible sha, and those whose package is unreadable."""
    current = bible_sha(bible_path)
    found = EpisodeShas([], [])
    for episode in sorted(bible.episodes, key=lambda each: each.number):
        if episode.status is not EpisodeStatus.OPEN:
            continue
        package = package_file(bible_path, episode)
        if package is None:
            continue
        try:
            recorded = recorded_sha(package)
        except StrictJsonError as error:
            found.unreadable.append(UnreadableEpisode(episode.number, str(error)))
            continue
        if recorded is not None and recorded != current:
            found.stale.append(StaleEpisode(episode.number, package, recorded))
    return found
