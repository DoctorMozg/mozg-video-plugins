"""`dvr-transcribe --check`: hears every scripted voice line of a manifest and writes a copy of it
with a qc record on each shot whose line was not said as written."""

from __future__ import annotations

import copy
import logging
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import Path
from typing import Literal, Protocol, cast

from dvrkit.cli_io import MAX_JSON_BYTES, json_text, read_bounded_text, write_new_text
from dvrkit.conform_files import sha256_of_file
from dvrkit.conform_manifest import ManifestView, Shot, Stem, VocalStem, read_manifest
from dvrkit.errors import ResolveError
from dvrkit.manifest import CheckReport, ManifestChecker
from dvrkit.manifest_checks import media_path
from dvrkit.planned_layout import PlannedLayout, Span, own_sound, planned_layout
from dvrkit.report import clipped
from dvrkit.speech_score import WORD_ACCURACY_MIN, SpeechScore, score
from dvrkit.stem_span import Sounding
from dvrkit.strict_json import loads_strict
from dvrkit.take_speech import (
    TAKE_SPEECH_CODES,
    ScriptedLine,
    TakeSpeech,
    TakeSpeechFinder,
    TakeToHear,
    VoiceDetector,
)
from dvrkit.timecode import whole_rate
from dvrkit.transcribe import Transcriber, require_new_file
from dvrkit.vocals import RATE, Separator, Stereo, StereoDecoder, write_new_wav

logger = logging.getLogger("dvrkit.transcribe_check")

Window = tuple[float, float]
Record = dict[str, object]
# Where a line's voice is heard: its take or stem, the song's vocal stem, or a separation.
Route = Literal["take", "vocal stem", "separation"]

WORDS_MISSED = "speech_words_missed"
TAG_SPOKEN = "speech_tag_spoken"
PUNCTUATION_READ = "speech_punctuation_read"
SPEECH_CODES = (WORDS_MISSED, TAG_SPOKEN, PUNCTUATION_READ, *TAKE_SPEECH_CODES)
# Only a made file can be heard; a stale one is still the file that plays.
HEARD_STATUSES = ("ok", "stale")
EVIDENCE_LIMIT = 400


class CheckRefused(ResolveError):
    """The manifest cannot be checked, or the copy would not be valid; nothing is written."""


class Ears(Protocol):
    """What was said in a file, or in a window of seconds of it, as plain text."""

    def hear(self, media: Path, window: Window | None, language: str) -> str: ...


class Separation(Protocol):
    """The voice alone of a window of a file, drawn out of the music it is mixed with."""

    def vocal(self, media: Path, window: Window | None) -> Stereo: ...


class TakeSeparation:
    """Decodes a take, cuts its window and draws the voice out of it."""

    def __init__(self, separator: Separator, decoder: StereoDecoder | None = None) -> None:
        self._separator = separator
        self._decoder = decoder or StereoDecoder()

    def vocal(self, media: Path, window: Window | None) -> Stereo:
        sound = self._decoder.decode(media)
        if window is not None:
            sound = sound[round(window[0] * RATE) : round(window[1] * RATE)]
        if not len(sound):
            raise CheckRefused(f"the window {window} of {media} holds no sound to separate")
        return self._separator.vocals(sound)


class WhisperEars:
    """Ears on a faster-whisper model; a window shared by several lines is heard once."""

    def __init__(self, transcriber: Transcriber) -> None:
        self._transcriber = transcriber
        self._heard: dict[tuple[Path, Window | None, str], str] = {}

    def hear(self, media: Path, window: Window | None, language: str) -> str:
        key = (media, window, language)
        if key not in self._heard:
            segments = self._transcriber.transcribe(media, language, window)
            self._heard[key] = " ".join(segment.text for segment in segments)
        return self._heard[key]


@dataclass(frozen=True)
class Line:
    """One scripted voice line and where its sound is; `shot` gets the qc record, if any. When
    `window` is the line's own part of its shot, `whole` is the shot's window."""

    stem: Stem
    text: str
    language: str
    media: Path
    window: Window | None
    shot: Shot | None
    route: Route = "take"
    whole: Window | None = None

    @property
    def label(self) -> str:
        if self.stem.lip_sync and self.shot is not None:
            heard = "" if self.route == "take" else f", heard in the {self.route}"
            return f"{self.stem.stem_id} (lip-sync in shot {self.shot.shot_id}{heard})"
        if self.shot is not None:
            return f"{self.stem.stem_id} (over shot {self.shot.shot_id})"
        return f"{self.stem.stem_id} (voice-over without a shot)"


