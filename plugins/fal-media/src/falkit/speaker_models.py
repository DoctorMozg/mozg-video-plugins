"""Whose voice a sound is: speechbrain's ECAPA speaker embedding, imported only here.

Two sounds are compared by the cosine of their embeddings, the way the model's card verifies a
speaker. The card gives no threshold, so the value is shown and nothing decides from it.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Protocol
from urllib.parse import urlsplit

from falkit.audio_envelope import SAMPLE_RATE
from falkit.errors import FalError
from falkit.metrics_file import Method
from falkit.ml_packages import MlData, Weight, require, shipped_ml
from falkit.ml_weights import WeightsCache
from falkit.text import quoted
from falkit.validate import is_sha256

LOG = logging.getLogger(__name__)

PURPOSE = "falkit measure sound --speaker"
REPOSITORY = "speechbrain/spkrec-ecapa-voxceleb"
# The hyperparameters first: speechbrain reads them from the folder, then the files they name.
FILES = ("ecapa_hyperparams", "ecapa_embedding", "ecapa_norm", "ecapa_classifier", "ecapa_labels")
SAMPLE_BYTES = 2
_FULL_SCALE = 32768
_REVISION_SHOWN = 8


class SpeakerModelError(FalError):
    """The speaker model's files do not fit together, or it gave a value that is no cosine."""


@dataclass(frozen=True)
class Speech:
    """Sound read from one file: 16-bit little-endian mono samples at 16 kHz, and the file's
    sha256, which tells the sound's source apart."""

    sha256: str
    samples: bytes

    def __post_init__(self) -> None:
        if not is_sha256(self.sha256):
            raise ValueError(f"sha256 must be 64 hex digits, got {quoted(self.sha256)}")
        if not self.samples or len(self.samples) % SAMPLE_BYTES:
            raise ValueError(f"samples must be whole 16-bit samples, got {len(self.samples)} bytes")

    @property
    def seconds(self) -> float:
        return len(self.samples) / SAMPLE_BYTES / SAMPLE_RATE


class SpeakerModel(Protocol):
    def similarity(self, speech: Speech, reference: Speech) -> float:
        """The cosine of the two sounds' speaker embeddings, from -1 to 1."""


@dataclass(frozen=True)
class SpeakerModels:
    model: SpeakerModel
    method: tuple[Method, ...]


@dataclass(frozen=True)
class EcapaPackages:
    torch: ModuleType
    speaker: ModuleType
    fetching: ModuleType


class EcapaSpeakers:
    """speechbrain's EncoderClassifier on the CPU, read from one folder; each sound is embedded
    whole."""

    def __init__(self, folder: Path, hparams_file: str, packages: EcapaPackages) -> None:
        self._torch = packages.torch
        self._classifier = packages.speaker.EncoderClassifier.from_hparams(
            source=str(folder),
            hparams_file=hparams_file,
            savedir=None,
            # The hyperparameters name the hub repository as the place of the other four files.
            overrides={"pretrained_path": str(folder)},
            fetch_config=packages.fetching.FetchConfig(allow_network=False),
            run_opts={"device": "cpu"},
        )

    def similarity(self, speech: Speech, reference: Speech) -> float:
        torch = self._torch
        cosine = torch.nn.functional.cosine_similarity(
            self._embed(speech), self._embed(reference), dim=-1
        )
        value = float(cosine.item())
        if not math.isfinite(value) or not -1.0 <= value <= 1.0:
            raise SpeakerModelError(f"the speaker model gave a cosine of {value}")
        return value

    def _embed(self, speech: Speech) -> object:
        torch = self._torch
        # frombuffer needs a buffer it may write to, and the samples are immutable bytes.
        wave = torch.frombuffer(bytearray(speech.samples), dtype=torch.int16)
        with torch.inference_mode():
            batch = (wave.to(torch.float32) / _FULL_SCALE).unsqueeze(0)
            return self._classifier.encode_batch(batch).reshape(-1)


def revision_of(weights: Sequence[Weight]) -> str:
    """The one commit of the model's repository that every file is pinned at."""
    found = set()
    for weight in weights:
        parts = urlsplit(weight.url).path.strip("/").split("/")
        if (
            parts[:-3] != REPOSITORY.split("/")
            or parts[-3] != "resolve"
            or parts[-1] != weight.file
        ):
            raise SpeakerModelError(
                f"{weight.name} is not pinned in {REPOSITORY} under its own name: {weight.url}"
            )
        found.add(parts[-2])
    if len(found) != 1:
        raise SpeakerModelError(
            f"the files of {REPOSITORY} must share one commit, got {', '.join(sorted(found))}"
        )
    return found.pop()


def open_speaker_models(cache: WeightsCache, data: MlData | None = None) -> SpeakerModels:
    """ECAPA from the weights cache, its packages imported first so a missing one fetches nothing.

    speechbrain reads the files where the cache keeps them and is told not to reach the hub.
    """
    torch = require("torch", PURPOSE, data)
    require("torchaudio", PURPOSE, data)
    speechbrain = require("speechbrain", PURPOSE, data)
    speaker = require("speechbrain.inference.speaker", PURPOSE, data)
    fetching = require("speechbrain.utils.fetching", PURPOSE, data)
    listed = shipped_ml() if data is None else data
    weights = [listed.weight(name) for name in FILES]
    revision = revision_of(weights)
    paths = [cache.ensure(weight) for weight in weights]
    folder = _one_folder(paths)
    packages = EcapaPackages(torch, speaker, fetching)
    model = EcapaSpeakers(folder, weights[0].file, packages)
    LOG.info(
        "speaker model %s at %s ready on speechbrain %s",
        REPOSITORY,
        revision,
        speechbrain.__version__,
    )
    method = (
        Method(REPOSITORY, revision[:_REVISION_SHOWN]),
        Method("speechbrain", str(speechbrain.__version__)),
        Method("torch", str(torch.__version__)),
    )
    return SpeakerModels(model, method)


def _one_folder(paths: Sequence[Path]) -> Path:
    folders = {path.parent for path in paths}
    if len(folders) != 1:
        raise SpeakerModelError(f"the speaker model's files lie in {len(folders)} folders")
    return folders.pop()
