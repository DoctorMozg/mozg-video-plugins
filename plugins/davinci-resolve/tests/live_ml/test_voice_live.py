"""ECAPA-TDNN for real on tones standing in for speech; run by hand, no clip of speech ships."""

from __future__ import annotations

import numpy as np
import pytest
from dvrkit.voice_embedding import EMBEDDING_MODEL, RATE, EcapaEmbedder, Speech, cosine
from dvrkit.weights import WeightsCache, pinned_model, weights_dir

pytestmark = pytest.mark.live_ml

# Read at import, before the suite's fixtures point HOME at a throwaway folder.
CACHE = weights_dir()
DIMENSIONS = 192


def voice_like(pitch: float, seconds: float = 4.0) -> Speech:
    """Harmonics of a pitch under a slow vibrato, which is about as speech-like as a tone gets."""
    t = np.arange(round(seconds * RATE)) / RATE
    phase = 2 * np.pi * pitch * t + 3.0 * np.sin(2 * np.pi * 5.0 * t)
    harmonics = np.zeros_like(phase)
    for number in range(1, 12):
        harmonics += np.sin(number * phase) / number
    samples: Speech = (0.2 * harmonics).astype(np.float32)
    return samples


@pytest.fixture(scope="module")
def embedder() -> EcapaEmbedder:
    model = pinned_model(EMBEDDING_MODEL)
    cache = WeightsCache(CACHE)
    if any(look.state != "present" for look in cache.look(model)):
        pytest.fail(f"fetch the weights first: dvr-doctor weights --fetch {EMBEDDING_MODEL}")
    return EcapaEmbedder.cached()


def test_an_embedding_is_192_numbers_of_length_one(embedder: EcapaEmbedder) -> None:
    vector = embedder.embed(voice_like(120.0))

    assert vector.shape == (DIMENSIONS,)
    assert float(np.linalg.norm(vector)) == pytest.approx(1.0, abs=1e-4)


def test_the_same_sound_at_half_the_level_is_the_same_voice(embedder: EcapaEmbedder) -> None:
    loud = embedder.embed(voice_like(120.0))
    quiet = embedder.embed((voice_like(120.0) * 0.5).astype(np.float32))

    assert cosine(loud, quiet) > 0.98


def test_a_pitch_an_octave_up_is_a_different_voice_than_the_same_pitch(
    embedder: EcapaEmbedder,
) -> None:
    low = embedder.embed(voice_like(110.0))
    same = embedder.embed(voice_like(110.0, 3.5))
    high = embedder.embed(voice_like(220.0))

    assert cosine(low, same) > cosine(low, high)
