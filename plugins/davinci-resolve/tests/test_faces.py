"""Faces from YuNet rows, the adapter on a stand-in for OpenCV, and its pinned weights."""

from __future__ import annotations

import sys
import types
from pathlib import Path

import numpy as np
import pytest
from dvrkit import faces
from dvrkit.faces import (
    DETECTOR_MODEL,
    NMS_THRESHOLD,
    SCORE_MIN,
    TOP_K,
    FaceBox,
    FaceDetector,
    YuNetDetector,
    face_box,
)
from dvrkit.optional import MissingPackageError
from dvrkit.weights import Model
from fakes_faces import LIVE_ROWS, ReplayDetector, live_faces

ROW = LIVE_ROWS[(960, 640)][1]
PICTURE = np.zeros((640, 960, 3), dtype=np.uint8)


class FakeYuNet:
    """Stands in for cv2.FaceDetectorYN: answers with prepared rows and notes every call."""

    def __init__(self, rows: object) -> None:
        self.rows = rows
        self.created: list[tuple[object, ...]] = []
        self.sizes: list[tuple[int, int]] = []
        self.log = FakeLog()
        self.levels_at_create: list[int] = []
        self.fails = False

    def create(self, *args: object) -> FakeYuNet:
        self.created.append(args)
        self.levels_at_create.append(self.log.level)
        if self.fails:
            raise RuntimeError("cannot read the model")
        return self

    def setInputSize(self, size: tuple[int, int]) -> None:
        self.sizes.append(size)

    def detect(self, picture: object) -> tuple[int, object]:
        return 1, self.rows


class FakeLog:
    """Stands in for cv2.utils.logging, at OpenCV's default level of warnings."""

    LOG_LEVEL_ERROR = 2

    def __init__(self) -> None:
        self.level = 3

    def getLogLevel(self) -> int:
        return self.level

    def setLogLevel(self, level: int) -> int:
        self.level, old = level, self.level
        return old


def fake_cv2(yunet: FakeYuNet, version: str = "5.0.0") -> types.ModuleType:
    module = types.ModuleType("cv2")
    utils = types.SimpleNamespace(logging=yunet.log)
    module.__dict__.update(FaceDetectorYN=yunet, __version__=version, utils=utils)
    return module


class TestFaceBox:
    def test_a_row_is_a_box_five_points_and_a_score(self) -> None:
        face = face_box(ROW)

        assert (face.x, face.y, face.width, face.height) == (402.82, 82.01, 159.0, 206.54)
        assert face.points == (
            (427.96, 177.35),
            (481.24, 157.74),
            (451.07, 215.53),
            (459.33, 245.22),
            (508.49, 227.7),
        )
        assert face.score == 0.9083

    @pytest.mark.parametrize(
        "row",
        [ROW[:14], (*ROW, 1.0), (*ROW[:14], float("nan")), (float("inf"), *ROW[1:])],
        ids=["short", "long", "nan", "inf"],
    )
    def test_a_row_that_is_not_fifteen_finite_numbers_is_refused(
        self, row: tuple[float, ...]
    ) -> None:
        with pytest.raises(ValueError, match="a face row holds 15 finite numbers"):
            face_box(row)


