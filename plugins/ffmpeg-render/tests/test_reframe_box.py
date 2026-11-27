"""Following a hand-drawn box with the real OpenCV tracker, and saying when it lost the subject."""

from __future__ import annotations

import logging

import pytest
from ffkit.reframe import BoxFollower, _Sample
from ffkit.reframe_track import Box

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

SIZE = (1920, 1080)
PATCH = 80
SAMPLES = 24
TOP = SIZE[1] // 2 - PATCH // 2
NOT_FOUND = "the box was not found again"


@pytest.fixture(scope="module")
def ground() -> object:
    noise = np.random.default_rng(1).integers(60, 120, (SIZE[1], SIZE[0], 3), dtype=np.uint8)
    return cv2.GaussianBlur(noise, (0, 0), 6)


def left_edge(step: int, index: int) -> int:
    return min(20 + step * index, SIZE[0] - PATCH)


def moving_patch(ground: object, step: int) -> list[_Sample]:
    """A bright disc on an orange square crossing a textured ground, step px a sample."""
    patch = np.zeros((PATCH, PATCH, 3), np.uint8)
    patch[:] = (40, 180, 230)
    cv2.circle(patch, (PATCH // 2, PATCH // 2), PATCH // 3, (250, 250, 250), -1)
    samples = []
    for index in range(SAMPLES):
        picture = ground.copy()  # type: ignore[attr-defined]
        x = left_edge(step, index)
        picture[TOP : TOP + PATCH, x : x + PATCH] = patch
        samples.append(_Sample(index * 0.25, picture, []))
    return samples


def follow(samples: list[_Sample]) -> list[float]:
    return [d.x for d in BoxFollower(1.0).follow(samples, [Box(0.0, 20, TOP, PATCH, PATCH)])]


class TestLosingTheSubject:
    def test_a_box_moved_once_a_sample_is_followed_without_a_warning(
        self, ground: object, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="ffkit.reframe")

        xs = follow(moving_patch(ground, 90))

        assert all(abs(x - left_edge(90, i) - PATCH / 2) < PATCH / 4 for i, x in enumerate(xs))
        assert caplog.records == []

    def test_a_subject_too_fast_for_the_samples_is_named_as_not_found_again(
        self, ground: object, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="ffkit.reframe")

        xs = follow(moving_patch(ground, 150))

        assert len(set(xs[1:])) == 1
        (warning,) = [r.getMessage() for r in caplog.records if NOT_FOUND in r.getMessage()]
        assert warning.startswith(f"{NOT_FOUND} after it was lost at 0.25 s")
        assert "up to 5.75 s" in warning
