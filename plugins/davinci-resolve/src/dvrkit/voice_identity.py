"""Does a line sound like the voice it is meant to be? A line is embedded and compared with the
centroid of its character's reference lines; below the bar it is a `voice_drift` warning. The bar
is measured on local pairs and the check is timbre only, not delivery."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from dvrkit.voice_embedding import (
    RATE,
    Embedding,
    Trimming,
    Vector,
    Window,
    centroid,
    cosine,
)

logger = logging.getLogger("dvrkit.voice_identity")

VOICE_DRIFT = "voice_drift"
# Below this much speech an embedding says little about the voice (UNTESTED beyond the measured
# lines): the score is printed and never judged.
LOW_CONFIDENCE_S = 3.0
# More references add little to a centroid and cost a pass each.
MAX_REFERENCES = 5
# Measured on 8 synthetic voices of one casting brief and 2 voices of another kind (UNTESTED on
# real recordings): lines of 3 s or more scored 0.55 to 0.89 against their own voice, and 0.5 left
# a margin under that while still catching about two thirds of the sound-alike voices.
SIMILARITY_MIN = 0.5


@dataclass(frozen=True)
class Reference:
    """The approved voice of one character: the centroid of its reference lines."""

    speaker: str
    files: tuple[Path, ...]
    vector: Vector
    speech_s: tuple[float, ...]

    @property
    def short(self) -> bool:
        """True when every reference line is short, so the centroid is a weak anchor."""
        return max(self.speech_s) < LOW_CONFIDENCE_S


@dataclass(frozen=True)
class VoiceScore:
    """How close a line sounds to its reference, and how much speech that rests on."""

    similarity: float
    speech_s: float
    threshold: float = SIMILARITY_MIN

    @property
    def low_confidence(self) -> bool:
        return self.speech_s < LOW_CONFIDENCE_S

    @property
    def code(self) -> str | None:
        """`voice_drift` for a confident score under the bar, else None."""
        if self.low_confidence or self.similarity >= self.threshold:
            return None
        return VOICE_DRIFT


class VoiceJudge:
    """Embeds references and lines the same way: speech cut out of the file, then the model."""

    def __init__(
        self, trimmer: Trimming, embedder: Embedding, threshold: float = SIMILARITY_MIN
    ) -> None:
        if not -1.0 <= threshold <= 1.0:
            raise ValueError(f"threshold must be a cosine between -1 and 1, got {threshold!r}")
        self._trimmer = trimmer
        self._embedder = embedder
        self._threshold = threshold

    def reference(self, speaker: str, files: Sequence[Path]) -> Reference:
        """The centroid of up to MAX_REFERENCES lines of one character."""
        if not speaker.strip():
            raise ValueError("a reference needs the speaker it belongs to")
        if not files:
            raise ValueError(f"speaker {speaker!r} has no reference line")
        used = tuple(files[:MAX_REFERENCES])
        if len(files) > MAX_REFERENCES:
            logger.warning(
                "speaker %s: %d reference lines given, the first %d are used",
                speaker,
                len(files),
                MAX_REFERENCES,
            )
        vectors, lengths = [], []
        for path in used:
            speech = self._trimmer.speech(path)
            vectors.append(self._embedder.embed(speech))
            lengths.append(len(speech) / RATE)
        logger.info("reference %s: %d line(s), %.1f s of speech", speaker, len(used), sum(lengths))
        return Reference(speaker, used, centroid(vectors), tuple(lengths))

    def score(self, reference: Reference, media: Path, window: Window | None = None) -> VoiceScore:
        speech = self._trimmer.speech(media, window)
        found = cosine(self._embedder.embed(speech), reference.vector)
        return VoiceScore(found, len(speech) / RATE, self._threshold)
