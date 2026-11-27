"""YuNet and AuraFace for real on the CC0 photo, against what the fakes replay; run by hand."""

from __future__ import annotations

from pathlib import Path

import pytest
from fakes_faces import LIVE_METHOD, LIVE_ROWS, LIVE_SIMILARITY, PHOTO, live_boxes
from falkit.face_frames import face_frames
from falkit.face_models import FaceModels, open_face_models
from falkit.fetch_http import Reply, Request
from falkit.fetch_process import SubprocessRunner
from falkit.ml_weights import WeightsCache, file_sha256, weights_home

pytestmark = pytest.mark.live_ml

# Read at import, before the suite's fixtures point HOME and XDG_CACHE_HOME at a throwaway folder.
CACHE = weights_home()
PHOTO_PATH = CACHE / "live_ml" / PHOTO.pin.file
PIXELS = 1.0
SCORE = 0.01
SIMILARITY = 0.01


class Offline:
    """The weights are fetched before this test runs; it reaches no network itself."""

    def send(self, request: Request) -> Reply:
        raise AssertionError(f"fetch the weights first (falkit measure does): {request.url}")


@pytest.fixture(scope="module")
def models() -> FaceModels:
    return open_face_models(WeightsCache(CACHE, Offline()))


@pytest.fixture(scope="module")
def photo() -> Path:
    if not PHOTO_PATH.is_file() or file_sha256(PHOTO_PATH) != PHOTO.pin.sha256:
        pytest.fail(f"fetch {PHOTO.pin.url} to {PHOTO_PATH} (sha256 {PHOTO.pin.sha256})")
    return PHOTO_PATH


def test_the_models_are_the_ones_recorded(models: FaceModels) -> None:
    assert models.method == LIVE_METHOD


@pytest.mark.parametrize("size", list(LIVE_ROWS))
def test_both_faces_are_found_where_the_fake_puts_them(
    models: FaceModels, photo: Path, size: tuple[int, int]
) -> None:
    (frame,) = face_frames(photo, SubprocessRunner(), max_side=size[0])
    found = sorted(models.detector.detect(frame), key=lambda box: box.x)

    assert (frame.width, frame.height) == size
    assert len(found) == 2
    for box, recorded in zip(found, live_boxes(size).values(), strict=True):
        assert box.score == pytest.approx(recorded.score, abs=SCORE)
        here = [box.x, box.y, box.width, box.height, *(v for p in box.points for v in p)]
        there = [recorded.x, recorded.y, recorded.width, recorded.height]
        there += [v for p in recorded.points for v in p]
        assert here == pytest.approx(there, abs=PIXELS)


def test_the_similarities_are_the_ones_the_fake_replays(models: FaceModels, photo: Path) -> None:
    embedded = {}
    for size in LIVE_ROWS:
        (frame,) = face_frames(photo, SubprocessRunner(), max_side=size[0])
        boxes = sorted(models.detector.detect(frame), key=lambda box: box.x)
        for name, box in zip("AB", boxes, strict=True):
            embedded[f"{name}{size[0]}"] = models.embedder.embed(frame, box)

    for pair, recorded in LIVE_SIMILARITY.items():
        first, second = sorted(pair)
        measured = models.embedder.similarity(embedded[first], embedded[second])
        assert measured == pytest.approx(recorded, abs=SIMILARITY), sorted(pair)
    # One person at two sizes is nearer to themself than to the other person.
    assert (
        LIVE_SIMILARITY[frozenset({"B1920", "B960"})]
        > LIVE_SIMILARITY[frozenset({"A960", "B1920"})]
    )
    assert (
        LIVE_SIMILARITY[frozenset({"A1920", "A960"})]
        > LIVE_SIMILARITY[frozenset({"A1920", "B960"})]
    )
