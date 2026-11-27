"""The sound classifier's glue: YAMNet's windows read as talk or not, and opening it."""

from __future__ import annotations

import hashlib
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import numpy
import pytest
from falkit.fetch_http import Reply, Request
from falkit.ml_packages import MissingPackageError, MlData, Package, Weight
from falkit.ml_weights import WeightsCache
from falkit.speech_models import (
    SAMPLE_RATE,
    WINDOW_S,
    SoundWindow,
    YamnetClassifier,
    open_speech_models,
)

CLIPS_MODE = "clips mode"


def category(name: str, score: float) -> SimpleNamespace:
    return SimpleNamespace(category_name=name, score=score)


class FakeYamnet:
    """MediaPipe's audio classifier, answering each window with the scores given."""

    def __init__(self, *scores: list[SimpleNamespace]) -> None:
        self.scores = scores
        self.options: dict[str, object] = {}
        self.clips: list[tuple[numpy.ndarray, int]] = []
        tasks = SimpleNamespace(
            BaseOptions=lambda model_asset_path: f"base {model_asset_path}",
            audio=SimpleNamespace(
                AudioClassifierOptions=self._options,
                RunningMode=SimpleNamespace(AUDIO_CLIPS=CLIPS_MODE),
                AudioClassifier=SimpleNamespace(create_from_options=lambda options: self),
            ),
            components=SimpleNamespace(
                containers=SimpleNamespace(AudioData=SimpleNamespace(create_from_array=self._clip))
            ),
        )
        self.module = SimpleNamespace(tasks=tasks, __version__="1.2.2")

    def _options(self, **options: object) -> dict[str, object]:
        self.options = options
        return options

    def _clip(self, wave: numpy.ndarray, rate: int) -> str:
        self.clips.append((wave, rate))
        return "clip"

    def classify(self, clip: object) -> list[SimpleNamespace]:
        return [
            SimpleNamespace(
                timestamp_ms=round(number * WINDOW_S * 1000),
                classifications=[SimpleNamespace(categories=categories)],
            )
            for number, categories in enumerate(self.scores)
        ]


def samples(seconds: float) -> bytes:
    return numpy.zeros(round(seconds * SAMPLE_RATE), numpy.int16).tobytes()


BIRDS = [category("Bird", 0.8), category("Speech", 0.1), category("Babbling", 0.05)]
BABBLE = [category("Babbling", 0.71), category("Speech", 0.6), category("Bird", 0.2)]


class TestTheWindows:
    def test_each_window_names_its_top_class_and_its_best_class_of_talk(self) -> None:
        fake = FakeYamnet(BIRDS, BABBLE)

        found = YamnetClassifier("yamnet.tflite", fake.module, numpy).windows(samples(2))  # type: ignore[arg-type]

        assert found == (
            SoundWindow(0.0, WINDOW_S, "Bird", "Speech", 0.1),
            SoundWindow(WINDOW_S, 2 * WINDOW_S, "Babbling", "Babbling", 0.71),
        )
        assert [window.talk_on_top for window in found] == [False, True]

    def test_the_last_window_ends_with_the_sound(self) -> None:
        fake = FakeYamnet(BIRDS, BIRDS, BIRDS)

        found = YamnetClassifier("yamnet.tflite", fake.module, numpy).windows(samples(2.5))  # type: ignore[arg-type]

        assert found[-1].end_s == pytest.approx(2.5)

    def test_the_clip_is_read_whole_as_floats_at_16_khz(self) -> None:
        fake = FakeYamnet(BIRDS)
        quiet = numpy.full(SAMPLE_RATE, 16384, numpy.int16).tobytes()

        YamnetClassifier("yamnet.tflite", fake.module, numpy).windows(quiet)  # type: ignore[arg-type]

        [(wave, rate)] = fake.clips
        assert (rate, float(wave[0])) == (SAMPLE_RATE, 0.5)
        assert wave.dtype == numpy.dtype(numpy.float32)
        assert fake.options["running_mode"] == CLIPS_MODE
        assert fake.options["max_results"] == -1

    def test_a_score_outside_zero_and_one_is_refused(self) -> None:
        with pytest.raises(ValueError, match="between 0 and 1"):
            SoundWindow(0.0, 1.0, "Speech", "Speech", 1.2)


class Refusing:
    def send(self, request: Request) -> Reply:
        raise AssertionError(f"nothing may be fetched: {request.url}")


def toy_data(home: Path) -> MlData:
    """One small YAMNet weight already in the cache, so opening reads it and fetches nothing."""
    body = b"yamnet"
    (home / "yamnet.tflite").write_bytes(body)
    weight = Weight(
        "yamnet",
        "yamnet.tflite",
        "https://storage.googleapis.com/acme/yamnet.tflite",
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

        with pytest.raises(MissingPackageError, match=r"falkit measure speech needs .* mediapipe"):
            open_speech_models(WeightsCache(tmp_path, Refusing()))

        assert list(tmp_path.iterdir()) == []

    def test_the_model_comes_from_the_cache_and_names_its_file_and_mediapipe(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        data = toy_data(tmp_path)
        fake = FakeYamnet()
        monkeypatch.setitem(sys.modules, "mediapipe", fake.module)

        models = open_speech_models(WeightsCache(tmp_path, Refusing()), data)

        assert fake.options["base_options"] == f"base {tmp_path / 'yamnet.tflite'}"
        sha = data.weight("yamnet").sha256[:12]
        assert [(each.name, each.version) for each in models.method] == [
            ("yamnet", f"yamnet.tflite {sha}"),
            ("mediapipe", "1.2.2"),
        ]
