"""The files a judge reads: the package without its tail, the numbered script, the sound facts,
the shots in play order, every other value under its path, the beats on the timeline, the
user's lyric file placed against the shots when the song records one, and the canon sheet of an
episode of a series.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from dramakit.atomic_write import write_text_atomically
from dramakit.package import Package
from dramakit.package_artifact import Artifact
from dramakit.review_audio import audio_text
from dramakit.review_files import make_folder, write_json_file
from dramakit.review_shots import judged_package, shots_text
from dramakit.review_text import leaf_lines
from dramakit.review_timeline import timeline_text
from dramakit.series_sheet import CANON_SHEET_FILE, canon_sheet
from dramakit.series_subject import CanonFacts
from dramakit.text import counted
from dramakit.view_lyrics import LYRICS_FILE, LyricsView, lyrics_view

LOG = logging.getLogger(__name__)

VIEW_FILE = "view.json"
SCRIPT_FILE = "script.txt"
AUDIO_FILE = "audio.txt"
SHOTS_FILE = "shots.txt"
PARTS_FILE = "parts.txt"
TIMELINE_FILE = "timeline.txt"


@dataclass(frozen=True)
class ViewReport:
    """What `write_view` wrote, for the lines the command prints."""

    folder: Path
    package_keys: int
    script_lines: int
    audio_lines: int
    shot_records: int = 0
    part_lines: int = 0
    timeline_lines: int = 0
    act: int | None = None
    lyrics: LyricsView | None = None
    canon_questions: int | None = None

    def text(self) -> str:
        keys = counted(self.package_keys, "package key")
        lines = counted(self.script_lines, "script line")
        sound = counted(self.audio_lines, "line")
        shots = counted(self.shot_records, "shot")
        which = "in play order" if self.act is None else f"of act {self.act} and its neighbours"
        parts = counted(self.part_lines, "line")
        timeline = counted(self.timeline_lines, "line")
        return (
            f"view: {keys} and {lines} in {self.folder}\n"
            f"audio: {sound} for the sound judges in {self.folder / AUDIO_FILE}\n"
            f"shots: {shots} {which} for the shot judges in {self.folder / SHOTS_FILE}\n"
            f"parts: {parts}, every value but the shots, in {self.folder / PARTS_FILE}\n"
            f"timeline: {timeline} of beats and song sections in {self.folder / TIMELINE_FILE}\n"
            f"{self._lyrics_line()}"
            f"{self._canon_line()}"
        )

    def _canon_line(self) -> str:
        if self.canon_questions is None:
            return ""
        questions = counted(self.canon_questions, "question")
        return f"canon: {questions} on the series canon in {self.folder / CANON_SHEET_FILE}\n"

    def _lyrics_line(self) -> str:
        if self.lyrics is None:
            return ""
        how = "each at its second of the song" if self.lyrics.timed else "untimed"
        found = counted(self.lyrics.lines, "line")
        return f"lyrics: {found} of the lyric file, {how}, in {self.folder / LYRICS_FILE}\n"


def numbered_script(lines: Sequence[str]) -> str:
    """The script with each line numbered the way a place such as `a.fountain:3` counts."""
    return "".join(f"{number:4d}  {line}\n" for number, line in enumerate(lines, 1))


def parts_text(view: Mapping[str, object]) -> str:
    """Every value of the package but the shots, one to a line under its path in the package."""
    return "".join(
        f"{line}\n"
        for key, value in view.items()
        if key != "shots"
        for line in leaf_lines(key, value)
    )


def write_view(
    artifact: Artifact,
    folder: Path,
    act: int | None = None,
    *,
    package_file: Path | None = None,
    canon: CanonFacts | None = None,
) -> ViewReport:
    """Writes the six files into `folder`, made if it is not there; each is replaced whole.
    With `act`, the shots file holds that act and its neighbours, and the other files stay whole.
    A package with shots whose song records a lyric file adds the lyric file, found from
    `package_file`, and an episode adds the canon sheet of `canon`. Every text is made first, so a
    refused act or lyric file writes nothing.
    """
    view = artifact.view
    package = judged_package(view)
    texts = {
        AUDIO_FILE: audio_text(view),
        SHOTS_FILE: shots_text(view, package, act),
        PARTS_FILE: parts_text(view),
        TIMELINE_FILE: timeline_text(view, package),
    }
    lyrics = None if package is None else _lyrics(package, package_file)
    if lyrics is not None:
        texts[LYRICS_FILE] = lyrics.text
    sheet = None if canon is None else canon_sheet(canon, view)
    if sheet is not None:
        texts[CANON_SHEET_FILE] = sheet.text
    make_folder(folder)
    write_json_file(folder / VIEW_FILE, view)
    write_text_atomically(folder / SCRIPT_FILE, numbered_script(artifact.lines))
    for name, text in texts.items():
        write_text_atomically(folder / name, text)
    LOG.info("wrote the view of %d package keys to %s", len(view), folder)
    shots = texts[SHOTS_FILE]
    return ViewReport(
        folder,
        len(view),
        len(artifact.lines),
        texts[AUDIO_FILE].count("\n"),
        sum(1 for line in shots.splitlines() if line.startswith("shot ")),
        texts[PARTS_FILE].count("\n"),
        texts[TIMELINE_FILE].count("\n"),
        act,
        lyrics,
        None if sheet is None else sheet.questions,
    )


def _lyrics(package: Package, package_file: Path | None) -> LyricsView | None:
    song = package.brief.song
    if song is None or song.lyrics_file is None:
        return None
    if package_file is None:
        raise ValueError(
            "the song records a lyric file, and the view was given no package file to find it from"
        )
    return lyrics_view(package, package_file)
