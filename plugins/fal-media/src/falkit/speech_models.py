"""Which sounds each second of a take holds: YAMNet on MediaPipe's audio classifier, imported
only here."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from types import ModuleType
from typing import Protocol

from falkit.metrics_file import Method
from falkit.ml_packages import MlData, require, shipped_ml
from falkit.ml_weights import WeightsCache

LOG = logging.getLogger(__name__)

PURPOSE = "falkit measure speech"
SAMPLE_RATE = 16_000
# YAMNet reads 15,600 samples at a time, 0.975 s at 16 kHz (the model's input shape).
WINDOW_S = 0.975
# The AudioSet classes of talk, from YAMNet's label list; singing, shouts and laughter stay out.
SPEECH_CLASSES = frozenset(
    {
        "Speech",
        "Child speech, kid speaking",
        "Conversation",
        "Narration, monologue",
        "Babbling",
        "Whispering",
    }
)


@dataclass(frozen=True)
class SoundWindow:
    """One window of sound: the class that scored highest, and the best class of talk."""

    start_s: float
    end_s: float
    top: str
    speech: str
    speech_score: float

    def __post_init__(self) -> None:
        if not (math.isfinite(self.start_s) and 0 <= self.start_s < self.end_s):
            raise ValueError(f"a window runs forward from 0 s or later, got {self!r}")
        if not 0 <= self.speech_score <= 1:
            raise ValueError(f"a score lies between 0 and 1, got {self.speech_score!r}")

    @property
    def talk_on_top(self) -> bool:
        return self.top in SPEECH_CLASSES


class SoundClassifier(Protocol):
    def windows(self, samples: bytes) -> tuple[SoundWindow, ...]:
        """The windows of 16-bit mono samples at 16 kHz, in order."""


@dataclass(frozen=True)
class SpeechModels:
    classifier: SoundClassifier
    method: tuple[Method, ...]


class YamnetClassifier:
    """YAMNet over a whole clip, its windows laid end to end as MediaPipe reads a clip."""

    def __init__(self, model: str, mediapipe: ModuleType, numpy: ModuleType) -> None:
        self._mediapipe = mediapipe
        self._numpy = numpy
        audio = mediapipe.tasks.audio
        options = audio.AudioClassifierOptions(
            base_options=mediapipe.tasks.BaseOptions(model_asset_path=model),
            running_mode=audio.RunningMode.AUDIO_CLIPS,
            max_results=-1,
        )
        self._classifier = audio.AudioClassifier.create_from_options(options)

    def windows(self, samples: bytes) -> tuple[SoundWindow, ...]:
        numpy = self._numpy
        wave = numpy.frombuffer(samples, numpy.int16).astype(numpy.float32) / 32768.0
        length_s = len(wave) / SAMPLE_RATE
        clip = self._mediapipe.tasks.components.containers.AudioData.create_from_array(
            wave, SAMPLE_RATE
        )
        found = []
        for result in self._classifier.classify(clip):
            start = result.timestamp_ms / 1000
            if start >= length_s:
                continue
            categories = result.classifications[0].categories
            top = max(categories, key=lambda each: each.score)
            talk = max(
                (each for each in categories if each.category_name in SPEECH_CLASSES),
                key=lambda each: each.score,
            )
            end = min(start + WINDOW_S, length_s)
            score = min(1.0, max(0.0, float(talk.score)))
            found.append(SoundWindow(start, end, top.category_name, talk.category_name, score))
        return tuple(found)


def open_speech_models(cache: WeightsCache, data: MlData | None = None) -> SpeechModels:
    """YAMNet, its packages imported first so a missing one fetches nothing."""
    mediapipe = require("mediapipe", PURPOSE, data)
    numpy = require("numpy", PURPOSE, data)
    listed = shipped_ml() if data is None else data
    weight = listed.weight("yamnet")
    classifier = YamnetClassifier(str(cache.ensure(weight)), mediapipe, numpy)
    LOG.info("sound classifier ready on MediaPipe %s", mediapipe.__version__)
    method = (
        Method("yamnet", f"{weight.file} {weight.sha256[:12]}"),
        Method("mediapipe", str(mediapipe.__version__)),
    )
    return SpeechModels(classifier, method)