@dataclass(frozen=True)
class Unheard:
    """A line or a speaking shot that could not be heard, and why."""

    subject: str
    reason: str


@dataclass(frozen=True)
class Heard:
    """A line, what was heard of it, and the window of its media that was heard."""

    line: Line
    transcript: str
    score: SpeechScore
    window: Window | None = None


@dataclass(frozen=True)
class Outcome:
    heard: tuple[Heard, ...]
    unheard: tuple[Unheard, ...]
    records: int
    takes: tuple[TakeSpeech, ...] = ()

    @property
    def passed(self) -> bool:
        return not self.unheard and not self.takes and all(item.score.passed for item in self.heard)


def _record(code: str, evidence: str) -> Record:
    return {
        "code": code,
        "category": "speech",
        "severity": "issue",
        "disposition": "open",
        "evidence": clipped(evidence, EVIDENCE_LIMIT),
        "source": "check",
        "decided_by": "none",
    }


def records_for(heard: Heard) -> list[Record]:
    """The qc records of one heard line: one for each way it failed, none when it passed."""
    found, stem = heard.score, f"stem {heard.line.stem.stem_id}"
    tail = f"; heard: {heard.transcript.strip() or '(nothing)'}"
    records = []
    if found.words_short:
        missed = ", ".join(found.missed)
        records.append(
            _record(
                WORDS_MISSED,
                f"{stem}: {found.accuracy:.0%} of the scripted words heard, under "
                f"{WORD_ACCURACY_MIN:.0%} (UNTESTED); missed: {missed}{tail}",
            )
        )
    if found.spoken_tags:
        tags = ", ".join(f"[{tag}]" for tag in found.spoken_tags)
        records.append(_record(TAG_SPOKEN, f"{stem}: the audio tag {tags} was said{tail}"))
    if found.read_punctuation:
        marks = ", ".join(found.read_punctuation)
        records.append(
            _record(PUNCTUATION_READ, f"{stem}: punctuation read as words: {marks}{tail}")
        )
    return records


def _own_open(record: object) -> bool:
    """An undecided record of an earlier run of this check, which a new run replaces."""
    return (
        isinstance(record, Mapping)
        and record.get("source") == "check"
        and record.get("code") in SPEECH_CODES
        and record.get("disposition") == "open"
    )


def with_records(
    document: Mapping[str, object],
    heard: Sequence[Heard],
    takes: Sequence[tuple[int, TakeSpeech]] = (),
) -> tuple[Record, int]:
    """A copy of the manifest with the records of `heard` and of the speech in `takes` (each with
    its shot's index) on their shots, and how many there are. A decided record stays: it holds a
    person's call."""
    copied = copy.deepcopy(dict(document))
    shots = cast("list[Record]", copied["shots"])
    added: dict[int, list[Record]] = {}
    for item in heard:
        if item.line.shot is not None:
            added.setdefault(item.line.shot.index, []).extend(records_for(item))
    for index, found in takes:
        added.setdefault(index, []).append(_record(found.code, found.evidence))
    for index, records in added.items():
        entry = shots[index]
        kept = [
            record for record in cast("list[object]", entry.get("qc", [])) if not _own_open(record)
        ]
        if "qc" in entry or records:
            entry["qc"] = [*kept, *records]
    return copied, sum(len(records) for records in added.values())


def _voice(document: Mapping[str, object], stem: Stem) -> Mapping[str, object]:
    entry = cast("list[Mapping[str, object]]", document["stems"])[stem.index]
    voice = entry.get("voice")
    return cast("Mapping[str, object]", voice) if isinstance(voice, Mapping) else {}


def _window(shot: Shot) -> Window | None:
    """The seconds of the take that play, as the conform places them."""
    if shot.source_seconds is not None:
        return shot.source_seconds
    # Footage cut by frames is heard whole: the rate of its file is not known here.
    if shot.origin == "footage":
        return None
    return (0.0, shot.planned_s)


