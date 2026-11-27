"""SND-017, SND-018 and SHT-080: the cues, overlays and clips that name an item of the series
library, held to the library the brief's bible keeps."""

from __future__ import annotations

import logging
import os
from collections.abc import Iterator
from pathlib import PurePosixPath

from dramakit.findings import FixKind, Issue
from dramakit.package import AudioCue, Clip, Package, SeriesLink
from dramakit.package_terms import CueKind, Provision
from dramakit.series_terms import MusicRole
from dramakit.series_uses import LibraryUses, UnknownLibraryItem
from dramakit.subject import Subject, Unavailable
from dramakit.text import SHOWN_LIMIT, clipped
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)

_CAST = "Run dramakit series cast on the package to fill it from the library."


def library_cues(subject: Subject) -> list[Issue]:
    """SND-017: an audio cue or an overlay that names a library item names one the library holds,
    of the kind the place needs, and a cue plays the file of the item for no longer than it lasts.
    """
    package = subject.package
    uses = LibraryUses(subject.series.bible.library)
    named = [place for place, cue in enumerate(package.audio_cues) if cue.library_id is not None]
    overlays = [place for place, each in enumerate(package.overlays) if each.logo or each.template]
    if not named and not overlays:
        raise Unavailable("no cue or overlay names a library item")
    issues = [
        issue
        for place in named
        if (issue := _cue_issue(package, subject.series.link, uses, place)) is not None
    ]
    issues.extend(_overlay_issues(package, uses, overlays))
    LOG.debug("%s: %d library cue issues", package.package_id, len(issues))
    return issues


def _cue_issue(package: Package, link: SeriesLink, uses: LibraryUses, place: int) -> Issue | None:
    cue = package.audio_cues[place]
    path = f"audio_cues[{place}]"
    assert cue.library_id is not None
    try:
        item = uses.sound(cue.kind, cue.library_id)
    except UnknownLibraryItem as error:
        return _creative(f"{path}.library_id", f"The cue {_name(cue.id)} {error}.", cue.library_id)
    if cue.source is not Provision.LIBRARY or not _same_file(cue.file, link, item.file):
        return Issue(
            f"{path}.file",
            f"The cue {_name(cue.id)} names the library item {cue.library_id} but does not play "
            "its file.",
            f"{path} has source {cue.source and cue.source.value} and file {cue.file}",
            FixKind.CREATIVE,
            _CAST,
        )
    seconds = _seconds(package, cue)
    if seconds is None or seconds <= item.length_s + EPSILON:
        return None
    return _creative(
        f"{path}.range_s",
        f"The cue {_name(cue.id)} plays {seconds:g} s, and its library file {cue.library_id} "
        f"lasts {item.length_s:g} s, so the last {seconds - item.length_s:g} s are silent.",
        f"{path} spans {seconds:g} s; the file lasts {item.length_s:g} s",
        "Shorten the cue to the file, or make a longer file and record it in the library.",
    )


def _seconds(package: Package, cue: AudioCue) -> float | None:
    """How long the cue plays: its range, else the shot it sits on; None for a bed under scenes."""
    if cue.range_s is not None:
        return cue.range_s.end_s - cue.range_s.start_s
    shot = None if cue.shot_id is None else package.shot(cue.shot_id)
    return None if shot is None else float(shot.planned_s)


def _overlay_issues(package: Package, uses: LibraryUses, places: list[int]) -> Iterator[Issue]:
    for place in places:
        overlay = package.overlays[place]
        try:
            if overlay.logo is not None and overlay.logo.library_id is not None:
                uses.logo(overlay.logo.library_id)
            if overlay.template is not None:
                uses.template(overlay.template.library_id, overlay.template.fields)
        except UnknownLibraryItem as error:
            yield _creative(
                f"overlays[{place}]",
                f"The overlay {_name(overlay.id)} {error}.",
                overlay.id,
            )


