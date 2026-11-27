"""Word timestamps from faster-whisper: GPU first, CPU int8 when the CUDA libraries are missing.
The package is imported only here, and only when a command runs, so no other command needs it."""

from __future__ import annotations

import ctypes
import importlib
import logging
import re
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any, Protocol, cast

from ffkit.captionwords import Word
from ffkit.errors import DependencyError, FfkitError

LOG = logging.getLogger(__name__)

DEFAULT_MODEL = "auto"
# Measured on 165 s of speech (see references/captions.md): large-v3 is far more accurate
# and takes 2.7 s per speech minute on the GPU but about 100 s on a busy CPU; small takes 5 s.
GPU_MODEL = "large-v3"
CPU_MODEL = "small"
GPU_TYPE = "float16"
CPU_TYPE = "int8"
CUDA_LIBRARY = "libcublas.so.12"
_MISSING_LIBRARY = re.compile(r"Library (lib[\w.+-]+\.so[\d.]*) is not found or cannot be loaded")


class TranscribeError(FfkitError):
    """The speech could not be transcribed; the message says why and what to try."""


@dataclass(frozen=True)
class Transcript:
    words: list[Word]
    language: str
    model: str
    device: str
    compute_type: str
    duration_s: float


def need_whisper() -> ModuleType:
    try:
        return importlib.import_module("faster_whisper")
    except ModuleNotFoundError as error:
        if error.name != "faster_whisper":
            raise
        raise DependencyError(
            "faster-whisper is not installed, but ffkit captions needs it; install it with: "
            f"{sys.executable} -m pip install faster-whisper "
            "(a --user install is not seen: ffkit runs python3 -I)"
        ) from error


def cuda_device_count() -> int:
    try:
        ctranslate2 = importlib.import_module("ctranslate2")
    except ModuleNotFoundError:
        return 0
    return int(ctranslate2.get_cuda_device_count())


def cuda_library_loads(name: str = CUDA_LIBRARY) -> bool:
    try:
        ctypes.CDLL(name)
    except OSError:
        return False
    return True


def missing_library(error: BaseException) -> str | None:
    """The shared library a CUDA failure names, or None for any other error."""
    match = _MISSING_LIBRARY.search(str(error))
    return match.group(1) if match else None


class Model(Protocol):
    def transcribe(self, audio: str, **options: object) -> tuple[Iterable[Any], Any]: ...


class WhisperPackage(Protocol):
    """The part of the faster_whisper module used here; tests pass a fake."""

    @property
    def WhisperModel(self) -> Callable[..., Model]: ...


class Transcriber:
    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        language: str | None = None,
        *,
        download: bool = False,
        whisper: WhisperPackage | None = None,
        cuda_devices: Callable[[], int] | None = None,
    ) -> None:
        self.model, self.language, self._download = model, language, download
        self._whisper = whisper
        self._cuda_devices = cuda_devices or cuda_device_count

    def transcribe(self, media: Path) -> Transcript:
        whisper = self._whisper or cast(WhisperPackage, need_whisper())
        if self._cuda_devices() > 0:
            try:
                return self._run(whisper, media, "cuda", GPU_TYPE, self._chosen(GPU_MODEL))
            except RuntimeError as error:
                library = missing_library(error)
                if library is None:
                    raise
                LOG.warning(
                    "GPU transcription is off: %s is missing, so the run falls back to the CPU "
                    "(int8, slower); install the CUDA 12 cuBLAS runtime to use the GPU "
                    "(python3 -m pip install nvidia-cublas-cu12, folder on LD_LIBRARY_PATH)",
                    library,
                )
        else:
            LOG.info("no CUDA device is visible; transcribing on the CPU (int8)")
        return self._run(whisper, media, "cpu", CPU_TYPE, self._chosen(CPU_MODEL))

    def _chosen(self, automatic: str) -> str:
        return automatic if self.model == DEFAULT_MODEL else self.model

    def _run(
        self, whisper: WhisperPackage, media: Path, device: str, compute_type: str, name: str
    ) -> Transcript:
        try:
            model = whisper.WhisperModel(
                name,
                device=device,
                compute_type=compute_type,
                local_files_only=not self._download,
            )
        except FileNotFoundError as error:
            if self._download:
                raise
            raise TranscribeError(
                f"the model {name!r} is not in the local cache, and ffkit does not download "
                "unasked; pass --download-model once to fetch it from Hugging Face"
            ) from error
        LOG.info("transcribing %s with %s on %s (%s)", media, name, device, compute_type)
        segments, info = model.transcribe(
            str(media), language=self.language, word_timestamps=True, vad_filter=True
        )
        words = [
            Word(each.word.strip(), float(each.start), float(each.end), float(each.probability))
            for segment in segments
            for each in (segment.words or [])
            if each.word.strip()
        ]
        return Transcript(words, info.language, name, device, compute_type, float(info.duration))
