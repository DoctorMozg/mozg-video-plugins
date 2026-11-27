"""YuNet for real on the CC0 photo, against the rows the fake replays; run by hand."""

from __future__ import annotations

from pathlib import Path

import pytest
from dvrkit.faces import DETECTOR_MODEL, FaceBox, Picture, YuNetDetector
from dvrkit.optional import require_package
from dvrkit.weights import file_sha256, pinned_model, weights_dir
from fakes_faces import LIVE_ROWS, PHOTO, live_faces

pytestmark = pytest.mark.live_ml

# Read at import, before the suite's fixtures point HOME at a throwaway folder.
CACHE = weights_dir()
PIXELS = 1.0
SCORE = 0.01
PURPOSE = "the live face test"


def cached_file(path: Path, sha256: str, url: str) -> Path:
    if not path.is_file() or file_sha256(path) != sha256:
        pytest.fail(f"fetch {url} to {path} (sha256 {sha256})")
    return path


@pytest.fixture(scope="module")
def detector() -> YuNetDetector:
    model = pinned_model(DETECTOR_MODEL)
    (weights,) = model.files
    path = cached_file(CACHE / model.name / weights.file, weights.sha256, weights.url)
    return YuNetDetector(path, require_package("cv2", PURPOSE))


@pytest.fixture(scope="module")
def photo() -> Picture:
    path = cached_file(CACHE / "live_ml" / PHOTO.file, PHOTO.sha256, PHOTO.url)
    picture: Picture = require_package("cv2", PURPOSE).imread(str(path))
    return picture


def flat(face: FaceBox) -> list[float]:
    return [face.x, face.y, face.width, face.height, *(v for point in face.points for v in point)]


@pytest.mark.parametrize("size", list(LIVE_ROWS))
def test_both_faces_are_found_where_the_fake_puts_them(
    detector: YuNetDetector, photo: Picture, size: tuple[int, int]
) -> None:
    cv2 = require_package("cv2", PURPOSE)
    shrunk = cv2.resize(photo, size, interpolation=cv2.INTER_AREA)

    found = sorted(detector.detect(shrunk), key=lambda face: face.x)

    recorded = live_faces(size)
    assert len(found) == len(recorded) == 2
    for face, there in zip(found, recorded, strict=True):
        assert face.score == pytest.approx(there.score, abs=SCORE)
        assert flat(face) == pytest.approx(flat(there), abs=PIXELS)
