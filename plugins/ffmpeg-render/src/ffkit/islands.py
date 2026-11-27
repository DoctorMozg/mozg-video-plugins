"""Speech islands: the stretches of a recording between the silences `silencedetect` finds and the
words of a words file that fall inside each. Whisper word times drift by seconds on a long file;
the sound itself does not."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ffkit.captionwords import Word
from ffkit.errors import FfkitError
from ffkit.mediarun import ToolError, run_tool
from ffkit.probe import FfprobeProber
from ffkit.silences import parse_silences

LOG = logging.getLogger(__name__)

SCHEMA = "ffkit-islands/1"
TIMEOUT_S = 600.0
STDERR_SHOWN = 1500


class IslandError(FfkitError):
    """An islands file or a detection that cannot be used; the message names it."""


@dataclass(frozen=True)
class Detection:
    """Measured once on one phone clip with a close microphone. On 11 synthetic voice lines
    (2026-11-19) the default -38 dB found every gap in the clean voice and none with noise 20 dB
    under it or a bed at -15 dB; the gaps came back at -32 and -23 dB. A noisy room or a music bed
    needs a higher noise floor; a whisper a lower one (UNTESTED)."""

    highpass_hz: float = 100.0
    lowpass_hz: float = 6000.0
    noise_db: float = -38.0
    min_silence_s: float = 0.22

    def filters(self) -> str:
        return (
            f"highpass=f={self.highpass_hz:g},lowpass=f={self.lowpass_hz:g},"
            f"silencedetect=noise={self.noise_db:g}dB:d={self.min_silence_s:g}"
        )

    def record(self) -> dict[str, float]:
        return {
            "highpass_hz": self.highpass_hz,
            "lowpass_hz": self.lowpass_hz,
            "noise_db": self.noise_db,
            "min_silence_s": self.min_silence_s,
        }


@dataclass(frozen=True)
class Island:
    start: float
    end: float
    words: tuple[Word, ...] = field(default=(), compare=False)


class IslandFinder:
    def __init__(self, detection: Detection, program: str = "ffmpeg") -> None:
        self._detection = detection
        self._program = program

    def find(self, media: Path, duration_s: float | None = None) -> list[Island]:
        if not media.is_file():
            raise IslandError(f"media not found: {media}")
        if duration_s is None:
            duration_s = FfprobeProber().probe(media).duration_s
        if not duration_s:
            raise IslandError(f"{media} has no duration; it cannot be cut into islands")
        text = self._run(media)
        islands = self._between(parse_silences(text, duration_s), duration_s)
        LOG.info("%s: %d speech island(s) in %.1f s", media.name, len(islands), duration_s)
        return islands

    def _run(self, media: Path) -> str:
        argv = [self._program, "-nostdin", "-nostats", "-v", "info", "-i", str(media), "-vn"]
        argv += ["-map", "0:a:0", "-af", self._detection.filters(), "-f", "null", "-"]
        LOG.debug("islands pass: %s", argv)
        try:
            return run_tool(argv, TIMEOUT_S).stderr_text
        except ToolError as error:
            reason = error.stderr.strip()[-STDERR_SHOWN:] if error.kind == "exit" else str(error)
            raise IslandError(f"ffmpeg failed reading the sound of {media}: {reason}") from error

    @staticmethod
    def _between(silences: list[tuple[float, float]], duration_s: float) -> list[Island]:
        islands, cursor = [], 0.0
        for begin, end in silences:
            if begin > cursor:
                islands.append(Island(cursor, begin))
            cursor = max(cursor, end)
        if cursor < duration_s:
            islands.append(Island(cursor, duration_s))
        return islands


def attach_words(islands: list[Island], words: list[Word]) -> tuple[list[Island], list[Word]]:
    """Each word goes to the island it overlaps most; a word is often stretched over a silence, so
    its midpoint is not a safe test. Returns the islands with their words and the words that
    overlap none."""
    held: list[list[Word]] = [[] for _ in islands]
    outside = []
    for word in words:
        shared = [min(word.end, each.end) - max(word.start, each.start) for each in islands]
        best = max(range(len(islands)), key=shared.__getitem__, default=None)
        if best is None or shared[best] <= 0:
            outside.append(word)
        else:
            held[best].append(word)
    return [Island(each.start, each.end, tuple(held[n])) for n, each in enumerate(islands)], outside


def _word_row(word: Word) -> dict[str, Any]:
    return {"text": word.text, "start": round(word.start, 3), "end": round(word.end, 3)}


def islands_document(
    islands: list[Island],
    outside: list[Word],
    *,
    source: str,
    duration_s: float,
    detection: Detection,
    words_file: str | None,
) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "source": source,
        "duration_s": round(duration_s, 3),
        "detection": detection.record(),
        "words_file": words_file,
        "islands": [
            {
                "start": round(each.start, 3),
                "end": round(each.end, 3),
                "words": [_word_row(word) for word in each.words],
            }
            for each in islands
        ],
        "words_outside": [_word_row(word) for word in outside],
    }


def load_islands(path: Path) -> tuple[list[Island], dict[str, Any]]:
    """The islands of an `ffkit-islands/1` file and the rest of its header."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise IslandError(f"cannot read the islands file {path}: {error}") from error
    if not isinstance(document, dict) or document.get("schema") != SCHEMA:
        raise IslandError(f"{path} is not {SCHEMA}; make it with `ffkit captions islands`")
    islands, previous = [], 0.0
    for index, row in enumerate(document.get("islands", [])):
        try:
            found = Island(float(row["start"]), float(row["end"]))
        except (KeyError, TypeError, ValueError) as error:
            raise IslandError(f"{path}: island {index} lacks start or end") from error
        if found.start < previous or found.end <= found.start:
            raise IslandError(
                f"{path}: island {index} runs {found.start:g} to {found.end:g} s; islands must "
                "be in order, apart and not empty"
            )
        previous = found.end
        islands.append(found)
    header = {key: value for key, value in document.items() if key not in ("islands",)}
    return islands, header
