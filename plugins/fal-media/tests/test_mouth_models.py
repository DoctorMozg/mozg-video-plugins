"""The mouth model's glue: the opening from landmarks, the Landmarker's call, opening without it."""

from __future__ import annotations

import hashlib
import sys
from dataclasses import astuple
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import numpy
import pytest
from fakes_mouth import LIVE_MOUTHS, live_mouth_models
from falkit.face_frames import ColourFrame
from falkit.fetch_http import Reply, Request
from falkit.ml_packages import MissingPackageError, MlData, Package, Weight
from falkit.ml_weights import WeightsCache
from falkit.mouth_models import (
    LEFT_CORNER,
    LOWER_LIP,
    MAX_FACES,
    MIN_FACE_CONFIDENCE,
    RIGHT_CORNER,
    UPPER_LIP,
    LandmarkerMouths,
    Mouth,
    MouthModelError,
    mouth_of,
    open_mouth_models,
)

IMAGE_MODE = "image mode"
SRGB = "srgb"


def landmarks(**placed: tuple[float, float]) -> list[tuple[float, float]]:
    """A full face mesh at the middle of the frame, with the named lip points moved."""
    points = [(0.5, 0.5)] * 478
    index = {"upper": UPPER_LIP, "lower": LOWER_LIP, "right": RIGHT_CORNER, "left": LEFT_CORNER}
    for name, point in placed.items():
        points[index[name]] = point
    return points


OPEN = landmarks(upper=(0.5, 0.48), lower=(0.5, 0.53), right=(0.4, 0.5), left=(0.6, 0.5))


class TestTheMouth:
    def test_the_opening_is_the_lip_gap_over_the_corner_to_corner_width(self) -> None:
        found = mouth_of(OPEN, 100, 100)

        assert astuple(found) == pytest.approx((50.0, 50.0, 20.0, 0.25))

    def test_shares_are_scaled_by_the_frame_s_own_width_and_height(self) -> None:
        found = mouth_of(OPEN, 200, 100)

        assert (found.x, found.width) == pytest.approx((100.0, 40.0))
        assert found.opening == pytest.approx(5 / 40)

    def test_a_face_of_too_few_points_is_named(self) -> None:
        with pytest.raises(MouthModelError, match="gave a face 100 points"):
            mouth_of(OPEN[:100], 100, 100)

    def test_corners_on_one_point_have_no_width(self) -> None:
        with pytest.raises(MouthModelError, match="both mouth corners on one point"):
            mouth_of(landmarks(), 100, 100)

    @pytest.mark.parametrize(
        "values",
        [(1.0, 1.0, 0.0, 0.2), (1.0, 1.0, 10.0, -0.1), (float("nan"), 1.0, 10.0, 0.2)],
        ids=["no width", "a negative opening", "not a number"],
    )
    def test_a_mouth_that_is_none_is_refused(self, values: tuple[float, ...]) -> None:
        with pytest.raises(ValueError, match="a mouth"):
            Mouth(*values)


class FakeLandmarker:
    """MediaPipe's tasks as far as the reader calls them; the faces are chosen by the test."""

    def __init__(self, faces: list[list[tuple[float, float]]]) -> None:
        self.faces = faces
        self.options: dict[str, object] = {}
        self.images: list[tuple[object, numpy.ndarray]] = []
        vision = SimpleNamespace(
            FaceLandmarkerOptions=self._options,
            RunningMode=SimpleNamespace(IMAGE=IMAGE_MODE),
            FaceLandmarker=SimpleNamespace(create_from_options=self._create),
        )
        self.module = SimpleNamespace(
            __version__="1.2.2",
            tasks=SimpleNamespace(vision=vision, BaseOptions=self._base),
            Image=self._image,
            ImageFormat=SimpleNamespace(SRGB=SRGB),
        )

    def _base(self, model_asset_path: str) -> str:
        return f"base {model_asset_path}"

    def _options(self, **named: object) -> dict[str, object]:
        self.options = named
        return named

    def _create(self, options: object) -> FakeLandmarker:
        return self

    def _image(self, image_format: object, data: numpy.ndarray) -> str:
        self.images.append((image_format, data))
        return "image"

    def detect(self, image: object) -> SimpleNamespace:
        points = [[SimpleNamespace(x=x, y=y) for x, y in face] for face in self.faces]
        return SimpleNamespace(face_landmarks=points)


