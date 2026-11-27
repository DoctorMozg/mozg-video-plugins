"""The Face Landmarker for real on the CC0 photo, against what the fakes replay; run by hand."""

from __future__ import annotations

from pathlib import Path

import pytest
from fakes_faces import PHOTO
from fakes_mouth import LIVE_MOUTH_METHOD, LIVE_MOUTHS
from falkit.face_frames import face_frames
from falkit.fetch_http import Reply, Request
from falkit.fetch_process import SubprocessRunner
from falkit.ml_weights import WeightsCache, file_sha256, weights_home
from falkit.mouth_models import MouthModels, open_mouth_models

pytestmark = pytest.mark.live_ml

# Read at import, before the suite's fixtures point HOME and XDG_CACHE_HOME at a throwaway folder.
CACHE = weights_home()
PHOTO_PATH = CACHE / "live_ml" / PHOTO.pin.file
PIXELS = 1.0
OPENING = 0.01


class Offline:
    """The weights are fetched before this test runs; it reaches no network itself."""

    def send(self, request: Request) -> Reply:
        raise AssertionError(f"fetch the weights first (falkit measure does): {request.url}")


@pytest.fixture(scope="module")
def models() -> MouthModels:
    return open_mouth_models(WeightsCache(CACHE, Offline()))


@pytest.fixture(scope="module")
def photo() -> Path:
    if not PHOTO_PATH.is_file() or file_sha256(PHOTO_PATH) != PHOTO.pin.sha256:
        pytest.fail(f"fetch {PHOTO.pin.url} to {PHOTO_PATH} (sha256 {PHOTO.pin.sha256})")
    return PHOTO_PATH


def test_the_model_is_the_one_recorded(models: MouthModels) -> None:
    assert models.method == LIVE_MOUTH_METHOD


@pytest.mark.parametrize("size", list(LIVE_MOUTHS))
def test_both_mouths_read_as_the_fake_replays_them(
    models: MouthModels, photo: Path, size: tuple[int, int]
) -> None:
    (frame,) = face_frames(photo, SubprocessRunner(), max_side=size[0])
    found = sorted(models.reader.mouths(frame), key=lambda mouth: mouth.x)

    assert (frame.width, frame.height) == size
    assert len(found) == len(LIVE_MOUTHS[size])
    for mouth, recorded in zip(found, LIVE_MOUTHS[size], strict=True):
        assert (mouth.x, mouth.y, mouth.width) == pytest.approx(
            (recorded.x, recorded.y, recorded.width), abs=PIXELS
        )
        assert mouth.opening == pytest.approx(recorded.opening, abs=OPENING)
