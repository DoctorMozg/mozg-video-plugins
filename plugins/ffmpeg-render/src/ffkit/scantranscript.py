"""A transcript, read from SRT, WebVTT, the segment list `dvr-transcribe` writes or the word list
`ffkit captions transcribe` writes (`ffkit-words/1`). Motion mode needs only the phrase times;
speech mode also needs the text, and the word times when the file has them.

Ported from `dramakit.footage_transcript`; plugins never import each other.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from ffkit.scandata import ScanError
from ffkit.scansignal import Phrase

WORDS_SCHEMA = "ffkit-words/1"
# Words further apart than this belong to different phrases (heuristic).
PHRASE_GAP_S = 0.8

_TIME = r"(?:(\d{1,3}):)?(\d{1,2}):(\d{2})[.,](\d{1,3})"
_TIMING = re.compile(rf"\s*{_TIME}\s*-->\s*{_TIME}")


@dataclass(frozen=True)
class Word:
    text: str
    start: float
    end: float


@dataclass(frozen=True)
class Transcript:
    phrases: list[Phrase]
    # None when the file times phrases only; speech mode then places the words itself.
    words: list[Word] | None = None
    # What the file says its language is (`ffkit-words/1` carries it), else None.
    language: str | None = None


def _seconds(hours: str | None, minutes: str, seconds: str, fraction: str) -> float:
    return (
        int(hours or 0) * 3600
        + int(minutes) * 60
        + int(seconds)
        + int(fraction.ljust(3, "0")) / 1000
    )


def read_phrases(path: Path) -> list[Phrase]:
    return read_transcript(path).phrases


def read_transcript(path: Path) -> Transcript:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as error:
        raise ScanError(f"cannot read the transcript {path}: {error}") from error
    head = text.lstrip()
    if head.startswith(("[", "{")):
        return _from_json(text, path)
    return Transcript(_from_cues(text, path))


def _from_cues(text: str, path: Path) -> list[Phrase]:
    phrases = []
    lines = text.splitlines()
    for number, line in enumerate(lines, start=1):
        if "-->" not in line:
            continue
        match = _TIMING.match(line)
        if match is None:
            raise ScanError(f"{path} line {number}: not a timing line: {line.strip()[:60]!r}")
        fields = match.groups()
        start, end = _seconds(*fields[:4]), _seconds(*fields[4:])
        if end < start:
            raise ScanError(f"{path} line {number}: the cue ends before it starts")
        spoken = []
        for following in lines[number:]:
            if not following.strip():
                break
            spoken.append(following.strip())
        phrases.append(Phrase(start, end, " ".join(spoken)))
    if not phrases:
        raise ScanError(f"{path} holds no timed cue; expected SRT, WebVTT or JSON segments")
    return phrases


def _from_json(text: str, path: Path) -> Transcript:
    try:
        document = json.loads(text)
    except ValueError as error:
        raise ScanError(f"{path} is not valid JSON: {error}") from error
    if isinstance(document, dict):
        return _from_words(document, path)
    if not isinstance(document, list):
        raise ScanError(f"{path}: the JSON transcript must be a list of segments")
    phrases = []
    for index, segment in enumerate(document):
        try:
            start, end = float(segment["start"]), float(segment["end"])
        except (KeyError, TypeError, ValueError) as error:
            raise ScanError(f"{path}: segment {index} lacks a numeric start and end") from error
        if start < 0 or end < start:
            raise ScanError(f"{path}: segment {index} runs from {start:g} s to {end:g} s")
        phrases.append(Phrase(start, end, str(segment.get("text", "")).strip()))
    return Transcript(phrases)


def _from_words(document: dict[str, object], path: Path) -> Transcript:
    schema = document.get("schema")
    if schema is not None and schema != WORDS_SCHEMA:
        raise ScanError(f"{path}: schema is {schema!r}, expected {WORDS_SCHEMA}")
    listed = document.get("words")
    if not isinstance(listed, list):
        raise ScanError(f"{path}: a JSON object transcript needs a `words` list ({WORDS_SCHEMA})")
    words = []
    for index, entry in enumerate(listed):
        try:
            start, end, text = float(entry["start"]), float(entry["end"]), str(entry["text"])
        except (KeyError, TypeError, ValueError) as error:
            raise ScanError(f"{path}: word {index} lacks a text, start and end") from error
        if start < 0 or end < start:
            raise ScanError(f"{path}: word {index} runs from {start:g} s to {end:g} s")
        if text.strip():
            words.append(Word(text.strip(), start, end))
    if not words:
        raise ScanError(f"{path} holds no word")
    language = document.get("language")
    return Transcript(_phrases_of(words), words, language if isinstance(language, str) else None)


def _phrases_of(words: list[Word]) -> list[Phrase]:
    phrases: list[Phrase] = []
    run = [words[0]]
    for word in words[1:]:
        if word.start - run[-1].end > PHRASE_GAP_S:
            phrases.append(Phrase(run[0].start, run[-1].end, " ".join(w.text for w in run)))
            run = []
        run.append(word)
    phrases.append(Phrase(run[0].start, run[-1].end, " ".join(w.text for w in run)))
    return phrases
