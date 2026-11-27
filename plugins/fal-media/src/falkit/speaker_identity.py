"""Whose voice speaks in a take: the speaking person's speech against their voice line.

Display only. The model's card gives no threshold, and the floors below are UNTESTED.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from falkit.audio_envelope import WINDOW, AudioError, envelope_of, mono_samples
from falkit.estimate_render import JsonObject
from falkit.fetch_process import ProcessRunner
from falkit.metrics_file import Method
from falkit.ml_weights import file_sha256
from falkit.speaker_models import SAMPLE_BYTES, SpeakerModels, Speech
from falkit.text import quoted
from falkit.validate import is_sha256

LOG = logging.getLogger(__name__)

# ECAPA learnt from random 3 s chunks of VoxCeleb (sentence_len 3.0 in speechbrain 1.1.1's recipe
# train_ecapa_tdnn.yaml, read 2026-11-05); less speech than that is not read (UNTESTED).
MIN_SPEECH_S = 3.0
# The rule of an earlier pipeline for a vocal: a window is voice within 26 dB of the loud voice (the
# 95th percentile) and above -50 dBFS. Music or ambience as loud as the voice counts too (UNTESTED).
LOUD_PERCENTILE = 95
BELOW_LOUD_DB = 26.0
FLOOR_DBFS = -50.0
_SIMILARITY_DIGITS = 4
_SECONDS_DIGITS = 2

SamplesSource = Callable[[Path, ProcessRunner, float | None, float | None], bytes]


@dataclass(frozen=True)
class VoiceLine:
    """Where a speaking person's voice line is read: its file and the seconds of it, or why not."""

    source: str
    path: Path | None
    start_s: float | None = None
    length_s: float | None = None
    problem: str | None = None

    def __post_init__(self) -> None:
        if self.path is None and not self.problem:
            raise ValueError(f"a voice line without a file says why: {self.source}")


@dataclass(frozen=True)
class Speaking:
    """A person the request says speaks; `voice` is None when they have no voice line."""

    name: str
    voice: VoiceLine | None


@dataclass(frozen=True)
class SpeakerReading:
    """One speaking person through the take; `why` says why it cannot tell and stays out of the
    document, whose form the generation ledger fixes."""

    person: str
    readable: bool
    similarity: float | None = None
    speech_s: float | None = None
    reference: str | None = None
    why: str | None = None

    def __post_init__(self) -> None:
        if self.readable and None in (self.similarity, self.speech_s, self.reference):
            raise ValueError(
                f"a readable reading has a similarity, its speech and its reference: {self}"
            )
        if not self.readable and not self.why:
            raise ValueError(f"a reading that cannot tell says why: {self}")
        if self.similarity is not None and not -1.0 <= self.similarity <= 1.0:
            raise ValueError(f"a similarity is a cosine from -1 to 1, got {self.similarity}")
        if self.reference is not None and not is_sha256(self.reference):
            raise ValueError(f"reference must be 64 hex digits, got {quoted(self.reference)}")

    def as_document(self) -> JsonObject:
        found: JsonObject = {"person": self.person, "readable": self.readable}
        for key, value in (
            ("similarity", self.similarity),
            ("speech_s", self.speech_s),
            ("reference", self.reference),
        ):
            if value is not None:
                found[key] = value
        return found


def speech_of(samples: bytes, sha256: str) -> Speech | None:
    """The 10 ms windows of the samples loud enough to be speech, joined in order; None when no
    window is."""
    values = envelope_of(samples).values
    if not values:
        return None
    ranked = sorted(values)
    loud = ranked[max(0, math.ceil(LOUD_PERCENTILE / 100 * len(ranked)) - 1)]
    floor = max(loud * 10 ** (-BELOW_LOUD_DB / 20), 10 ** (FLOOR_DBFS / 20))
    size = WINDOW * SAMPLE_BYTES
    kept = b"".join(
        samples[place * size : (place + 1) * size]
        for place, value in enumerate(values)
        if value >= floor
    )
    return Speech(sha256, kept) if kept else None


def _seconds(speech: Speech | None) -> float:
    return 0.0 if speech is None else round(speech.seconds, _SECONDS_DIGITS)


class SpeakerIdentity:
    """Each speaking person's voice in one take against their voice line. The model loads only
    when a reading gets that far, so the cases that cannot tell need no package."""

    def __init__(
        self,
        models: Callable[[], SpeakerModels],
        runner: ProcessRunner,
        samples: SamplesSource = mono_samples,
    ) -> None:
        self._models = models
        self._runner = runner
        self._samples = samples
        self._loaded: SpeakerModels | None = None

    @property
    def method(self) -> tuple[Method, ...]:
        return () if self._loaded is None else self._loaded.method

    def read(self, take: Path, sha256: str, speaking: Sequence[Speaking]) -> list[SpeakerReading]:
        """One reading for each speaking person, in their order."""
        if not is_sha256(sha256):
            raise ValueError(f"sha256 must be 64 hex digits, got {quoted(sha256)}")
        if len(speaking) > 1:
            names = ", ".join(person.name for person in speaking)
            why = f"{names} speak in one take, and one voice is not told from another"
            LOG.info("speaker of %s: %s", take.name, why)
            return [SpeakerReading(person.name, False, why=why) for person in speaking]
        return [self._one(take, sha256, person) for person in speaking]

    def _one(self, take: Path, sha256: str, person: Speaking) -> SpeakerReading:
        voice = person.voice
        if voice is None:
            return self._cannot(person, f"{person.name} has no voice line")
        if voice.path is None or voice.problem is not None:
            return self._cannot(
                person, f"the voice line {voice.source} is not read: {voice.problem}"
            )
        try:
            heard = speech_of(self._samples(take, self._runner, None, None), sha256)
        except AudioError as error:
            return self._cannot(person, f"the take's own sound is not read: {error}")
        speech_s = _seconds(heard)
        if heard is None or heard.seconds < MIN_SPEECH_S:
            why = f"the take holds {speech_s:g} s of speech, under the {MIN_SPEECH_S:g} s read"
            return self._cannot(person, why, speech_s)
        reference = file_sha256(voice.path)
        try:
            line = self._samples(voice.path, self._runner, voice.start_s, voice.length_s)
        except AudioError as error:
            return self._cannot(
                person, f"the voice line {voice.source} is not read: {error}", speech_s
            )
        spoken = speech_of(line, reference)
        if spoken is None or spoken.seconds < MIN_SPEECH_S:
            why = (
                f"the voice line {voice.source} holds {_seconds(spoken):g} s of speech, under "
                f"the {MIN_SPEECH_S:g} s read"
            )
            return self._cannot(person, why, speech_s)
        similarity = round(self._model().model.similarity(heard, spoken), _SIMILARITY_DIGITS)
        LOG.info("speaker %s in %s: %s over %s s", person.name, take.name, similarity, speech_s)
        return SpeakerReading(person.name, True, similarity, speech_s, reference)

    def _cannot(self, person: Speaking, why: str, speech_s: float | None = None) -> SpeakerReading:
        LOG.info("speaker %s cannot be told: %s", person.name, why)
        return SpeakerReading(person.name, False, speech_s=speech_s, why=why)

    def _model(self) -> SpeakerModels:
        if self._loaded is None:
            self._loaded = self._models()
        return self._loaded
