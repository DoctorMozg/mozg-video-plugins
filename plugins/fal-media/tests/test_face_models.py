"""The face models' glue: YuNet rows, the AuraFace crop and vector, opening without packages."""

from __future__ import annotations

import hashlib
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import numpy
import pytest
from fakes_faces import LIVE_ROWS, PHOTO, live_boxes, live_models
from falkit.face_frames import ColourFrame
from falkit.face_models import (
    ARCFACE_TEMPLATE,
    NMS_THRESHOLD,
    SCORE_FLOOR,
    TOP_K,
    AuraFaceEmbedder,
    FaceModelError,
    YunetDetector,
    face_box,
    open_face_models,
)
from falkit.fetch_http import Reply, Request
from falkit.ml_packages import MissingPackageError, MlData, Package, Weight, shipped_ml
from falkit.ml_weights import WeightsCache

FULL_HD = (1920, 1280)
ROW = LIVE_ROWS[FULL_HD]["A"]
FRAME = ColourFrame(0.0, 4, 2, bytes(range(24)))


class TestABox:
    def test_a_recorded_row_gives_the_box_its_points_and_score(self) -> None:
        box = face_box(ROW)

        assert (box.x, box.y, box.width, box.height, box.score) == (
            629.71,
            298.35,
            340.21,
            372.12,
            0.8772,
        )
        assert box.points[0] == (799.02, 463.08)
        assert box.points[4] == (932.05, 555.31)

    def test_a_row_of_another_length_is_named(self) -> None:
        with pytest.raises(FaceModelError, match="row of 14 numbers, not 15"):
            face_box(ROW[:14])

    @pytest.mark.parametrize(
        "change",
        [
            {"width": 0.0},
            {"score": 1.5},
            {"x": float("nan")},
            {"points": ((1.0, 2.0),) * 4},
        ],
        ids=["no width", "score over 1", "not a number", "four points"],
    )
    def test_a_box_that_is_no_face_is_refused(self, change: dict[str, object]) -> None:
        with pytest.raises(ValueError, match="a face"):
            replace(face_box(ROW), **change)  # type: ignore[arg-type]


class FakeYunet:
    """OpenCV's FaceDetectorYN as measured: rows as an array, None when no face clears the floor."""

    def __init__(self, rows: list[tuple[float, ...]] | None) -> None:
        self.rows = rows
        self.created: tuple[object, ...] = ()
        self.sizes: list[tuple[int, int]] = []
        self.shapes: list[tuple[int, ...]] = []

    def create(self, *args: object) -> FakeYunet:
        self.created = args
        return self

    def setInputSize(self, size: tuple[int, int]) -> None:
        self.sizes.append(size)

    def detect(self, image: numpy.ndarray) -> tuple[int, object]:
        self.shapes.append(image.shape)
        return 1, None if self.rows is None else numpy.array(self.rows)


class TestYunet:
    def detector(self, fake: FakeYunet) -> YunetDetector:
        return YunetDetector("yunet.onnx", SimpleNamespace(FaceDetectorYN=fake), numpy)  # type: ignore[arg-type]

    def test_it_is_made_with_the_floor_and_set_to_each_frames_size(self) -> None:
        fake = FakeYunet([ROW])

        found = self.detector(fake).detect(FRAME)

        assert fake.created[0] == "yunet.onnx"
        assert fake.created[3:] == (SCORE_FLOOR, NMS_THRESHOLD, TOP_K)
        assert fake.sizes == [(4, 2)]
        assert fake.shapes == [(2, 4, 3)]
        assert found == (face_box(ROW),)

    def test_no_face_is_an_empty_answer(self) -> None:
        assert self.detector(FakeYunet(None)).detect(FRAME) == ()


class FakeOpenCv:
    """Just the calls the embedder makes, with a vector chosen by the test, not a recorded one."""

    LMEDS = 4

    def __init__(self, vector: list[float], aligned: bool = True) -> None:
        self.vector = vector
        self.aligned = aligned
        self.calls: dict[str, tuple[object, ...]] = {}
        self.dnn = SimpleNamespace(readNetFromONNX=self._read, blobFromImage=self._blob)

    def _read(self, model: str) -> FakeOpenCv:
        self.calls["read"] = (model,)
        return self

    def _blob(self, *args: object, **named: object) -> str:
        self.calls["blob"] = (*args, named)
        return "blob"

    def estimateAffinePartial2D(
        self, points: numpy.ndarray, template: numpy.ndarray, method: int
    ) -> tuple[object, None]:
        self.alignment: tuple[list[list[float]], list[list[float]], int] = (
            points.tolist(),
            template.tolist(),
            method,
        )
        return ("matrix" if self.aligned else None), None

    def warpAffine(self, image: object, matrix: object, size: tuple[int, int]) -> str:
        self.calls["warp"] = (matrix, size)
        return "crop"

    def setInput(self, blob: object) -> None:
        self.calls["input"] = (blob,)

    def forward(self) -> numpy.ndarray:
        return numpy.array([self.vector], numpy.float32)


