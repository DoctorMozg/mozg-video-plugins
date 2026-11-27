"""A voice as a 192-number vector. Speech is cut out of a file with the voice detector that
faster-whisper ships and embedded by SpeechBrain's ECAPA-TDNN, the same way for a line and for the
reference it is compared with."""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Protocol

import numpy as np
import numpy.typing as npt

from dvrkit.errors import ResolveError
from dvrkit.optional import require_package
from dvrkit.weights import WeightsCache, pinned_model, weights_dir

logger = logging.getLogger("dvrkit.voice_embedding")

RATE = 16_000
EMBEDDING_MODEL = "spkrec-ecapa-voxceleb"
PURPOSE = "comparing the voice of a line with its reference"

Window = tuple[float, float]
Speech = npt.NDArray[np.float32]
Vector = npt.NDArray[np.float32]


class NoSpeechError(ResolveError):
    """A file or window holds no voice to embed."""


class Trimming(Protocol):
    """The speech of a file or window as 16 kHz mono floats, the silence cut out."""

    def speech(self, media: Path, window: Window | None = None) -> Speech: ...


class Embedding(Protocol):
    """A speaker embedding of speech, scaled to length 1."""

    def embed(self, speech: Speech) -> Vector: ...


class SpeechTrimmer:
    """Decodes a file at 16 kHz mono and keeps the stretches the voice detector calls speech."""

    def speech(self, media: Path, window: Window | None = None) -> Speech:
        whisper = require_package("faster_whisper", PURPOSE)
        vad = require_package("faster_whisper.vad", PURPOSE)
        try:
            sound = whisper.decode_audio(str(media), sampling_rate=RATE)
        except IndexError:
            # faster-whisper fails with a bare IndexError on a file with no audio track.
            raise NoSpeechError(f"{media} has no sound") from None
        if window is not None:
            sound = sound[round(window[0] * RATE) : round(window[1] * RATE)]
        spans = vad.get_speech_timestamps(sound)
        if not spans:
            raise NoSpeechError(
                f"{media} holds no speech" + ("" if window is None else f" in {window}")
            )
        kept: Speech = np.concatenate([sound[span["start"] : span["end"]] for span in spans])
        logger.debug("%s: %.2f s of %.2f s is speech", media, len(kept) / RATE, len(sound) / RATE)
        return kept.astype(np.float32)


class EcapaEmbedder:
    """ECAPA-TDNN from its folder in the weights cache, on the CPU: the GPU belongs to Resolve."""

    def __init__(self, folder: Path) -> None:
        speaker = require_package("speechbrain.inference.speaker", PURPOSE)
        fetching = require_package("speechbrain.utils.fetching", PURPOSE)
        self._torch = require_package("torch", PURPOSE)
        # The pretrainer would read the hub id in hyperparams.yaml; the folder replaces it, and the
        # symlinks it makes go to a throwaway folder, so the cache stays as pinned.
        with tempfile.TemporaryDirectory(prefix="dvr-voice-") as scratch:
            self._model = speaker.EncoderClassifier.from_hparams(
                source=str(folder),
                savedir=scratch,
                overrides={"pretrained_path": str(folder)},
                run_opts={"device": "cpu"},
                local_strategy=fetching.LocalStrategy.COPY,
            )
        logger.info("loaded the speaker model from %s", folder)

    @classmethod
    def cached(cls, name: str = EMBEDDING_MODEL) -> EcapaEmbedder:
        return cls(WeightsCache(weights_dir()).ensure(pinned_model(name)))

    def embed(self, speech: Speech) -> Vector:
        if not len(speech):
            raise NoSpeechError("there is no speech to embed")
        with self._torch.no_grad():
            found = self._model.encode_batch(self._torch.from_numpy(speech)[None, :])
        vector = found.reshape(-1).numpy().astype(np.float32)
        return unit(vector)


def unit(vector: Vector) -> Vector:
    """The vector scaled to length 1."""
    length = float(np.linalg.norm(vector))
    if length == 0.0:
        raise ValueError("a zero vector has no direction")
    return (vector / length).astype(np.float32)


def cosine(first: Vector, second: Vector) -> float:
    """The cosine of the angle between two embeddings: 1 the same direction, 0 unrelated."""
    return float(np.dot(unit(first), unit(second)))


def centroid(vectors: list[Vector]) -> Vector:
    """The mean direction of several embeddings of one voice."""
    if not vectors:
        raise ValueError("a centroid needs at least one embedding")
    return unit(np.mean([unit(vector) for vector in vectors], axis=0))