def _text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def planned_places(stems: Sequence[Stem]) -> dict[str, list[Window]]:
    """The planned seconds of the lip-sync lines of each shot that has several, counted from the
    shot's first frame; a shot where a line has no duration_s, or two lines overlap, is left out."""
    by_shot: dict[str, list[Stem]] = {}
    for stem in stems:
        if stem.kind == "voice" and stem.lip_sync and stem.shot_id is not None:
            by_shot.setdefault(stem.shot_id, []).append(stem)
    places: dict[str, list[Window]] = {}
    for shot_id, lines in by_shot.items():
        if len(lines) < 2 or any(line.duration_s is None for line in lines):
            continue
        spans = sorted(
            (line.offset_s, line.offset_s + cast("float", line.duration_s)) for line in lines
        )
        if all(later[0] >= earlier[1] for earlier, later in pairwise(spans)):
            places[shot_id] = spans
    return places


def own_window(place: Window, places: Sequence[Window], origin: float, window: Window) -> Window:
    """The part of `window` from where the line before is planned to end to where the line after
    is planned to start, so no other line of the shot is heard with it; `origin` is the second of
    the media where the shot's first frame lies. A place outside the window gives the window."""
    start, end = place
    before = [other_end for _, other_end in places if other_end <= start]
    after = [other_start for other_start, _ in places if other_start >= end]
    low = max(window[0], origin + max(before)) if before else window[0]
    high = min(window[1], origin + min(after)) if after else window[1]
    return (round(low, 3), round(high, 3)) if high > low else window


def _matching_stem(path: Path, recorded: str) -> Path:
    """`path` once its bytes hash to the recorded sha256; a missing file or other bytes refused."""
    if not path.is_file():
        raise CheckRefused(
            f"the vocal stem {path} (project.vocal_stem.file) is missing or not a regular file: "
            "put it back, or export the manifest again"
        )
    found = sha256_of_file(path)
    if found != recorded:
        raise CheckRefused(
            f"the vocal stem {path} has changed since project.vocal_stem.sha256 recorded it: its "
            f"bytes hash to {found}, and the manifest records {recorded}; bring back the file "
            "recorded, or export the manifest again"
        )
    logger.info("the vocal stem %s matches its recorded hash", path)
    return path


