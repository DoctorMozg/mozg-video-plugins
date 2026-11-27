"""ECAPA for real on three public-domain readings, against what the fake replays; run by hand."""

from __future__ import annotations

import socket

import pytest
from fake_speaker import CLIPS, LIVE_SPEAKER_METHOD, LIVE_SPEAKER_SIMILARITY
from falkit.audio_envelope import mono_samples
from falkit.fetch_http import Reply, Request
from falkit.fetch_process import SubprocessRunner
from falkit.ml_weights import WeightsCache, file_sha256, weights_home
from falkit.speaker_identity import speech_of
from falkit.speaker_models import SpeakerModels, Speech, open_speaker_models

pytestmark = [
    pytest.mark.live_ml,
    # sentencepiece, which speechbrain imports, is built by an older SWIG that Python warns of.
    pytest.mark.filterwarnings("ignore:builtin type .* has no __module__:DeprecationWarning"),
]

# Read at import, before the suite's fixtures point HOME and XDG_CACHE_HOME at a throwaway folder.
CACHE = weights_home()
COSINE = 0.002


class Offline:
    """The weights are fetched before this test runs; it reaches no network itself."""

    def send(self, request: Request) -> Reply:
        raise AssertionError(f"fetch the weights first (falkit measure does): {request.url}")


def no_network(*args: object) -> None:
    raise AssertionError(f"the speaker model reached for the network: {args}")


def listing() -> list[str]:
    return sorted(path.name for path in CACHE.iterdir())


@pytest.fixture(scope="module")
def opened() -> tuple[SpeakerModels, list[str], list[str]]:
    """The model as the measure opens it, with every connection refused, and the cache around it."""
    before = listing()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(socket.socket, "connect", no_network)
        models = open_speaker_models(WeightsCache(CACHE, Offline()))
    return models, before, listing()


@pytest.fixture(scope="module")
def speech() -> dict[str, Speech]:
    found = {}
    for label, pin in CLIPS.items():
        path = CACHE / "live_ml" / pin.file
        if not path.is_file() or file_sha256(path) != pin.sha256:
            pytest.fail(f"fetch {pin.url} to {path} (sha256 {pin.sha256})")
        heard = speech_of(mono_samples(path, SubprocessRunner()), pin.sha256)
        assert heard is not None
        found[label] = heard
    return found


def test_it_opens_from_the_cache_alone_and_writes_nothing_there(
    opened: tuple[SpeakerModels, list[str], list[str]],
) -> None:
    _, before, after = opened
    assert after == before


def test_the_model_is_the_one_recorded(opened: tuple[SpeakerModels, list[str], list[str]]) -> None:
    assert opened[0].method == LIVE_SPEAKER_METHOD


@pytest.mark.parametrize(
    "pair", list(LIVE_SPEAKER_SIMILARITY), ids=lambda pair: "-".join(sorted(pair))
)
def test_each_pair_reads_as_the_fake_replays_it(
    opened: tuple[SpeakerModels, list[str], list[str]],
    speech: dict[str, Speech],
    pair: frozenset[str],
) -> None:
    first, *rest = sorted(pair)
    second = rest[0] if rest else first

    found = opened[0].model.similarity(speech[first], speech[second])

    assert found == pytest.approx(LIVE_SPEAKER_SIMILARITY[pair], abs=COSINE)
