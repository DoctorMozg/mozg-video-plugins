"""The user's lyric file as a judge reads it: an LRC file line by line at its second of the song,
with the section and the shots on screen there; a plain text file numbered and marked untimed.

The words stay in the round folder: a finding names a sung line by its section and its second.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, NamedTuple

from dramakit.export_text import seconds_of
from dramakit.package import Package, Song
from dramakit.package_song import LYRICS_PATH, read_lyrics
from dramakit.shot_list import in_play_order
from dramakit.text import shown
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)

LYRICS_FILE: Final = "lyrics.txt"
# `[mm:ss]`, `[mm:ss.xx]` or `[mm:ss:xx]`; one line of LRC may carry several before its words.
_TIME_TAG = re.compile(r"\[(\d+):(\d{1,2}(?:[.:]\d{1,3})?)\]")
# The ID tags of LRC; a bracket such as `[Chorus]` in a plain lyric sheet is none of them.
_ID_TAG = re.compile(r"\[(?:ar|al|ti|au|by|length|offset|re|tool|ve|#):[^\]]*\]$", re.IGNORECASE)
_OFFSET_TAG = re.compile(r"\[offset:", re.IGNORECASE)
# The word times of enhanced LRC, `<mm:ss.xx>` inside a line.
_WORD_TAG = re.compile(r"<\d+:\d{1,2}(?:[.:]\d{1,3})?>")


class _Sung(NamedTuple):
    second: float
    words: str


@dataclass(frozen=True)
class LyricsView:
    """The lyric file as the judge reads it, how many lines it shows and whether it is timed."""

    text: str
    lines: int
    timed: bool


@dataclass(frozen=True)
class _Parsed:
    sung: list[_Sung]
    # The lines with no time tag and no ID tag, with their number in the file.
    loose: list[tuple[int, str]]
    offsets: list[str]


def lyrics_view(package: Package, package_file: Path) -> LyricsView | None:
    """The lyric file placed against the shots, or None when the song records none. A file whose
    bytes no longer match the recorded hash is refused, as `read_lyrics` refuses it.
    """
    song = package.brief.song
    if song is None or song.lyrics_file is None:
        LOG.debug("%s: the song records no lyric file", package.package_id)
        return None
    parsed = _parse(read_lyrics(package_file, package.brief))
    if not parsed.sung:
        LOG.info("the lyric file of %s has no time tag, so it is shown untimed", package.package_id)
        return LyricsView(_untimed_text(parsed.loose), len(parsed.loose), timed=False)
    ordered = sorted(parsed.sung, key=lambda each: each.second)
    lines = [_placed(package, song, each) for each in ordered]
    text = "".join(f"{line}\n" for line in (*_timed_head(parsed, len(lines)), *lines))
    return LyricsView(text, len(lines), timed=True)


def _parse(text: str) -> _Parsed:
    parsed = _Parsed([], [], [])
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        times, rest = _times(line)
        if times:
            words = " ".join(_WORD_TAG.sub("", rest).split())
            parsed.sung.extend(_Sung(second, words) for second in times)
        elif _ID_TAG.match(line):
            if _OFFSET_TAG.match(line):
                parsed.offsets.append(line)
        elif line:
            parsed.loose.append((number, line))
    return parsed


def _times(line: str) -> tuple[list[float], str]:
    """The seconds of the time tags that open the line, and the text after them."""
    times = []
    while (tag := _TIME_TAG.match(line)) is not None:
        times.append(int(tag.group(1)) * 60 + float(tag.group(2).replace(":", ".")))
        line = line[tag.end() :]
    return times, line


def _untimed_text(loose: Sequence[tuple[int, str]]) -> str:
    head = (
        f"lyric file: {LYRICS_PATH}, its hash matching; untimed: no line carries a time tag, so "
        f"none is placed against the song or a shot; {len(loose)} lines, numbered as in the file"
    )
    return "".join(f"{line}\n" for line in (head, *(f"{n:4d}  {words}" for n, words in loose)))


def _timed_head(parsed: _Parsed, count: int) -> Iterator[str]:
    yield (
        f"lyric file: {LYRICS_PATH}, its hash matching; timed (LRC): {count} sung lines, each at "
        "its second of the song with its section and the shots on screen there"
    )
    for tag in parsed.offsets:
        yield f"offset tag {tag} is not applied: each second is the one its line is written with"
    for number, words in parsed.loose:
        yield f"no time tag, file line {number}: {words}"


def _placed(package: Package, song: Song, sung: _Sung) -> str:
    second = sung.second
    section = _section_at(song, second)
    where = f" in {section}" if section else ""
    words = sung.words or "(no words)"
    return f"at {seconds_of(second)} s{where}, {_on_screen(package, second)}: {words}"


def _section_at(song: Song, second: float) -> str | None:
    started = [
        (place, each)
        for place, each in enumerate(song.sections)
        if each.start_s <= second + EPSILON
    ]
    if not started:
        return None
    place, section = started[-1]
    return f"section {place} {shown(section.name)}"


def _on_screen(package: Package, second: float) -> str:
    timeline = package.timeline
    if second >= timeline.runtime_s - EPSILON:
        return "after the cut ends"
    playing = [
        listed.shot
        for listed in in_play_order(package)
        if timeline.placement_fault(listed.shot) is None
        and timeline.start_of(listed.shot) <= second + EPSILON
        and second < timeline.end_of(listed.shot) - EPSILON
    ]
    main = [shot.id for shot in playing if not shot.is_insert]
    inserts = [shot.id for shot in playing if shot.is_insert]
    word = "insert" if len(inserts) == 1 else "inserts"
    over = f" under the {word} {', '.join(inserts)}" if inserts else ""
    return f"on {', '.join(main)}{over}"
