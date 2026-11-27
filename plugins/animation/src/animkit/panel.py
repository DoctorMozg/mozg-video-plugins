"""`animkit panel split`: a flat panel and its clean plates peeled into layers and a scene.

Plate k is the panel with its k nearest objects edited out, so each layer's matte is where one
picture differs from the next. A plate's pixels are used only inside the hole it fills, because an
edit model redraws the rest a little (2.5 to 9.3 levels of 255 in the 2026-11-20 trial).
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageFilter

from animkit.depth import DepthEstimator
from animkit.errors import AnimError

LOG = logging.getLogger(__name__)

Bools = NDArray[np.bool_]
Floats = NDArray[np.float32]

# Design values from the trial's three panels (2026-11-20, n=3), not measured optima.
DIFF_LEVEL = 40
MIN_SHARE = 0.002
GUIDE_REACH = 25
GUIDE_MARGIN = 0.08
HOLE_GROW = 12
HOLE_SOFT = 4
# Depth units between the nearest layer and the farthest pixel; 1 is the focal plane.
DEPTH_SPAN = 3.0
# A push in to this camera z keeps every layer at a scale of 1 or more, so no edge shows.
PUSH_Z = 0.15
MAX_PLATES = 4
MAX_PLANES = 4
# Labels are found on a picture this many times smaller: the speck filter needs no finer grain.
LABEL_STEP = 4
# Where a blurred edge falls to 2.3%: two blur radii out, the Gaussian's 2-sigma tail.
SPREAD_LEVEL = 0.023


class PanelError(AnimError):
    """A panel or plate that cannot be split, with the file and value at fault."""


@dataclass(frozen=True)
class SplitRequest:
    panel: Path
    plates: tuple[Path, ...]
    out: Path
    planes: int = 2
    duration_s: float = 4.0


@dataclass(frozen=True)
class Layer:
    file: str
    depth: float
    share: float


def box_count(mask: Bools, radius: int) -> NDArray[np.int64]:
    """How many set pixels lie in the (2r+1)-square around each pixel, from an integral image."""
    side = 2 * radius + 1
    padded = np.pad(mask.astype(np.int64), radius)
    total = np.pad(padded.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    height, width = mask.shape
    counts: NDArray[np.int64] = (
        total[side : side + height, side : side + width]
        - total[:height, side : side + width]
        - total[side : side + height, :width]
        + total[:height, :width]
    )
    return counts


def dilate(mask: Bools, radius: int) -> Bools:
    return mask.copy() if radius <= 0 else box_count(mask, radius) > 0


def erode(mask: Bools, radius: int) -> Bools:
    return mask.copy() if radius <= 0 else box_count(mask, radius) == (2 * radius + 1) ** 2


def spread(mask: Bools, radius: int) -> Bools:
    """A round dilation: a blur of radius/2 is above 2.3% out to about `radius` past an edge."""
    return soft(mask, radius / 2) > SPREAD_LEVEL


def opened(mask: Bools, radius: int) -> Bools:
    return dilate(erode(mask, radius), radius)


def closed(mask: Bools, radius: int) -> Bools:
    return erode(dilate(mask, radius), radius)


def labels(mask: Bools) -> NDArray[np.int64]:
    """Four-connected components, each the smallest index among its pixels plus one; 0 is unset."""
    height, width = mask.shape
    far = height * width + 1
    lab = np.where(mask, np.arange(1, far, dtype=np.int64).reshape(height, width), far)
    while True:
        padded = np.pad(lab, 1, constant_values=far)
        least = np.minimum.reduce([
            lab, padded[:-2, 1:-1], padded[2:, 1:-1], padded[1:-1, :-2], padded[1:-1, 2:]
        ])  # fmt: skip
        least = np.where(mask, least, far)
        if np.array_equal(least, lab):
            return np.where(mask, lab, 0)
        lab = least


def without_specks(mask: Bools, min_share: float = MIN_SHARE) -> Bools:
    """Drops the components under `min_share` of the frame, measured on a smaller picture."""
    height, width = mask.shape
    small = np.asarray(
        Image.fromarray(mask).resize(
            (max(1, width // LABEL_STEP), max(1, height // LABEL_STEP)), Image.Resampling.BOX
        )
    )
    lab = labels(small)
    ids, counts = np.unique(lab[lab > 0], return_counts=True)
    keep = np.isin(lab, ids[counts > min_share * small.size])
    grown = np.asarray(Image.fromarray(keep).resize((width, height), Image.Resampling.NEAREST))
    return mask & dilate(grown, LABEL_STEP)


def soft(mask: Bools, blur: float) -> Floats:
    """A matte with edges blurred by `blur` pixels, 0 to 1."""
    picture = Image.fromarray((mask * 255).astype(np.uint8))
    if blur > 0:
        picture = picture.filter(ImageFilter.GaussianBlur(blur))
    return np.asarray(picture, np.float32) / 255.0


def difference(near: Floats, far: Floats, level: int = DIFF_LEVEL) -> Bools:
    """Where the two pictures differ by more than `level` in any channel, cleaned of specks."""
    raw = np.abs(near - far).max(axis=2) > level
    return without_specks(closed(opened(raw, 2), 6))


def guided(diff: Bools, disparity: Floats) -> Bools:
    """Adds near pixels beside the difference: an object coloured like its fill shows in depth."""
    if not diff.any():
        return diff
    floor = float(np.percentile(disparity[diff], 20)) - GUIDE_MARGIN
    grown = diff | (spread(diff, GUIDE_REACH) & (disparity >= floor))
    return without_specks(closed(opened(grown, 2), 4))


def scene_depth(disparity: float, nearest: float) -> float:
    """Depth in scene units: the nearest layer on the focal plane, farther ones by disparity."""
    return round(1.0 + DEPTH_SPAN * max(0.0, nearest - disparity), 3)


class PanelSplitter:
    """Peels layers from a panel and its plates; without depth, the mattes are differences only."""

    def __init__(self, depth: DepthEstimator | None) -> None:
        self._depth = depth

    def split(self, request: SplitRequest) -> list[Layer]:
        self._check(request)
        pictures = [_read(request.panel)] + [_read(path) for path in request.plates]
        _same_size(request, pictures)
        disparity = None if self._depth is None else self._depth.estimate(_image(pictures[0]))
        layers_dir = request.out / "layers"
        layers_dir.mkdir(parents=True)
        mattes = self._mattes(request, pictures, disparity)
        nearest = 1.0 if disparity is None else float(np.median(disparity[mattes[0]]))
        layers: list[Layer] = []
        for index, matte in enumerate(mattes, start=1):
            depth = (
                1.0 + 0.5 * (index - 1)
                if disparity is None
                else scene_depth(float(np.median(disparity[matte])), nearest)
            )
            depth = max(depth, layers[-1].depth + 0.1) if layers else depth
            name = f"layers/layer{index}.png"
            _save_rgba(pictures[index - 1], soft(dilate(matte, 2), 1.5), request.out / name)
            layers.append(Layer(name, round(depth, 3), float(matte.mean())))
        holes = np.logical_or.reduce(mattes)
        behind = soft(dilate(holes, HOLE_GROW), HOLE_SOFT)[..., None]
        background = pictures[0] * (1 - behind) + pictures[-1] * behind
        layers += self._planes(request, background, nearest, layers[-1].depth)
        _write_scene(request, list(reversed(layers)), pictures[0].shape)
        for layer in layers:
            LOG.info("layer %s at depth %g, %.1f%% of the frame", layer.file, layer.depth,
                     100 * layer.share)  # fmt: skip
        return layers

    def _check(self, request: SplitRequest) -> None:
        if not 1 <= len(request.plates) <= MAX_PLATES:
            raise PanelError(f"give 1 to {MAX_PLATES} plates, got {len(request.plates)}")
        if not 1 <= request.planes <= MAX_PLANES:
            raise PanelError(f"planes must be 1 to {MAX_PLANES}, got {request.planes}")
        if not 0.5 <= request.duration_s <= 60:
            raise PanelError(f"duration must be 0.5 to 60 s, got {request.duration_s:g}")
        if request.out.exists() and any(request.out.iterdir()):
            raise PanelError(f"{request.out} is not empty; split writes into a new folder")

    def _mattes(
        self, request: SplitRequest, pictures: list[Floats], disparity: Floats | None
    ) -> list[Bools]:
        mattes: list[Bools] = []
        taken = np.zeros(pictures[0].shape[:2], bool)
        for index in range(1, len(pictures)):
            matte = difference(pictures[index - 1], pictures[index]) & ~taken
            if disparity is not None:
                matte = guided(matte, disparity) & ~taken
            if not matte.any():
                raise PanelError(
                    f"{request.plates[index - 1].name} differs from the picture before it nowhere: "
                    "the edit removed nothing, or the plates are out of order (nearest first)"
                )
            mattes.append(matte)
            taken |= matte
        return mattes

    def _planes(
        self, request: SplitRequest, background: Floats, nearest: float, last: float
    ) -> list[Layer]:
        """The background whole at the back, and nearer bands of it before it, by its own depth."""
        if self._depth is None or request.planes == 1:
            _save_rgba(background, np.ones(background.shape[:2], np.float32), request.out /
                       "layers/background.png")  # fmt: skip
            return [Layer("layers/background.png", round(last + 1.0, 3), 1.0)]
        disparity = self._depth.estimate(_image(background))
        cuts = np.quantile(disparity, np.linspace(0, 1, request.planes + 1))
        planes: list[Layer] = []
        for band in range(request.planes):
            low = float(cuts[band])
            matte = disparity >= low
            alpha = np.ones(matte.shape, np.float32) if band == 0 else soft(matte, 6)
            name = f"layers/background{band + 1}.png"
            _save_rgba(background, alpha, request.out / name)
            middle = float(np.median(disparity[(disparity >= low) & (disparity <= cuts[band + 1])]))
            depth = max(scene_depth(middle, nearest), last + 0.1 * (request.planes - band))
            planes.append(Layer(name, round(depth, 3), float(matte.mean())))
        return list(reversed(planes))


def _read(path: Path) -> Floats:
    try:
        with Image.open(path) as picture:
            return np.asarray(picture.convert("RGB"), np.float32)
    except OSError as error:
        raise PanelError(f"{path} cannot be read as a picture: {error}") from error


def _image(pixels: Floats) -> Image.Image:
    return Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8))


def _same_size(request: SplitRequest, pictures: list[Floats]) -> None:
    for path, pixels in zip(request.plates, pictures[1:], strict=True):
        if pixels.shape != pictures[0].shape:
            raise PanelError(
                f"{path.name} is {pixels.shape[1]}x{pixels.shape[0]}, the panel "
                f"{pictures[0].shape[1]}x{pictures[0].shape[0]}; a plate keeps the panel's size"
            )


def _save_rgba(rgb: Floats, alpha: Floats, out: Path) -> None:
    pixels = np.dstack([np.clip(rgb, 0, 255), np.clip(alpha, 0, 1) * 255]).astype(np.uint8)
    Image.fromarray(pixels).save(out)


def _write_scene(request: SplitRequest, layers: list[Layer], shape: tuple[int, ...]) -> None:
    # H.264 takes even sides only; a layer one pixel wider than the frame loses that pixel.
    size = [shape[1] - shape[1] % 2, shape[0] - shape[0] % 2]
    scene = {
        "scene_version": 2,
        "size": size,
        "fps": 24,
        "duration_s": request.duration_s,
        "background": "#000000",
        "parts": [
            {"id": Path(layer.file).stem, "image": layer.file, "depth": layer.depth, "z": z}
            for z, layer in enumerate(layers)
        ],
        "tracks": [
            {"part": "camera", "prop": "z", "keys": [
                {"t": 0, "v": 0}, {"t": request.duration_s, "v": PUSH_Z, "ease": "cubic-in-out"}
            ]}
        ],
    }  # fmt: skip
    path = request.out / "scene.json"
    path.write_text(json.dumps(scene, indent=2) + "\n", encoding="utf-8")
    LOG.info("scene skeleton written to %s", path)
