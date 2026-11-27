"""Relative depth of a picture with Depth Anything V2 Small on onnxruntime: nearer is higher.

The steps follow the model's own preprocessor_config.json (commit 4472b736): the side nearer its
scale to 518 sets the scale, both sides round to a multiple of 14, bicubic, ImageNet mean and std.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from animkit.errors import AnimError
from animkit.weights import WeightsCache, pinned_model, weights_dir

LOG = logging.getLogger(__name__)

MODEL = "depth-anything-v2-small"
MODEL_FILE = "model.onnx"
TARGET_SIDE = 518
MULTIPLE = 14
MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)
# A flat picture has no depth to tell apart; below this spread the map is all zeros, not noise.
FLAT_SPREAD = 1e-6

Floats = NDArray[np.float32]


class DepthError(AnimError):
    """The model or its runtime is missing, or a picture cannot be read."""


class Network(Protocol):
    """One run of the model: NCHW float pixels in, (1, h, w) relative disparity out."""

    def __call__(self, pixels: Floats) -> Floats: ...


def model_size(width: int, height: int) -> tuple[int, int]:
    """The size the model sees: the scale nearer 1 of the two, each side a multiple of 14."""
    if width <= 0 or height <= 0:
        raise DepthError(f"a picture of {width}x{height} has no pixels")
    scale_w, scale_h = TARGET_SIDE / width, TARGET_SIDE / height
    scale = scale_w if abs(1 - scale_w) < abs(1 - scale_h) else scale_h
    return _multiple(width * scale), _multiple(height * scale)


def _multiple(side: float) -> int:
    return max(MULTIPLE, round(side / MULTIPLE) * MULTIPLE)


def model_input(rgb: Image.Image) -> Floats:
    """The picture as the network reads it: resized, scaled to 0..1, normalised, NCHW."""
    resized = rgb.convert("RGB").resize(model_size(*rgb.size), Image.Resampling.BICUBIC)
    pixels = (np.asarray(resized, np.float32) / 255.0 - MEAN) / STD
    return pixels.transpose(2, 0, 1)[None].astype(np.float32)


def disparity(raw: Floats, size: tuple[int, int]) -> Floats:
    """The network's output at the picture's size, 0 the farthest and 1 the nearest."""
    plane = Image.fromarray(np.asarray(raw, np.float32).reshape(raw.shape[-2:]), mode="F")
    grown = np.asarray(plane.resize(size, Image.Resampling.BICUBIC), np.float32)
    low, high = float(grown.min()), float(grown.max())
    if high - low < FLAT_SPREAD:
        return np.zeros_like(grown)
    return ((grown - low) / (high - low)).astype(np.float32)


class DepthEstimator:
    """Depth for any number of pictures from one loaded network."""

    def __init__(self, network: Network) -> None:
        self._network = network

    @classmethod
    def from_cache(cls, cache: Callable[[], WeightsCache] | None = None) -> DepthEstimator:
        """Loads the pinned model from the weights cache; it is fetched only by a doctor run."""
        try:
            import onnxruntime  # optional: only depth needs it
        except ImportError:
            raise DepthError(
                "onnxruntime is not installed, but animkit depth needs it; install it with: "
                f"{sys.executable} -m pip install onnxruntime"
            ) from None
        shelf = (cache or (lambda: WeightsCache(weights_dir())))()
        model = pinned_model(MODEL)
        looks = shelf.look(model, hashed=False)
        if any(look.state != "present" for look in looks):
            raise DepthError(
                f"the model {MODEL} is not in {looks[0].path.parent}; fetch it once with "
                f"`animkit doctor --fetch {MODEL}` ({model.total_bytes / 1e6:.0f} MB)"
            )
        path = shelf.ensure(model) / MODEL_FILE
        session = onnxruntime.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        name = session.get_inputs()[0].name
        LOG.info("depth model %s loaded from %s", MODEL, path)

        def run(pixels: Floats) -> Floats:
            output: Floats = session.run(None, {name: pixels})[0]
            return output

        return cls(run)

    def estimate(self, picture: Image.Image) -> Floats:
        """Relative disparity at the picture's own size: 0 the farthest pixel, 1 the nearest."""
        return disparity(self._network(model_input(picture)), picture.size)

    def estimate_file(self, path: Path) -> Floats:
        try:
            with Image.open(path) as picture:
                return self.estimate(picture.convert("RGB"))
        except OSError as error:
            raise DepthError(f"{path} cannot be read as a picture: {error}") from error


def save_depth(depth: Floats, out: Path) -> None:
    """A 16-bit grey PNG, white the nearest; never over an existing file."""
    if out.exists():
        raise DepthError(f"{out} exists; depth writes a new file and never overwrites one")
    if out.suffix.lower() != ".png":
        raise DepthError(f"the depth map is a .png, got {out.name}")
    Image.fromarray(np.round(np.clip(depth, 0, 1) * 65535).astype(np.uint16)).save(out)