def library_theme(subject: Subject) -> list[Issue]:
    """SND-018: a series whose library holds a theme plays it when its tune returns; a music cue
    made from a request is a new tune, so the first one is named while no cue plays the theme."""
    package = subject.package
    library = subject.series.bible.library
    themes = {each.id for each in library.music if each.role is MusicRole.THEME}
    if not themes:
        raise Unavailable("the library holds no theme")
    music = [
        (place, cue)
        for place, cue in enumerate(package.audio_cues)
        if cue.kind is CueKind.MUSIC and cue.bed is None
    ]
    if any(cue.library_id in themes for _, cue in music):
        return []
    made = [
        (p, c) for p, c in music if c.library_id is None and c.source in (None, Provision.GENERATE)
    ]
    if not made:
        return []
    place, cue = made[0]
    LOG.debug("%s: %d music cues made while the library has a theme", package.package_id, len(made))
    return [
        Issue(
            f"audio_cues[{place}]",
            f"The cue {_name(cue.id)} makes new music, and the library already holds the theme "
            f"{', '.join(sorted(themes))}; no cue of the episode plays it.",
            f"audio_cues[{place}] has source {cue.source and cue.source.value}; the library "
            f"holds {', '.join(sorted(themes))}",
            FixKind.CREATIVE,
            "Play the library theme where the tune returns (library_id), or keep this cue only "
            "if the episode needs music the theme does not give.",
        )
    ]


def library_footage(subject: Subject) -> list[Issue]:
    """SHT-080: a clip that names library footage is that footage: its file, length, rate and
    sound are those of the item."""
    package = subject.package
    named = [(place, clip) for place, clip in enumerate(package.footage) if clip.library_id]
    if not named:
        raise Unavailable("no clip names library footage")
    uses = LibraryUses(subject.series.bible.library)
    link = subject.series.link
    issues = [
        issue
        for place, clip in named
        if (issue := _clip_issue(uses, link, place, clip)) is not None
    ]
    LOG.debug("%s: %d library footage issues", package.package_id, len(issues))
    return issues


def _clip_issue(uses: LibraryUses, link: SeriesLink, place: int, clip: Clip) -> Issue | None:
    path = f"footage[{place}]"
    assert clip.library_id is not None
    try:
        item = uses.footage(clip.library_id)
    except UnknownLibraryItem as error:
        return _creative(
            f"{path}.library_id", f"The clip {_name(clip.id)} {error}.", clip.library_id
        )
    differs = [
        what
        for what, same in (
            ("file", _same_file(clip.file, link, item.file)),
            ("duration_s", abs(clip.duration_s - item.length_s) <= EPSILON),
            ("fps", clip.fps is None or abs(clip.fps - item.fps) <= EPSILON),
            ("has_audio", clip.has_audio is None or clip.has_audio == item.has_audio),
            ("graded", bool(clip.graded) == item.graded),
        )
        if not same
    ]
    if not differs:
        return None
    return Issue(
        f"{path}.{differs[0]}",
        f"The clip {_name(clip.id)} is the library footage {clip.library_id}, and its "
        f"{', '.join(differs)} differ from the item's.",
        f"{path} differs from the library item in {', '.join(differs)}",
        FixKind.CREATIVE,
        _CAST,
    )


def _same_file(file: str | None, link: SeriesLink, item_file: str) -> bool:
    """Whether a package file is the item's, the bible lying where the brief says."""
    if file is None:
        return False
    kept = os.path.normpath(PurePosixPath(link.bible).parent / item_file)
    return os.path.normpath(file) == kept


def _creative(path: str, message: str, quote: str, fix: str | None = None) -> Issue:
    return Issue(
        path,
        message,
        f"{path} names {quote}" if fix is None else quote,
        FixKind.CREATIVE,
        fix
        or "Name an item the library holds, of the kind the place needs, or add it with "
        "dramakit series library add.",
    )


def _name(identifier: str) -> str:
    return clipped(identifier, SHOWN_LIMIT)
