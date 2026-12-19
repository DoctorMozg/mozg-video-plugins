"""Raster art to parts: PSD layers and PNG files traced to SVG paths by vtracer, with each
joint's pivot at the centre of the pixels a child shares with its parent."""

from __future__ import annotations

import io
import logging
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import vtracer  # type: ignore[import-untyped]  # ships a .pyi but no py.typed marker
from numpy.typing import NDArray
from PIL import Image
from psd_tools import PSDImage
from psd_tools.api.layers import Group, Layer

from animkit.errors import AnimError
from animkit.importer import SWAPS_SUFFIX, Draft, ImportOptions, assemble, is_pivot_name, part_id

LOG = logging.getLogger(__name__)

Mask = NDArray[np.bool_]
# Pixels at least this opaque count as the part; softer edges would trace as a halo.
SOLID_ALPHA = 128
# Image models dither a flat key, so near colours count as key too (RGB distance, design value).
KEY_DISTANCE = 60
# How far a part sheet is asked to reach into its parent (the 40 px of the sheet prompt); overlap
# deeper than this from the part's own exposed art is a contaminated sheet, not the joint.
JOINT_EXTENSION = 40
# A sheet whose border measures farther than this from the key was not painted on it (a wrong
# --key or an uncleared ground); clearing it would eat green parts, so the import stops.
KEY_REFUSE_DISTANCE = 100
_KEY = re.compile(r"^#([0-9a-fA-F]{6})$")
_COLOUR = re.compile(r"^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_TRACED = re.compile(
    r'<path d="(?P<d>[^"]*)" fill="(?P<fill>#[0-9A-Fa-f]{6})"'
    r'(?: transform="translate\((?P<x>-?[\d.]+),(?P<y>-?[\d.]+)\)")?\s*/>'
)
_PATH_TOKEN = re.compile(r"[A-Za-z]|-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_ORDER = re.compile(r"^\d+[_\- ]+")
# Palette art is traced at twice its size, where a 1 to 2 px pen stroke comes apart from its
# neighbours; at 1x the tracer merged an ink drawing's hatching into blobs (2026-11-19).
PALETTE_SUPERSAMPLE = 2
# Specks under this many pixels at the traced size are dropped; hatching is larger there.
PALETTE_SPECKLE = 2
# sRGB D65 to XYZ, for the CIELAB distance the palette snaps by.
_XYZ = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
_WHITE = np.array([0.95047, 1.0, 1.08883])
# Character Animator marks independent groups with a leading +; the name is what follows.
_INDEPENDENT = "+"


@dataclass
class _Canvas:
    """The drafts in paint order and the solid pixels of each, on the full page."""

    size: tuple[int, int]
    palette: Palette | None = None
    drafts: list[Draft] = field(default_factory=list)
    masks: dict[str, Mask] = field(default_factory=dict)

    def blank(self) -> Mask:
        return np.zeros((self.size[1], self.size[0]), dtype=np.bool_)

    def add(self, draft: Draft, image: Image.Image, at: tuple[int, int]) -> None:
        draft.art.append(trace(image, at, self.palette))
        mask = self.masks.setdefault(draft.id, self.blank())
        _paste(mask, solid(image), at)

    def place_pivots(self) -> None:
        for draft in self.drafts:
            if draft.pivot is None and draft.parent is not None:
                draft.pivot = joint(
                    self.masks.get(draft.id, self.blank()),
                    self.masks.get(draft.parent, self.blank()),
                )


class PsdImporter:
    """Groups become parts with their pixel layers as art; a top-level layer is a part itself."""

    def scene(self, source: Path, options: ImportOptions) -> dict[str, object]:
        try:
            psd = PSDImage.open(source)
        except (OSError, ValueError) as error:
            raise AnimError(f"{source} cannot be read as PSD: {error}") from error
        canvas = _Canvas((psd.width, psd.height))
        for layer in psd:
            self._walk(layer, None, canvas)
        canvas.place_pivots()
        return assemble(canvas.drafts, canvas.size, options, source)

    def _walk(self, layer: Layer, owner: Draft | None, canvas: _Canvas) -> None:
        if not layer.visible:
            LOG.info("skipped hidden layer %s", layer.name)
            return
        name = layer.name.strip().removeprefix(_INDEPENDENT).strip()
        if owner is not None and is_pivot_name(name):
            left, top, right, bottom = layer.bbox
            owner.pivot = ((left + right) / 2, (top + bottom) / 2)
            return
        if isinstance(layer, Group):
            swapping = name.endswith(SWAPS_SUFFIX)
            draft = Draft(
                part_id(name.removesuffix(SWAPS_SUFFIX)), None if owner is None else owner.id
            )
            canvas.drafts.append(draft)
            for child in layer:
                if swapping and not is_pivot_name(child.name):
                    label = child.name.strip().removeprefix(f"{draft.id}_")
                    draft.swaps[label] = "".join(self._pixels(c) for c in _leaves(child))
                    _paste(canvas.masks.setdefault(draft.id, canvas.blank()), *self._solid(child))
                else:
                    self._walk(child, draft, canvas)
            return
        if owner is None:
            owner = Draft(part_id(name), None)
            canvas.drafts.append(owner)
        image = _layer_image(layer)
        canvas.add(owner, image, (layer.left, layer.top))

    @staticmethod
    def _pixels(layer: Layer) -> str:
        return trace(_layer_image(layer), (layer.left, layer.top))

    @staticmethod
    def _solid(layer: Layer) -> tuple[Mask, tuple[int, int]]:
        """The solid pixels of a drawing, which may be one layer or a group of them."""
        if not layer.is_group():
            return solid(_layer_image(layer)), (layer.left, layer.top)
        image = layer.composite()
        if image is None:
            raise AnimError(f"drawing {layer.name} has no pixels")
        return solid(image), (layer.left, layer.top)


@dataclass(frozen=True)
class ChromaKey:
    """The flat colour an image model painted around a part: it and its blended rim go transparent,
    and the key's tint is taken out of the colours that stay."""

    rgb: tuple[int, int, int]

    @classmethod
    def parse(cls, text: str) -> ChromaKey:
        match = _KEY.match(text.strip())
        if match is None:
            raise AnimError(f"a key is a colour such as #00ff00, got {text!r}")
        value = int(match.group(1), 16)
        return cls((value >> 16 & 255, value >> 8 & 255, value & 255))

    def apply(self, image: Image.Image) -> Image.Image:
        rgba = np.asarray(image.convert("RGBA")).copy()
        distance = np.linalg.norm(rgba[:, :, :3].astype(np.int32) - np.array(self.rgb), axis=2)
        kept = (distance > self._tolerance(rgba[:, :, :3])) & (rgba[:, :, 3] >= SOLID_ALPHA)
        # One pixel in from the edge, the part and the key blend; that rim would trace as a halo.
        inner = kept.copy()
        inner[1:, :] &= kept[:-1, :]
        inner[:-1, :] &= kept[1:, :]
        inner[:, 1:] &= kept[:, :-1]
        inner[:, :-1] &= kept[:, 1:]
        rgba[:, :, 3] = np.where(inner, 255, 0)
        # Despill: an outline blended with the key leans to the key's channel; cap that channel
        # at the larger of the other two, so a green-tinted outline turns dark again.
        lead = int(np.argmax(self.rgb))
        others = [channel for channel in range(3) if channel != lead]
        rgba[:, :, lead] = np.minimum(rgba[:, :, lead], rgba[:, :, others].max(axis=2))
        return Image.fromarray(rgba, "RGBA")

    def _tolerance(self, pixels: NDArray[np.uint8]) -> int:
        """KEY_DISTANCE, widened to cover a ground that drifted off the key and carries noise.
        The ground is the median of the page's border, so a touching part does not move it."""
        border = np.concatenate([pixels[0], pixels[-1], pixels[:, 0], pixels[:, -1]]).astype(
            np.float64
        )
        ground = np.median(border, axis=0)
        offset = float(np.linalg.norm(ground - np.array(self.rgb)))
        if offset > KEY_REFUSE_DISTANCE:
            raise AnimError(
                f"the ground measures ({ground[0]:.0f}, {ground[1]:.0f}, {ground[2]:.0f}), "
                f"{offset:.0f} levels from the key #{bytes(self.rgb).hex()}; pass the ground's "
                "colour as --key or redraw the sheet on the key"
            )
        deviation = np.linalg.norm(border - ground, axis=1)
        noise = deviation[deviation <= KEY_DISTANCE]
        # A border with no pixel near its median has no measurable noise, only the offset.
        spread = float(np.percentile(noise, 99)) if noise.size else 0.0
        tolerance = max(KEY_DISTANCE, math.ceil(offset + spread))
        if tolerance > KEY_DISTANCE:
            LOG.warning(
                "ground (%.0f, %.0f, %.0f) is %.0f levels off the key; tolerance widened to %d",
                *ground, offset, tolerance,
            )  # fmt: skip
        return tolerance


@dataclass(frozen=True)
class Palette:
    """The film's colours. Each solid pixel takes the one nearest by CIELAB distance, so a muted
    shade goes to the ink or paper it looks like, not to a saturated colour near it in RGB."""

    rgb: tuple[tuple[int, int, int], ...]

    @classmethod
    def parse(cls, text: str) -> Palette:
        colours = [colour.strip() for colour in text.split(",") if colour.strip()]
        if not colours:
            raise AnimError(f"a palette lists colours such as #2d3142,#fff, got {text!r}")
        return cls(tuple(_rgb(colour) for colour in colours))

    def indices(self, pixels: NDArray[np.uint8]) -> NDArray[np.intp]:
        """The index of the nearest palette colour for each pixel of an H x W x 3 array."""
        lab = _lab(pixels)
        best = np.full(lab.shape[:2], np.inf)
        index = np.zeros(lab.shape[:2], dtype=np.intp)
        # One colour at a time keeps memory at one page, not one page per colour.
        for position, colour in enumerate(_lab(np.array([self.rgb], dtype=np.uint8))[0]):
            distance = ((lab - colour) ** 2).sum(axis=2)
            closer = distance < best
            best[closer] = distance[closer]
            index[closer] = position
        return index

    def hex(self, position: int) -> str:
        return "#{:02x}{:02x}{:02x}".format(*self.rgb[position])


class PngImporter:
    """One PNG is one part; a folder gives a part per file and a drawing per file of NAME_swaps/.
    Files carry no hierarchy, so `parents` names each child's parent; `key` clears a flat
    background that an image model painted around each part; `palette` flattens the colours."""

    def __init__(
        self,
        parents: Mapping[str, str] | None = None,
        key: ChromaKey | None = None,
        palette: Palette | None = None,
    ) -> None:
        self._parents = dict(parents or {})
        self._key = key
        self._palette = palette

    def scene(self, source: Path, options: ImportOptions) -> dict[str, object]:
        files = [source] if source.is_file() else sorted(source.glob("*.png"))
        swap_folders = [] if source.is_file() else sorted(source.glob(f"*{SWAPS_SUFFIX}"))
        images = {path: self._open(path) for path in files}
        for folder in swap_folders:
            images.update({path: self._open(path) for path in sorted(folder.glob("*.png"))})
        sizes = {image.size for image in images.values()}
        if len(sizes) > 1:
            raise AnimError(
                f"{source}: the PNG files differ in size, {sorted(sizes)}; draw them on one page"
            )
        canvas = _Canvas(sizes.pop() if sizes else (2, 2), self._palette)
        for path in files:
            draft = Draft(part_id(_ORDER.sub("", path.stem)), None)
            canvas.drafts.append(draft)
            canvas.add(draft, images[path], (0, 0))
        for folder in swap_folders:
            draft = Draft(part_id(_ORDER.sub("", folder.name.removesuffix(SWAPS_SUFFIX))), None)
            for path in sorted(folder.glob("*.png")):
                draft.swaps[path.stem] = trace(images[path], (0, 0), self._palette)
            canvas.drafts.append(draft)
        self._hang(canvas, source)
        canvas.place_pivots()
        return assemble(canvas.drafts, canvas.size, options, source)

    def _open(self, path: Path) -> Image.Image:
        image = _open_png(path)
        if self._key is None:
            return image
        try:
            return self._key.apply(image)
        except AnimError as error:
            raise AnimError(f"{path}: {error}") from error

    def _hang(self, canvas: _Canvas, source: Path) -> None:
        by_id = {draft.id: draft for draft in canvas.drafts}
        unknown = sorted({n for pair in self._parents.items() for n in pair} - set(by_id))
        if unknown:
            raise AnimError(
                f"{source} has no part {', '.join(unknown)}; its parts are {', '.join(by_id)}"
            )
        for child, parent in self._parents.items():
            LOG.info("hung %s on %s", child, parent)
            by_id[child].parent = parent


def _trace_svg(image: Image.Image, mode: str, speckle: int) -> str:
    # vtracer 0.6.15 crashes on Python 3.14 with pixel lists or keyword arguments.
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", compress_level=0)
    svg: str = vtracer.convert_raw_image_to_svg(
        buffer.getvalue(),
        "png",
        mode,
        "stacked",
        "spline",
        speckle,
        None,
        None,
        None,
        None,
        None,
        None,
        2,
    )
    return svg


def trace(image: Image.Image, at: tuple[int, int], palette: Palette | None = None) -> str:
    """Flat-colour SVG paths of the image's solid pixels, in page coordinates."""
    if palette is not None:
        return _trace_palette(image, at, palette)
    rgba = image.convert("RGBA")
    alpha = np.asarray(rgba)[:, :, 3]
    # Hard alpha keeps vtracer from tracing antialiased edges as separate rings.
    rgba.putalpha(Image.fromarray(np.where(alpha >= SOLID_ALPHA, 255, 0).astype(np.uint8)))
    svg = _trace_svg(rgba, "color", 4)
    paths = []
    for match in _TRACED.finditer(svg):
        dx = at[0] + float(match.group("x") or 0)
        dy = at[1] + float(match.group("y") or 0)
        d, fill = _shifted(match.group("d"), dx, dy), match.group("fill").lower()
        paths.append(f'<path d="{d}" fill="{fill}"/>')
    return "".join(paths)


def _trace_palette(image: Image.Image, at: tuple[int, int], palette: Palette) -> str:
    """One binary trace per palette colour: the largest as the whole silhouette, the others on top,
    larger first, so neighbours meet without a seam and thin strokes are not merged away."""
    size = (image.width * PALETTE_SUPERSAMPLE, image.height * PALETTE_SUPERSAMPLE)
    # Premultiplied, so the key colour under transparent pixels does not bleed into the edges.
    big = np.asarray(image.convert("RGBa").resize(size, Image.Resampling.LANCZOS).convert("RGBA"))
    shape = big[:, :, 3] >= SOLID_ALPHA
    index = palette.indices(big[:, :, :3])
    areas = {p: int((shape & (index == p)).sum()) for p in range(len(palette.rgb))}
    order = sorted((p for p, area in areas.items() if area), key=lambda p: -areas[p])
    if not order:
        return ""
    layers = [(order[0], shape), *((p, shape & (index == p)) for p in order[1:])]
    LOG.info("traced %d palette layer(s) at %dx", len(layers), PALETTE_SUPERSAMPLE)
    return "".join(_binary_paths(mask, palette.hex(p), at) for p, mask in layers)


def _binary_paths(mask: Mask, fill: str, at: tuple[int, int]) -> str:
    pixels = Image.fromarray(np.where(mask, 0, 255).astype(np.uint8), "L").convert("RGBA")
    svg = _trace_svg(pixels, "binary", PALETTE_SPECKLE)
    scale = 1 / PALETTE_SUPERSAMPLE
    paths = []
    for match in _TRACED.finditer(svg):
        dx = at[0] + float(match.group("x") or 0) * scale
        dy = at[1] + float(match.group("y") or 0) * scale
        paths.append(f'<path d="{_shifted(match.group("d"), dx, dy, scale)}" fill="{fill}"/>')
    return "".join(paths)


def solid(image: Image.Image) -> Mask:
    return np.asarray(image.convert("RGBA"))[:, :, 3] >= SOLID_ALPHA


def joint(child: Mask, parent: Mask) -> tuple[float, float] | None:
    """The centre of the pixels the two parts share, where a drawn joint overlaps, if any. Only
    the band within JOINT_EXTENSION of the child's art outside the parent counts, so a sheet that
    reaches deep into the torso still pivots at the joint."""
    shared = child & parent
    outside = child & ~parent
    if outside.any():
        near = shared & _grown(outside, JOINT_EXTENSION)
        if near.any():
            shared = near
    rows, columns = np.nonzero(shared)
    if rows.size == 0:
        return None
    return float(columns.mean()) + 0.5, float(rows.mean()) + 0.5


def _grown(mask: Mask, radius: int) -> Mask:
    """The mask dilated by a square of the given radius, from a summed-area table."""
    padded = np.pad(mask.astype(np.int32), radius)
    table = np.pad(padded.cumsum(axis=0).cumsum(axis=1), ((1, 0), (1, 0)))
    side = 2 * radius + 1
    height, width = mask.shape
    total = (
        table[side : side + height, side : side + width]
        - table[:height, side : side + width]
        - table[side : side + height, :width]
        + table[:height, :width]
    )
    grown: Mask = total > 0
    return grown


def _shifted(d: str, dx: float, dy: float, scale: float = 1.0) -> str:
    """Scales, then moves absolute path data; vtracer writes only M, L, C and Z."""
    out: list[str] = []
    axis = 0
    for token in _PATH_TOKEN.findall(d):
        if token.isalpha():
            if token not in "MLCZ":
                raise AnimError(f"traced path uses {token}, which the importer does not move")
            out.append(token)
            axis = 0
            continue
        value = float(token) * scale + (dx if axis == 0 else dy)
        axis ^= 1
        out.append(f"{value:.2f}".rstrip("0").rstrip("."))
    return " ".join(out)


def _lab(pixels: NDArray[np.uint8]) -> NDArray[np.float64]:
    """CIELAB of an H x W x 3 array of sRGB pixels."""
    linear = pixels.astype(np.float64) / 255
    linear = np.where(linear > 0.04045, ((linear + 0.055) / 1.055) ** 2.4, linear / 12.92)
    xyz = linear @ _XYZ.T / _WHITE
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    lightness = 116 * f[..., 1] - 16
    return np.stack([lightness, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def _rgb(colour: str) -> tuple[int, int, int]:
    match = _COLOUR.match(colour.strip())
    if match is None:
        raise AnimError(f"a palette colour is written #rgb or #rrggbb, got {colour!r}")
    digits = match.group(1)
    if len(digits) == 3:
        digits = "".join(digit * 2 for digit in digits)
    value = int(digits, 16)
    return value >> 16 & 255, value >> 8 & 255, value & 255


def _paste(mask: Mask, piece: Mask, at: tuple[int, int]) -> None:
    left, top = at
    height, width = mask.shape
    right, bottom = min(width, left + piece.shape[1]), min(height, top + piece.shape[0])
    if right <= max(left, 0) or bottom <= max(top, 0):
        return
    mask[max(top, 0) : bottom, max(left, 0) : right] |= piece[
        max(-top, 0) : bottom - top, max(-left, 0) : right - left
    ]


def _leaves(layer: Layer) -> list[Layer]:
    if not isinstance(layer, Group):
        return [layer]
    return [leaf for child in layer if child.visible for leaf in _leaves(child)]


def _layer_image(layer: Layer) -> Image.Image:
    image = layer.topil()
    if image is None:
        raise AnimError(f"layer {layer.name} has no pixels; rasterize it in the editor first")
    return image


def _open_png(path: Path) -> Image.Image:
    try:
        with Image.open(path) as image:
            image.load()
            copied: Image.Image = image.copy()
            return copied
    except OSError as error:
        raise AnimError(f"{path} cannot be read as PNG: {error}") from error
