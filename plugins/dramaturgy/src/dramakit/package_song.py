"""PKG-012: a music video records its song, and the sections of the song fit inside it; the
user's lyric file, read only from the film folder and only while it still matches its hash; and
the vocal stem, used only while it still matches its hash.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Iterator
from pathlib import Path

from dramakit.budget_common import num, seconds
from dramakit.errors import DramaError
from dramakit.findings import FixKind, Issue
from dramakit.footage_files import Unhashable, digest_of
from dramakit.package import Brief, LyricsFile, Song, VocalStem
from dramakit.subject import Subject
from dramakit.text import shown
from dramakit.textfile import decode_utf8, read_capped
from dramakit.tolerance import EPSILON, same_second

LOG = logging.getLogger(__name__)

# The words of a song are a page of text; a file far larger is not the one the brief means.
MAX_LYRICS_BYTES = 1_000_000
LYRICS_PATH = "brief.song.lyrics_file"
VOCAL_STEM_PATH = "brief.song.vocal_stem"


def song_sections(subject: Subject) -> list[Issue]:
    """The song is there, and its sections start at 0, each later than the one before, and
    before the end of the song. A song whose sections are not given yet has none to fit.
    """
    song = subject.brief.song
    if song is None:
        LOG.debug("%s: a music video without a song", subject.package.package_id)
        return [_no_song()]
    issues = list(_section_faults(song))
    LOG.debug("%s: %d faults in the sections of the song", subject.package.package_id, len(issues))
    return issues


def _no_song() -> Issue:
    return Issue(
        "brief.song",
        "The brief is for a music video and records no song.",
        "brief.song is not set, and a music video follows the song that the user supplies",
        FixKind.CREATIVE,
        "Record the song in brief.song: its file and its length, with its sections once the "
        "user gives them.",
    )


def _section_faults(song: Song) -> Iterator[Issue]:
    for position, section in enumerate(song.sections):
        path = f"brief.song.sections[{position}].start_s"
        name, start = shown(section.name), section.start_s
        if position == 0 and not same_second(start, 0):
            yield Issue(
                path,
                f"The first section {name} starts at {seconds(start)}, not at the start of "
                "the song.",
                f"{path} is {num(start)}, and the first section of a song starts at 0",
                FixKind.CREATIVE,
                "Start the first section at 0, or add an opening section that starts there.",
            )
        before = song.sections[position - 1] if position else None
        if before is not None and start <= before.start_s + EPSILON:
            yield Issue(
                path,
                f"Section {name} starts at {seconds(start)}, which is not after "
                f"{shown(before.name)} at {seconds(before.start_s)}.",
                f"{path} is {num(start)}, and brief.song.sections[{position - 1}].start_s is "
                f"{num(before.start_s)}",
                FixKind.CREATIVE,
                "List the sections in the order the song plays them, each starting later than "
                "the one before.",
            )
        if start >= song.length_s - EPSILON:
            yield Issue(
                path,
                f"Section {name} starts at {seconds(start)}, which is not inside the "
                f"{seconds(song.length_s)} of the song.",
                f"{path} is {num(start)}, and brief.song.length_s is {num(song.length_s)}",
                FixKind.CREATIVE,
                "Start the section before the end of the song, or correct the length of the song.",
            )


def lyrics_path(package_file: Path, brief: Brief) -> Path:
    """Where the lyric file of the song lies, its name counted from the folder of the package
    file. One outside the film folder (`brief.film_folder`, else the folder of the package file)
    is refused, so the words never come from elsewhere on the disk.
    """
    recorded = _recorded_lyrics(brief)
    folder = package_file.parent
    film = (folder / brief.film_folder if brief.film_folder else folder).resolve()
    where = (folder / recorded.file).resolve()
    if not where.is_relative_to(film):
        raise DramaError(
            f"{LYRICS_PATH}.file {recorded.file!r} lies at {where}, outside the film folder "
            f"{film}: put the lyric file inside the film folder and record it again"
        )
    return where


def read_lyrics(package_file: Path, brief: Brief) -> str:
    """The text of the lyric file, refused once its bytes no longer match the recorded hash:
    the words a judge reads are the ones the user handed over.
    """
    recorded = _recorded_lyrics(brief)
    path = lyrics_path(package_file, brief)
    data = read_capped(path, "the lyric file", MAX_LYRICS_BYTES, DramaError)
    found = hashlib.sha256(data).hexdigest()
    if found != recorded.sha256:
        raise DramaError(
            f"the lyric file {path} has changed since {LYRICS_PATH}.sha256 recorded it: its bytes "
            f"hash to {found}, and the brief records {recorded.sha256}; record the file again, or "
            "bring back the one recorded"
        )
    LOG.info("read the lyric file %s (%d bytes, hash matches)", path, len(data))
    return decode_utf8(data, "the lyric file", path, DramaError)


def check_vocal_stem(path: Path, stem: VocalStem) -> None:
    """Refuses a vocal stem whose file is gone or whose bytes no longer match the recorded hash:
    the voice a take is made against, and the hash a manifest passes on, are the user's.
    """
    where = path.resolve()
    try:
        found = digest_of(where)
    except Unhashable as error:
        raise DramaError(
            f"the vocal stem {VOCAL_STEM_PATH}.file {stem.file!r} {error}: put the file back, or "
            "record the stem again"
        ) from error
    if found != stem.sha256:
        raise DramaError(
            f"the vocal stem {where} has changed since {VOCAL_STEM_PATH}.sha256 recorded it: its "
            f"bytes hash to {found}, and the brief records {stem.sha256}; record the file again, "
            "or bring back the one recorded"
        )
    LOG.info("the vocal stem %s matches its recorded hash", where)


def _recorded_lyrics(brief: Brief) -> LyricsFile:
    recorded = None if brief.song is None else brief.song.lyrics_file
    if recorded is None:
        raise DramaError(f"the brief records no lyric file ({LYRICS_PATH})")
    return recorded