class TestAuraFace:
    def embedder(self, fake: FakeOpenCv) -> AuraFaceEmbedder:
        return AuraFaceEmbedder("glintr100.onnx", fake, numpy)  # type: ignore[arg-type]

    def test_the_face_is_aligned_to_the_arcface_template_and_fed_as_rgb_from_minus_one_to_one(
        self,
    ) -> None:
        fake = FakeOpenCv([3.0, 4.0])
        box = face_box(ROW)

        self.embedder(fake).embed(FRAME, box)

        points, template, method = fake.alignment
        assert numpy.allclose(points, box.points)
        assert numpy.allclose(template, ARCFACE_TEMPLATE)
        assert method == FakeOpenCv.LMEDS
        assert fake.calls["warp"] == ("matrix", (112, 112))
        assert fake.calls["blob"] == (
            "crop",
            1 / 127.5,
            (112, 112),
            (127.5, 127.5, 127.5),
            {"swapRB": True},
        )

    def test_the_identity_is_of_unit_length_and_similarity_is_the_cosine(self) -> None:
        embedder = self.embedder(FakeOpenCv([3.0, 4.0]))
        other = self.embedder(FakeOpenCv([4.0, -3.0]))

        first = embedder.embed(FRAME, face_box(ROW))
        second = other.embed(FRAME, face_box(ROW))

        assert embedder.similarity(first, first) == pytest.approx(1.0)
        assert embedder.similarity(first, second) == pytest.approx(0.0)

    def test_points_that_do_not_align_are_named(self) -> None:
        with pytest.raises(FaceModelError, match="do not align"):
            self.embedder(FakeOpenCv([1.0], aligned=False)).embed(FRAME, face_box(ROW))

    def test_a_vector_with_no_direction_is_named(self) -> None:
        with pytest.raises(FaceModelError, match="no direction"):
            self.embedder(FakeOpenCv([0.0, 0.0])).embed(FRAME, face_box(ROW))


class Refusing:
    def send(self, request: Request) -> Reply:
        raise AssertionError(f"nothing may be fetched: {request.url}")


def toy_data(home: Path) -> MlData:
    """Two small weights already in the cache, so opening reads them and fetches nothing."""
    weights = []
    for name in ("yunet", "auraface"):
        body = name.encode()
        (home / f"{name}.onnx").write_bytes(body)
        url = f"https://huggingface.co/acme/{name}/resolve/0123/{name}.onnx"
        digest = hashlib.sha256(body).hexdigest()
        weights.append(
            Weight(
                name, f"{name}.onnx", url, digest, len(body), "cv2", "a test", "MIT", date.today()
            )
        )
    packages = tuple(
        Package(module, module, "a test", "MIT", date.today()) for module in ("cv2", "numpy")
    )
    return MlData(packages, tuple(weights))


class TestOpening:
    def test_without_opencv_the_install_line_comes_and_nothing_is_fetched(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setitem(sys.modules, "cv2", None)

        with pytest.raises(MissingPackageError, match="opencv-contrib-python"):
            open_face_models(WeightsCache(tmp_path, Refusing()))

        assert list(tmp_path.iterdir()) == []

    def test_the_models_come_from_the_cache_and_name_their_files_and_opencv(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        data = toy_data(tmp_path)
        yunet = FakeYunet(None)
        opencv = FakeOpenCv([1.0])
        module = SimpleNamespace(
            __version__="5.0.0", FaceDetectorYN=yunet, dnn=opencv.dnn, LMEDS=FakeOpenCv.LMEDS
        )
        monkeypatch.setitem(sys.modules, "cv2", module)

        models = open_face_models(WeightsCache(tmp_path, Refusing()), data)

        assert yunet.created[0] == str(tmp_path / "yunet.onnx")
        assert opencv.calls["read"] == (str(tmp_path / "auraface.onnx"),)
        sha = data.weight("auraface").sha256[:12]
        assert [(each.name, each.version) for each in models.method] == [
            ("yunet", f"yunet.onnx {data.weight('yunet').sha256[:12]}"),
            ("auraface", f"auraface.onnx {sha}"),
            ("opencv", "5.0.0"),
        ]

    def test_the_shipped_data_names_both_weights(self) -> None:
        assert {weight.name for weight in shipped_ml().weights} >= {"yunet", "auraface"}


class TestTheReplay:
    def test_it_finds_the_recorded_faces_and_answers_the_recorded_similarities(self) -> None:
        models = live_models()
        frame = ColourFrame(0.0, *FULL_HD, b"")

        first, second = models.detector.detect(frame)

        assert (first, second) == tuple(live_boxes(FULL_HD).values())
        a, b = (models.embedder.embed(frame, box) for box in (first, second))
        assert models.embedder.similarity(a, b) == 0.2723
        assert models.embedder.similarity(a, a) == 1.0

    def test_a_size_never_measured_is_no_answer(self) -> None:
        with pytest.raises(AssertionError, match="no face was recorded"):
            live_models().detector.detect(ColourFrame(0.0, 640, 480, b""))

    def test_the_photo_stays_out_of_the_plugin(self) -> None:
        assert not list(Path(__file__).parents[1].rglob(PHOTO.pin.file))