class TestTheLandmarker:
    FRAME = ColourFrame(0.0, 2, 1, bytes([1, 2, 3, 4, 5, 6]))

    def reader(self, fake: FakeLandmarker) -> LandmarkerMouths:
        return LandmarkerMouths("face_landmarker.task", fake.module, numpy)  # type: ignore[arg-type]

    def test_it_reads_each_frame_alone_for_up_to_the_most_faces(self) -> None:
        fake = FakeLandmarker([])

        self.reader(fake)

        assert fake.options == {
            "base_options": "base face_landmarker.task",
            "running_mode": IMAGE_MODE,
            "num_faces": MAX_FACES,
            "min_face_detection_confidence": MIN_FACE_CONFIDENCE,
        }

    def test_the_blue_green_red_frame_is_handed_over_as_red_green_blue(self) -> None:
        fake = FakeLandmarker([])

        self.reader(fake).mouths(self.FRAME)

        [(image_format, data)] = fake.images
        assert image_format == SRGB
        assert data.tolist() == [[[3, 2, 1], [6, 5, 4]]]
        assert data.flags["C_CONTIGUOUS"]

    def test_each_face_gives_its_mouth_in_frame_pixels(self) -> None:
        fake = FakeLandmarker([OPEN, OPEN])

        found = self.reader(fake).mouths(self.FRAME)

        assert found == (mouth_of(OPEN, 2, 1), mouth_of(OPEN, 2, 1))

    def test_no_face_is_an_empty_answer(self) -> None:
        assert self.reader(FakeLandmarker([])).mouths(self.FRAME) == ()


class Refusing:
    def send(self, request: Request) -> Reply:
        raise AssertionError(f"nothing may be fetched: {request.url}")


def toy_data(home: Path) -> MlData:
    """One small Landmarker weight already in the cache, so opening reads it and fetches nothing."""
    body = b"landmarker"
    (home / "face_landmarker.task").write_bytes(body)
    url = "https://storage.googleapis.com/acme/face_landmarker.task"
    weight = Weight(
        "face_landmarker",
        "face_landmarker.task",
        url,
        hashlib.sha256(body).hexdigest(),
        len(body),
        "mediapipe",
        "a test",
        "Apache-2.0",
        date.today(),
    )
    packages = tuple(
        Package(module, module, "a test", "Apache-2.0", date.today())
        for module in ("mediapipe", "numpy")
    )
    return MlData(packages, (weight,))


class TestOpening:
    def test_without_mediapipe_the_install_line_comes_and_nothing_is_fetched(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setitem(sys.modules, "mediapipe", None)

        with pytest.raises(MissingPackageError, match=r"falkit measure sound needs .* mediapipe"):
            open_mouth_models(WeightsCache(tmp_path, Refusing()))

        assert list(tmp_path.iterdir()) == []

    def test_the_model_comes_from_the_cache_and_names_its_file_and_mediapipe(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        data = toy_data(tmp_path)
        fake = FakeLandmarker([])
        monkeypatch.setitem(sys.modules, "mediapipe", fake.module)

        models = open_mouth_models(WeightsCache(tmp_path, Refusing()), data)

        assert fake.options["base_options"] == f"base {tmp_path / 'face_landmarker.task'}"
        sha = data.weight("face_landmarker").sha256[:12]
        assert [(each.name, each.version) for each in models.method] == [
            ("face_landmarker", f"face_landmarker.task {sha}"),
            ("mediapipe", "1.2.2"),
        ]


class TestTheReplay:
    def test_it_gives_the_recorded_mouths_at_either_size(self) -> None:
        models = live_mouth_models()

        for size, mouths in LIVE_MOUTHS.items():
            assert models.reader.mouths(ColourFrame(0.0, *size, b"")) == mouths

    def test_a_size_never_measured_is_no_answer(self) -> None:
        with pytest.raises(AssertionError, match="no mouth was recorded"):
            live_mouth_models().reader.mouths(ColourFrame(0.0, 640, 480, b""))
