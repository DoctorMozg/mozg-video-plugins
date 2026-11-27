"""Speech inside a generated take whose own sound plays as ambience or effects: speech the
generator made up, or the scripted line the take already speaks while a voice stem says it again."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from dvrkit import optional
from dvrkit.report import clipped
from dvrkit.speech_score import score, words

logger = logging.getLogger("dvrkit.take_speech")

Window = tuple[float, float]

SPEECH_IN_TAKE = "speech_in_take"
SPEECH_DOUBLED = "speech_doubled"
TAKE_SPEECH_CODES = (SPEECH_IN_TAKE, SPEECH_DOUBLED)
# Measured on 12 takes of one series, 7 of them silent: voice activity found 0 s in the silent
# ones and 1.85 to 6.59 s in the five that spoke. Between those two numbers the bar is UNTESTED.
# On 110 local takes (2026-11-19) 86 read none and 24 from 0.5 to 12.3 s, 20 of them 1.0 s or more.
SPEECH_MIN_S = 1.0
# Whisper reads words into a voice-activity false positive such as wind; one word is no speech.
HEARD_WORDS_MIN = 2
# The share of a stem's distinct words the take speaks. Two doubled lines measured 100 percent and
# one unrelated invented speech 0 percent; the bar between them is UNTESTED.
DOUBLED_ACCURACY_MIN = 0.6
HEARD_LIMIT = 120
VAD_RATE = 16_000
ROUTE = "draw the voice out with demucs and keep the no-vocals part"


class Hearing(Protocol):
    """What was said in a window of seconds of a file, as plain text."""

    def hear(self, media: Path, window: Window | None, language: str) -> str: ...


class VoiceDetector(Protocol):
    """Where a file, or a window of it, holds a voice, as spans of seconds of the file."""

    def spans(self, media: Path, window: Window | None) -> list[Window]: ...


class SileroVoice:
    """The voice-activity model faster-whisper ships, with the options its transcription uses."""

    def spans(self, media: Path, window: Window | None) -> list[Window]:
        package = optional.require_package("faster_whisper", "finding speech in a take")
        vad = optional.require_package("faster_whisper.vad", "finding speech in a take")
        try:
            sound = package.decode_audio(str(media), sampling_rate=VAD_RATE)
        except IndexError:
            # faster-whisper fails with a bare IndexError on a file with no audio track.
            logger.info("%s has no sound, so no speech", media)
            return []
        first = 0.0 if window is None else window[0]
        if window is not None:
            sound = sound[round(window[0] * VAD_RATE) : round(window[1] * VAD_RATE)]
        found = vad.get_speech_timestamps(sound)
        return [
            (round(first + item["start"] / VAD_RATE, 2), round(first + item["end"] / VAD_RATE, 2))
            for item in found
        ]


@dataclass(frozen=True)
class TakeToHear:
    """A generated take whose sound plays as it is: its shot, file and the seconds that play."""

    shot_id: str
    audio_content: str
    media: Path
    window: Window | None


@dataclass(frozen=True)
class ScriptedLine:
    """A voice stem laid over the take's shot: its id and the words it says."""

    stem_id: str
    text: str


@dataclass(frozen=True)
class TakeSpeech:
    """Speech found in a take: where, what was heard, and the stems that say it again."""

    take: TakeToHear
    spans: tuple[Window, ...]
    heard: str
    doubled_by: tuple[ScriptedLine, ...]

    @property
    def code(self) -> str:
        return SPEECH_DOUBLED if self.doubled_by else SPEECH_IN_TAKE

    @property
    def onset(self) -> float:
        """Where the speech starts, in seconds of the take."""
        return self.spans[0][0]

    @property
    def evidence(self) -> str:
        first = 0.0 if self.take.window is None else self.take.window[0]
        seconds = ", ".join(f"{start:.2f}-{end:.2f}" for start, end in self.spans)
        heard = clipped(self.heard.strip(), HEARD_LIMIT)
        if self.doubled_by:
            stems = ", ".join(line.stem_id for line in self.doubled_by)
            return (
                f"the take speaks the line of stem {stems} itself (voice at {seconds} s of the "
                f"take, UNTESTED bars) and the stem says it again; heard: {heard}. Route: "
                f"{ROUTE}, and place the stem at the speech onset, {self.onset - first:.2f} s "
                "into the shot"
            )
        return (
            f"the take holds speech at {seconds} s though its sound plays as "
            f"{self.take.audio_content} (UNTESTED bars); heard: {heard}. Route: {ROUTE}"
        )


class TakeSpeechFinder:
    """Listens for a voice in each take and reads it only where one is found, so a silent take
    costs a voice-activity pass and no model."""

    def __init__(self, voice: VoiceDetector, ears: Callable[[], Hearing]) -> None:
        self._voice = voice
        self._make_ears = ears

    def find(
        self,
        takes: Sequence[TakeToHear],
        stems: dict[str, list[ScriptedLine]],
        language: str,
    ) -> list[TakeSpeech]:
        """The takes that hold speech; `stems` are the scripted lines laid over each shot."""
        found = []
        for take in takes:
            spans = self._voice.spans(take.media, take.window)
            total = sum(end - start for start, end in spans)
            if total < SPEECH_MIN_S:
                logger.debug("%s: %.2f s of voice, none", take.shot_id, total)
                continue
            heard = self._make_ears().hear(take.media, take.window, language)
            if len(words(heard)) < HEARD_WORDS_MIN:
                logger.info("%s: %.2f s of voice, but %r is no speech", take.shot_id, total, heard)
                continue
            doubled = tuple(line for line in stems.get(take.shot_id, ()) if _says(heard, line))
            found.append(TakeSpeech(take, tuple(spans), heard, doubled))
        return found


def _says(transcript: str, line: ScriptedLine) -> bool:
    """True when the transcript speaks the line: all of a short line, most of a longer one."""
    try:
        found = score(line.text, transcript)
    except ValueError:
        # A line of audio tags alone has no words, so the take cannot be speaking it.
        logger.debug("stem %s has no words to find in the take", line.stem_id)
        return False
    return found.accuracy >= (DOUBLED_ACCURACY_MIN if found.judged else 1.0)