class LinePlanner:
    """Finds the scripted voice lines of a checked manifest and where each one is heard; the
    lip-sync line of a `song_sync` shot under music is sung, so it is heard in the song's vocal
    stem, else in a separation of its take when `separate` allows one."""

    def __init__(
        self, document: Mapping[str, object], base: Path, language: str, separate: bool = False
    ) -> None:
        self._document = document
        self._view: ManifestView = read_manifest(document)
        self._base = base
        self._separate = separate
        project = cast("Mapping[str, object]", document["project"])
        self._language = _text(project.get("language")) or language
        self._shots = {shot.shot_id: shot for shot in self._view.shots}
        self._places = planned_places(self._view.stems)
        self._layout: PlannedLayout = planned_layout(
            self._view, whole_rate(self._view.project.timeline_fps)
        )
        self._vocal_file: Path | None = None

    def plan(self) -> tuple[list[Line], list[Unheard]]:
        lines: list[Line] = []
        unheard: list[Unheard] = []
        for stem in self._view.stems:
            if stem.kind != "voice":
                continue
            line = self._line(stem)
            if isinstance(line, Line):
                lines.append(line)
            else:
                unheard.append(line)
        voiced = {
            stem.shot_id for stem in self._view.stems if stem.kind == "voice" and stem.lip_sync
        }
        unheard.extend(
            Unheard(
                f"shot {shot.shot_id}", "is speech_lipsync, but no lip-sync voice stem names it"
            )
            for shot in self._view.shots
            if shot.audio_content == "speech_lipsync" and shot.shot_id not in voiced
        )
        return lines, unheard

    @property
    def language(self) -> str:
        """The manifest's language, else the one the check was asked for."""
        return self._language

    def takes(self) -> list[tuple[int, TakeToHear]]:
        """The generated takes whose own sound plays and is not meant to speak, each with its
        shot's index: a take under an insert, or muted by take_sound, is never heard."""
        found = []
        for shot in self._view.shots:
            if shot.origin != "generated" or shot.status not in HEARD_STATUSES or shot.file is None:
                continue
            if (
                shot.audio_content == "speech_lipsync"
                or own_sound(shot, self._view.project.take_sound).muted
            ):
                continue
            if shot.is_insert and shot.insert_sound == "under":
                continue
            media = media_path(self._document, self._base, shot.file)
            take = TakeToHear(shot.shot_id, shot.audio_content, media, _window(shot))
            found.append((shot.index, take))
        return found

    def _line(self, stem: Stem) -> Line | Unheard:
        subject = f"stem {stem.stem_id}"
        voice = _voice(self._document, stem)
        text = _text(voice.get("text"))
        if text is None:
            return Unheard(subject, "has no scripted text in voice.text")
        language = _text(voice.get("language")) or self._language
        shot = None if stem.shot_id is None else self._shots.get(stem.shot_id)
        if stem.lip_sync:
            if shot is None:
                return Unheard(subject, "is lip-sync, but names no shot of the manifest")
            if shot.status not in HEARD_STATUSES or shot.file is None:
                return Unheard(subject, f"is lip-sync, and shot {shot.shot_id} has no take yet")
            media = media_path(self._document, self._base, shot.file)
            window = _window(shot)
            origin = None if window is None else window[0]
            line = self._own(Line(stem, text, language, media, window, shot), origin)
            # A take made against the song mouths the song, so its line is the song's vocals. Any
            # other take is heard itself: one that speaks its own line has no voice file at all.
            return self._sung(line, shot) if shot.song_sync else line
        if stem.status not in HEARD_STATUSES or stem.file is None:
            return Unheard(subject, f"has no file to hear (status {stem.status})")
        media = media_path(self._document, self._base, stem.file)
        return Line(stem, text, language, media, None, shot)

    def _own(self, line: Line, origin: float | None) -> Line:
        """The line heard first in its own part of its shot's window, when the shot plans where
        each of its lines lies; `origin` is the second of the media where the shot starts."""
        places = self._places.get(line.stem.shot_id or "")
        window = line.window
        if places is None or window is None or origin is None:
            return line
        place = (line.stem.offset_s, line.stem.offset_s + cast("float", line.stem.duration_s))
        own = own_window(place, places, origin, window)
        return line if own == window else replace(line, window=own, whole=window)

    def _music_over(self, shot: Shot) -> tuple[Stem, Sounding[int], Span] | None:
        """The first music stem that sounds under the shot, the piece of it that does, and the
        shot's span."""
        layout = self._layout
        placed = layout.shots.get(shot.shot_id) or layout.inserts.get(shot.shot_id)
        if placed is None:
            return None
        for stem in self._view.stems:
            if stem.kind != "music":
                continue
            # A music stem whose length is not stated is taken to play to the end of the pictures.
            for piece in layout.stem_pieces(stem, layout.length):
                if Span(piece.start, piece.end).overlaps(placed):
                    return stem, piece, placed
        return None

    def _sung(self, line: Line, shot: Shot) -> Line | Unheard:
        music = self._music_over(shot)
        if music is None:
            return line
        stem, piece, placed = music
        vocal = self._view.project.vocal_stem
        if vocal is not None:
            # The vocal stem runs with the song, so the shot's place under the music is its window.
            fps = self._layout.fps
            song_start = piece.start - piece.source_in
            start = max(placed.start, piece.start)
            window = (
                round((start - song_start) / fps, 3),
                round((placed.end - song_start) / fps, 3),
            )
            media = self._checked_vocal_stem(vocal)
            sung = Line(line.stem, line.text, line.language, media, window, shot, "vocal stem")
            return self._own(sung, (placed.start - song_start) / fps)
        if self._separate:
            return replace(line, route="separation")
        return Unheard(
            f"stem {line.stem.stem_id}",
            f"is sung lip-sync under the music stem {stem.stem_id}: cannot tell what was sung "
            "without project.vocal_stem or --separate",
        )

    def _checked_vocal_stem(self, vocal: VocalStem) -> Path:
        """The vocal stem's file, read once: a sung line is judged against the voice the manifest
        recorded, so a stem that is gone or whose bytes changed refuses the whole check."""
        if self._vocal_file is None:
            path = media_path(self._document, self._base, vocal.file)
            self._vocal_file = _matching_stem(path, vocal.sha256)
        return self._vocal_file


def first_failure(report: CheckReport) -> str:
    failure = next(finding for finding in report.findings if finding.level == "fail")
    return f"{failure.code} at {failure.path or '/'}: {failure.message}"


