"""The vocal a song's voice is heard in: a stem the user supplies, else one that htdemucs draws
from the song, only when asked; then the spans where that voice sings."""

from __future__ import annotations

import importlib
import importlib.metadata
import logging
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

import numpy as np
import numpy.typing as npt

from dvrkit.cli_io import claim, part_path, place, remove_own
from dvrkit.commands import BytesRunner, CommandError, run_captured
from dvrkit.errors import ResolveError
from dvrkit.optional import require_package
from dvrkit.song_analysis import Tool
from dvrkit.validate import require_positive
from dvrkit.vocal_activity import VoiceActivity, vocal_activity
from dvrkit.weights import WeightsCache, pinned_model, weights_dir

logger = logging.getLogger("dvrkit.vocals")

Stereo = npt.NDArray[np.float32]
VocalSource = Literal["stem", "separated"]

SEPARATION_MODEL = "htdemucs"
# Named so that a pin added by mistake still cannot run them.
REFUSED_MODELS = {
    "htdemucs_6s": "its weights are likely under a non-commercial licence (CC-BY-NC)",
}
# htdemucs is trained on stereo at 44.1 kHz; a supplied stem is decoded the same way.
RATE = 44_100
CHANNELS = 2
DECODE_TIMEOUT_S = 300.0
SEPARATING = "separating a vocal from a song"
PACKAGES = ("torch", "demucs")


class VocalsError(ResolveError):
    """No vocal could be had: the file, the model or the separation refused."""


class Separator(Protocol):
    """Draws the vocal out of a song; both are stereo at RATE, (frames, 2)."""

    @property
    def tool(self) -> Tool: ...

    def vocals(self, song: Stereo) -> Stereo: ...


SeparatorFactory = Callable[[str], Separator]


@dataclass(frozen=True)
class Vocals:
    """The spans of voice, the file they were heard in, where that file came from, and the model
    that drew it when it was separated."""

    stem: Path
    source: VocalSource
    activity: VoiceActivity
    separation: Tool | None = None


class StereoDecoder:
    """Decodes the first sound of a file with ffmpeg to stereo floats at RATE."""

    def __init__(
        self, run: BytesRunner = subprocess.run, timeout: float = DECODE_TIMEOUT_S
    ) -> None:
        self._run = run
        self._timeout = require_positive(timeout, "timeout")

    def decode(self, path: Path) -> Stereo:
        command = ["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-map", "0:a:0"]
        command += ["-ac", str(CHANNELS), "-ar", str(RATE), "-f", "f32le", "-"]
        try:
            raw = run_captured(command, self._timeout, self._run).stdout
        except CommandError as error:
            raise VocalsError(f"{path} cannot be decoded as sound: {error}") from error
        frame_bytes = 4 * CHANNELS
        if not raw or len(raw) % frame_bytes:
            raise VocalsError(f"ffmpeg wrote {len(raw)} bytes for {path}, not whole stereo frames")
        samples = np.frombuffer(raw, dtype="<f4").reshape(-1, CHANNELS).astype(np.float32)
        logger.info("decoded %s: %.3f s", path, len(samples) / RATE)
        return samples


class DemucsSeparator:
    """htdemucs from its folder in the weights cache, run on the CPU: the GPU belongs to Resolve."""

    def __init__(self, folder: Path, tool: Tool) -> None:
        self._folder = folder
        self._name = tool.name
        self._tool = tool

    @property
    def tool(self) -> Tool:
        return self._tool

    @classmethod
    def cached(cls, name: str = SEPARATION_MODEL) -> DemucsSeparator:
        """The separator of a pinned model, its packages checked before its files are fetched;
        some models never run."""
        if name in REFUSED_MODELS:
            raise VocalsError(f"{name} is never run: {REFUSED_MODELS[name]}")
        if name != SEPARATION_MODEL:
            raise VocalsError(f"the only separation model is {SEPARATION_MODEL}, not {name!r}")
        for package in PACKAGES:
            require_package(package, SEPARATING)
        model = pinned_model(name)
        (weights,) = [file for file in model.files if file.file.endswith(".safetensors")]
        tool = Tool(name, importlib.metadata.version("demucs"), weights.sha256)
        return cls(WeightsCache(weights_dir()).ensure(model), tool)

    def vocals(self, song: Stereo) -> Stereo:
        torch = require_package("torch", SEPARATING)
        demucs = require_package("demucs", SEPARATING)
        # demucs brings these; one missing is a broken install, which fails loudly here.
        apply = importlib.import_module("demucs.apply")
        hf = importlib.import_module("demucs.hf")
        yaml = importlib.import_module("yaml")
        bag = yaml.safe_load((self._folder / f"{self._name}.yaml").read_text(encoding="utf-8"))
        models = [
            hf.load_safetensors_model(self._folder / f"{sig}.safetensors") for sig in bag["models"]
        ]
        model = apply.BagOfModels(models, bag.get("weights"), bag.get("segment"))
        model.eval()
        if model.samplerate != RATE or model.audio_channels != CHANNELS:
            raise VocalsError(
                f"{self._name} wants {model.audio_channels} channels at {model.samplerate} Hz, "
                f"not {CHANNELS} at {RATE}"
            )
        logger.info("separating with %s (demucs %s) on the cpu", self._name, demucs.__version__)
        wav = torch.from_numpy(np.ascontiguousarray(song.T))
        # As demucs's own command does: the model works on a normalised mix.
        reference = wav.mean(0)
        mean, spread = reference.mean(), reference.std()
        with torch.no_grad():
            sources = apply.apply_model(model, ((wav - mean) / spread)[None], device="cpu")[0]
        vocal = sources[model.sources.index("vocals")] * spread + mean
        return np.asarray(vocal.numpy().T, dtype=np.float32)


def write_new_wav(path: Path, samples: Stereo, rate: int = RATE) -> None:
    """Writes a 32-bit float WAV under a name not in use; a file there is never replaced."""
    soundfile = require_package("soundfile", "writing the separated vocal")
    part = part_path(path)
    claim(part)
    try:
        with part.open("wb") as handle:
            soundfile.write(handle, samples, rate, format="WAV", subtype="FLOAT")
        place(part, path)
    except BaseException:
        remove_own(part)
        raise
    logger.info("wrote the separated vocal to %s", path)


def supplied_vocals(stem: Path, decoder: StereoDecoder) -> Vocals:
    """The spans of voice in a stem the user gives."""
    return Vocals(stem, "stem", vocal_activity(decoder.decode(stem), RATE))


def separated_vocals(song: Path, out: Path, decoder: StereoDecoder, separator: Separator) -> Vocals:
    """Draws the vocal from `song` into the new WAV `out`, then finds its spans of voice."""
    vocal = separator.vocals(decoder.decode(song))
    write_new_wav(out, vocal)
    return Vocals(out, "separated", vocal_activity(vocal, RATE), separator.tool)