class TestYuNetDetector:
    def test_it_is_made_once_and_sized_to_each_picture(self) -> None:
        yunet = FakeYuNet(np.array(LIVE_ROWS[(960, 640)]))
        detector = YuNetDetector(Path("/w/yunet.onnx"), fake_cv2(yunet))

        found = detector.detect(PICTURE)
        detector.detect(np.zeros((1280, 1920, 3), dtype=np.uint8))

        assert yunet.created == [("/w/yunet.onnx", "", (1, 1), SCORE_MIN, NMS_THRESHOLD, TOP_K)]
        assert yunet.sizes == [(960, 640), (1920, 1280)]
        assert found == live_faces((960, 640))

    def test_opencv_5_loads_the_model_with_warnings_held_back_then_restored(self) -> None:
        yunet = FakeYuNet(None)

        YuNetDetector(Path("/w/yunet.onnx"), fake_cv2(yunet))

        assert (yunet.levels_at_create, yunet.log.level) == ([FakeLog.LOG_LEVEL_ERROR], 3)

    def test_opencv_4_keeps_its_warnings(self) -> None:
        yunet = FakeYuNet(None)

        YuNetDetector(Path("/w/yunet.onnx"), fake_cv2(yunet, "4.10.0"))

        assert yunet.levels_at_create == [3]

    def test_a_model_that_fails_to_load_still_restores_the_level(self) -> None:
        yunet = FakeYuNet(None)
        yunet.fails = True

        with pytest.raises(RuntimeError, match="cannot read the model"):
            YuNetDetector(Path("/w/yunet.onnx"), fake_cv2(yunet))

        assert yunet.log.level == 3

    def test_no_face_is_an_empty_answer(self) -> None:
        detector = YuNetDetector(Path("/w/yunet.onnx"), fake_cv2(FakeYuNet(None)))

        assert detector.detect(PICTURE) == ()

    @pytest.mark.parametrize(
        "picture",
        [
            PICTURE.astype(np.float32),
            PICTURE[:, :, 0],
            np.zeros((640, 960, 4), dtype=np.uint8),
            np.zeros((0, 0, 3), dtype=np.uint8),
            [[[0, 0, 0]]],
        ],
        ids=["floats", "grey", "four-channels", "empty", "a-list"],
    )
    def test_a_picture_that_is_not_bgr_bytes_is_refused_before_the_model_sees_it(
        self, picture: object
    ) -> None:
        yunet = FakeYuNet(None)
        detector = YuNetDetector(Path("/w/yunet.onnx"), fake_cv2(yunet))

        with pytest.raises(ValueError, match="a picture is a height x width x 3 array of uint8"):
            detector.detect(picture)  # type: ignore[arg-type]

        assert yunet.sizes == []


class TestTheWeights:
    def test_a_missing_opencv_is_named_before_any_weight_is_fetched(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        monkeypatch.setitem(sys.modules, "cv2", None)

        with pytest.raises(MissingPackageError) as refused:
            YuNetDetector.cached()

        assert refused.value.module == "cv2"
        assert "opencv-contrib-python" in str(refused.value)
        assert list(tmp_path.iterdir()) == []

    def test_the_model_comes_from_its_pin_in_the_cache(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        asked: list[Model] = []

        class Cache:
            def __init__(self, root: Path) -> None:
                assert root == tmp_path / "mozg-video" / "davinci-resolve" / "weights"

            def ensure(self, model: Model) -> Path:
                asked.append(model)
                return tmp_path / model.name

        yunet = FakeYuNet(None)
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        monkeypatch.setitem(sys.modules, "cv2", fake_cv2(yunet))
        monkeypatch.setattr(faces, "WeightsCache", Cache)

        YuNetDetector.cached()

        ((pinned,),) = [model.files for model in asked]
        assert [model.name for model in asked] == [DETECTOR_MODEL]
        assert (pinned.file, pinned.bytes) == ("face_detection_yunet_2023mar.onnx", 232_589)
        assert pinned.url.startswith("https://huggingface.co/opencv/face_detection_yunet/")
        assert asked[0].licence.startswith("MIT")
        assert yunet.created[0][0] == str(tmp_path / DETECTOR_MODEL / pinned.file)


class TestTheReplay:
    def test_it_is_a_detector_that_answers_only_the_recorded_sizes(self) -> None:
        detector: FaceDetector = ReplayDetector()

        found = detector.detect(PICTURE)

        assert [face.score for face in found] == [0.8471, 0.9083]
        assert all(isinstance(face, FaceBox) for face in found)
        with pytest.raises(AssertionError, match="no live run was recorded at 961x640"):
            detector.detect(np.zeros((640, 961, 3), dtype=np.uint8))
