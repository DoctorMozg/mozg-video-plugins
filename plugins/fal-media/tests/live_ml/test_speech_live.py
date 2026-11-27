"""YAMNet for real on silence: the windows tile the sound and none is talk; run by hand."""

from __future__ import annotations

import pytest
from falkit.fetch_http import Reply, Request
from falkit.ml_weights import WeightsCache, weights_home
from falkit.speech_models import SAMPLE_RATE, open_speech_models

pytestmark = pytest.mark.live_ml

# Read at import, before the suite's fixtures point HOME and XDG_CACHE_HOME at a throwaway folder.
CACHE = weights_home()


class Offline:
    def send(self, request: Request) -> Reply:
        raise AssertionError(f"fetch the weights first (falkit measure does): {request.url}")


def test_silence_reads_as_no_talk_in_windows_that_cover_it() -> None:
    models = open_speech_models(WeightsCache(CACHE, Offline()))

    found = models.classifier.windows(bytes(2 * 3 * SAMPLE_RATE))

    assert len(found) == 4
    assert found[-1].end_s == pytest.approx(3.0)
    assert not any(window.talk_on_top for window in found)