class SpeechCheck:
    """Hears the lines of one manifest and writes the copy with the records; `ears` is made only
    when there is a line to hear, since loading a model takes long."""

    def __init__(
        self,
        checker: ManifestChecker,
        ears: Callable[[], Ears],
        language: str,
        separation: Callable[[], Separation] | None = None,
        voice: Callable[[], VoiceDetector] | None = None,
    ) -> None:
        self._checker = checker
        self._make_ears = ears
        self._language = language
        self._make_separation = separation
        self._make_voice = voice
        self._ears: Ears | None = None
        self._separation: Separation | None = None

    def run(self, manifest: Path, out: Path) -> Outcome:
        require_new_file(out)
        text = read_bounded_text(manifest, "the manifest", MAX_JSON_BYTES)
        report = self._checker.check_text(text)
        if report.failed:
            raise CheckRefused(
                f"the manifest {manifest} fails its checks, so its lines are not heard: "
                f"{first_failure(report)}"
            )
        # The copy is written in the shape of the pinned version, as the checker reads it.
        document = self._checker.lifted(cast("Mapping[str, object]", loads_strict(text)))
        separate = self._make_separation is not None
        planner = LinePlanner(document, manifest.parent, self._language, separate)
        lines, unheard = planner.plan()
        logger.info("%d line(s) to hear, %d that cannot be", len(lines), len(unheard))
        heard = self._hear(lines) if lines else []
        speaking = self._speech_in_takes(planner, lines)
        copied, records = with_records(document, heard, speaking)
        written = self._checker.check_document(copied)
        if written.failed:
            raise CheckRefused(
                f"the copy with the qc records is not valid: {first_failure(written)}"
            )
        write_new_text(out, json_text(copied))
        logger.info("wrote %s with %d qc record(s)", out, records)
        return Outcome(tuple(heard), tuple(unheard), records, tuple(found for _, found in speaking))

    def _get_ears(self) -> Ears:
        # Loading a model takes long, so the lines and the takes share the one.
        self._ears = self._ears or self._make_ears()
        return self._ears

    def _speech_in_takes(
        self, planner: LinePlanner, lines: Sequence[Line]
    ) -> list[tuple[int, TakeSpeech]]:
        if self._make_voice is None:
            return []
        takes = planner.takes()
        scripted: dict[str, list[ScriptedLine]] = {}
        for line in lines:
            if not line.stem.lip_sync and line.shot is not None:
                scripted.setdefault(line.shot.shot_id, []).append(
                    ScriptedLine(line.stem.stem_id, line.text)
                )
        finder = TakeSpeechFinder(self._make_voice(), self._get_ears)
        found = finder.find([take for _, take in takes], scripted, planner.language)
        indexes = {take.shot_id: index for index, take in takes}
        logger.info("%d take(s) heard for speech, %d hold some", len(takes), len(found))
        return [(indexes[item.take.shot_id], item) for item in found]

    def _hear(self, lines: Sequence[Line]) -> list[Heard]:
        ears = self._get_ears()
        heard = []
        # A separated voice is heard from a file of its own, kept only while the lines are heard.
        with tempfile.TemporaryDirectory(prefix="dvr-transcribe-") as folder:
            for number, line in enumerate(lines):
                voice = Path(folder) / f"voice-{number}.wav"
                found = self._heard(ears, line, line.window, voice)
                # A line's own part comes from planned seconds; a take that speaks it off the plan
                # loses words at the edge, so a line short of words there is heard whole too.
                if found.score.words_short and line.whole is not None:
                    whole = voice.with_name(f"voice-{number}-whole.wav")
                    again = self._heard(ears, line, line.whole, whole)
                    logger.info(
                        "%s: %.0f%% of the words in its own part, %.0f%% in the whole window",
                        line.label,
                        100 * found.score.accuracy,
                        100 * again.score.accuracy,
                    )
                    found = again if again.score.accuracy > found.score.accuracy else found
                heard.append(found)
        return heard

    def _heard(self, ears: Ears, line: Line, window: Window | None, voice: Path) -> Heard:
        media, heard_window = line.media, window
        if line.route == "separation" and self._make_separation is not None:
            self._separation = self._separation or self._make_separation()
            write_new_wav(voice, self._separation.vocal(line.media, window))
            media, heard_window = voice, None
        transcript = ears.hear(media, heard_window, line.language)
        return Heard(line, transcript, score(line.text, transcript), window)
