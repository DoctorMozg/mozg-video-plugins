"""`animkit cut`: a flat ink master on chroma green cut into same-size part sheets for `animkit
import --key`, with no image model. A part is the union of flat-colour regions picked by seed
points, grown over its outline so a shared outline lands on both sides of a joint; an arm splits at
an elbow line, and a parent keeps a round cap under a joint so a turned part opens no hole."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageDraw
from scipy import ndimage

from animkit.errors import AnimError

LOG = logging.getLogger(__name__)

GREEN = np.array([0, 255, 0], np.uint8)
# A pixel this much greener than its red and blue is the key; anything closer is drawn.
KEY_MARGIN = 100
# Flat regions smaller than this are the anti-aliased fringe of an outline, so outline too.
MIN_FILL_PX = 400
CUT_LINE_PX = 6
DEFAULT_INK_LUMA = 110
DEFAULT_OVERLAP_PX = 6

Point = tuple[int, int]
Mask = NDArray[np.bool_]


class CutSpecError(AnimError):
    """The spec cannot be cut as written; the message names the key."""


@dataclass(frozen=True)
class Split:
    """The far half of a part cut off at a line: an arm's forearm below its elbow."""

    id: str
    line: tuple[Point, Point]
    fore_side: Point
    stub_r: float
    hand_seeds: tuple[Point, ...] = ()
    upper_stub_r: float | None = None


@dataclass(frozen=True)
class Part:
    id: str
    seeds: tuple[Point, ...]
    pivot: Point | None = None
    cap_r: float | None = None
    pivot_fore: Point | None = None
    add_box: tuple[int, int, int, int] | None = None
    split: Split | None = None


@dataclass(frozen=True)
class CutSpec:
    master: Path
    root: str
    parts: tuple[Part, ...]
    paint_order: tuple[str, ...]
    cuts: tuple[tuple[int, int, int, int], ...] = ()
    overlap_px: int = DEFAULT_OVERLAP_PX
    ink_luma: int = DEFAULT_INK_LUMA
    pad_x: int = 0
    keep_largest: bool = False

    @classmethod
    def read(cls, path: Path) -> CutSpec:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise CutSpecError(f"{path} cannot be read as JSON: {error}") from error
        return cls.parse(data, path.parent)

    @classmethod
    def parse(cls, data: object, folder: Path) -> CutSpec:
        top = _mapping(data, "the spec")
        _only(top, "the spec", {"master", "root", "parts", "paint_order", "cuts", "overlap_px",
                                "ink_luma", "pad_x", "keep_largest"})  # fmt: skip
        master = folder / _text(top.get("master"), "master")
        if not master.is_file():
            raise CutSpecError(f"master: {master} is not there")
        parts = tuple(_part(each, f"parts[{n}]") for n, each in enumerate(_list(top, "parts")))
        root = _text(top.get("root"), "root")
        ids = [root, *(p.id for p in parts), *(p.split.id for p in parts if p.split)]
        repeated = sorted({ident for ident in ids if ids.count(ident) > 1})
        if repeated:
            raise CutSpecError(f"part ids must differ; used twice: {', '.join(repeated)}")
        order = tuple(_text(each, "paint_order[]") for each in _list(top, "paint_order"))
        if sorted(order) != sorted(ids):
            raise CutSpecError(
                f"paint_order must name each part once: {', '.join(sorted(ids))}; "
                f"got {', '.join(order) or 'none'}"
            )
        cuts = top.get("cuts", [])
        if not isinstance(cuts, list):
            raise CutSpecError(f"cuts must be a list of [x0, y0, x1, y1] lines, got {cuts!r}")
        return cls(
            master=master,
            root=root,
            parts=parts,
            paint_order=order,
            cuts=tuple(_box(each, f"cuts[{n}]") for n, each in enumerate(cuts)),
            overlap_px=_whole(top.get("overlap_px", DEFAULT_OVERLAP_PX), "overlap_px", 0, 200),
            ink_luma=_whole(top.get("ink_luma", DEFAULT_INK_LUMA), "ink_luma", 0, 255),
            pad_x=_whole(top.get("pad_x", 0), "pad_x", 0, 10_000),
            keep_largest=_flag(top.get("keep_largest", False), "keep_largest"),
        )


class Master:
    """The master's drawn pixels, its flat fills labelled, and each drawn pixel's nearest fill."""

    def __init__(self, spec: CutSpec) -> None:
        self.rgb = np.asarray(Image.open(spec.master).convert("RGB"))
        a = self.rgb.astype(int)
        r, g, b = a[..., 0], a[..., 1], a[..., 2]
        self.drawn: Mask = (g - np.maximum(r, b)) <= KEY_MARGIN
        luma = (299 * r + 587 * g + 114 * b) // 1000
        ink = self.drawn & (luma < spec.ink_luma)
        # Cut lines close open strokes (a sleeve seam stopping short of the shoulder) for labelling.
        lines = Image.new("L", (a.shape[1], a.shape[0]), 0)
        draw = ImageDraw.Draw(lines)
        for x0, y0, x1, y1 in spec.cuts:
            draw.line([(x0, y0), (x1, y1)], fill=255, width=CUT_LINE_PX)
        ink |= np.asarray(lines) > 0
        labels, count = ndimage.label(self.drawn & ~ink)
        sizes = ndimage.sum(np.ones_like(labels), labels, range(count + 1))
        labels[sizes[labels] < MIN_FILL_PX] = 0
        self.labels = labels
        # Every ink pixel belongs to its nearest fill, so a shared outline splits down its middle.
        _, (iy, ix) = ndimage.distance_transform_edt(labels == 0, return_indices=True)
        self.owner = np.where(self.drawn, labels[iy, ix], 0)
        self._grow = ndimage.generate_binary_structure(2, 1)
        self._overlap = spec.overlap_px

    @property
    def shape(self) -> tuple[int, int]:
        return self.drawn.shape[0], self.drawn.shape[1]

    def region(self, seeds: tuple[Point, ...], where: str) -> Mask:
        ids = set()
        height, width = self.shape
        for x, y in seeds:
            if not (0 <= x < width and 0 <= y < height):
                raise CutSpecError(f"{where}: seed {x},{y} is off the {width}x{height} master")
            label = int(self.labels[y, x])
            if label == 0:
                raise CutSpecError(f"{where}: seed {x},{y} falls on ink or the key, not on a fill")
            ids.add(label)
        filled: Mask = ndimage.binary_fill_holes(np.isin(self.owner, list(ids)))
        return filled

    def grown(self, mask: Mask) -> Mask:
        if not self._overlap:
            return mask & self.drawn
        grown: Mask = ndimage.binary_dilation(mask, self._grow, iterations=self._overlap)
        return grown & self.drawn


class SheetCutter:
    def cut(self, spec: CutSpec, out: Path) -> dict[str, int]:
        """Writes one sheet a part, named in paint order, and gives each part's pixel count."""
        if out.exists():
            raise CutSpecError(f"{out} already exists; give a new folder")
        master = Master(spec)
        masks = self.masks(spec, master)
        out.mkdir(parents=True)
        counts: dict[str, int] = {}
        for index, ident in enumerate(spec.paint_order, 1):
            sheet = np.where(masks[ident][..., None], master.rgb, GREEN)
            # Side margin on the page, so a raised arm stays inside the take; pivots shift by it.
            sheet = np.pad(sheet, ((0, 0), (spec.pad_x, spec.pad_x), (0, 0)))
            if spec.pad_x:
                sheet[:, : spec.pad_x] = GREEN
                sheet[:, -spec.pad_x :] = GREEN
            Image.fromarray(sheet.astype(np.uint8)).save(out / f"{index:02d}_{ident}.png")
            counts[ident] = int(masks[ident].sum())
            LOG.info("%s: %d px", ident, counts[ident])
        return counts

    @staticmethod
    def masks(spec: CutSpec, master: Master) -> dict[str, Mask]:
        shape = master.shape
        masks: dict[str, Mask] = {}
        for n, part in enumerate(spec.parts):
            where = f"parts[{n}] {part.id}"
            mask = master.region(part.seeds, where)
            if part.add_box is not None:
                # Dark fills such as near-black hair label as ink; a box hands them to the part.
                x0, y0, x1, y1 = part.add_box
                box = np.zeros(shape, bool)
                box[y0:y1, x0:x1] = True
                mask |= box & master.drawn
            if part.split is None:
                masks[part.id] = mask
                continue
            split = part.split
            fore = _half_plane(shape, split.line, split.fore_side)
            assert part.pivot_fore is not None  # the parser asks for it with a split
            stub = _disc(shape, part.pivot_fore, split.stub_r)
            masks[part.id] = mask & ~fore
            if split.upper_stub_r is not None:
                # A round elbow: the upper arm keeps its sleeve round the pin, so a bent forearm
                # opens no notch.
                masks[part.id] |= mask & _disc(shape, part.pivot_fore, split.upper_stub_r)
            fore_mask = (mask & fore) | (mask & stub)
            if split.hand_seeds:
                fore_mask |= master.region(split.hand_seeds, f"{where}.split")
            masks[split.id] = fore_mask
        owned = np.zeros(shape, bool)
        for mask in masks.values():
            owned |= mask
        body = master.grown(master.drawn & ~owned)
        for part in spec.parts:
            if part.cap_r is not None and part.pivot is not None:
                body |= masks[part.id] & _disc(shape, part.pivot, part.cap_r)
        if spec.keep_largest:
            # Ink far from a part can be nearest to its fill (a hair outline over a shoulder).
            masks = {ident: _largest(mask) for ident, mask in masks.items()}
        grown = {ident: master.grown(mask) for ident, mask in masks.items()}
        return {spec.root: body, **grown}


def _disc(shape: tuple[int, int], centre: Point, radius: float) -> Mask:
    yy, xx = np.ogrid[: shape[0], : shape[1]]
    found: Mask = (xx - centre[0]) ** 2 + (yy - centre[1]) ** 2 <= radius * radius
    return found


def _largest(mask: Mask) -> Mask:
    """The largest connected region of the mask, its stray islands dropped."""
    labels, count = ndimage.label(mask)
    if count < 2:
        return mask
    sizes = ndimage.sum(mask, labels, range(1, count + 1))
    found: Mask = labels == 1 + int(np.argmax(sizes))
    return found


def _half_plane(shape: tuple[int, int], line: tuple[Point, Point], side: Point) -> Mask:
    """The pixels on the same side of the line as `side`."""
    (ax, ay), (bx, by) = line
    yy, xx = np.mgrid[: shape[0], : shape[1]]
    cross = (bx - ax) * (yy - ay) - (by - ay) * (xx - ax)
    ref = (bx - ax) * (side[1] - ay) - (by - ay) * (side[0] - ax)
    found: Mask = cross * np.sign(ref) > 0
    return found


def _part(value: object, where: str) -> Part:
    item = _mapping(value, where)
    _only(item, where, {"id", "seeds", "pivot", "cap_r", "pivot_fore", "add_box", "split"})
    ident = _text(item.get("id"), f"{where}.id")
    seeds = tuple(_point(each, f"{where}.seeds[]") for each in _list(item, "seeds", where))
    if not seeds:
        raise CutSpecError(f"{where}.seeds needs at least one point on a fill")
    pivot = _point(item["pivot"], f"{where}.pivot") if "pivot" in item else None
    cap_r = _radius(item["cap_r"], f"{where}.cap_r") if "cap_r" in item else None
    if cap_r is not None and pivot is None:
        raise CutSpecError(f"{where}.cap_r needs a pivot to centre the cap on")
    split = _split(item["split"], f"{where}.split") if "split" in item else None
    fore = _point(item["pivot_fore"], f"{where}.pivot_fore") if "pivot_fore" in item else None
    if split is not None and fore is None:
        raise CutSpecError(f"{where}.split needs pivot_fore, the elbow its stub is centred on")
    add_box = _box(item["add_box"], f"{where}.add_box") if "add_box" in item else None
    return Part(ident, seeds, pivot, cap_r, fore, add_box, split)


def _split(value: object, where: str) -> Split:
    item = _mapping(value, where)
    _only(item, where, {"id", "line", "fore_side", "stub_r", "upper_stub_r", "hand_seeds"})
    line = item.get("line")
    if not isinstance(line, list) or len(line) != 2:
        raise CutSpecError(f"{where}.line must be two points [[x, y], [x, y]], got {line!r}")
    hands = item.get("hand_seeds", [])
    if not isinstance(hands, list):
        raise CutSpecError(f"{where}.hand_seeds must be a list of points, got {hands!r}")
    return Split(
        id=_text(item.get("id"), f"{where}.id"),
        line=(_point(line[0], f"{where}.line[0]"), _point(line[1], f"{where}.line[1]")),
        fore_side=_point(item.get("fore_side"), f"{where}.fore_side"),
        stub_r=_radius(item.get("stub_r"), f"{where}.stub_r"),
        hand_seeds=tuple(_point(each, f"{where}.hand_seeds[]") for each in hands),
        upper_stub_r=(
            _radius(item["upper_stub_r"], f"{where}.upper_stub_r")
            if "upper_stub_r" in item
            else None
        ),
    )


def _mapping(value: object, where: str) -> Mapping[str, object]:
    if not isinstance(value, dict):
        raise CutSpecError(f"{where} must be an object, got {value!r}")
    return value


def _only(item: Mapping[str, object], where: str, allowed: set[str]) -> None:
    extra = sorted(set(item) - allowed)
    if extra:
        raise CutSpecError(f"{where} has no field {', '.join(extra)}")


def _list(item: Mapping[str, object], key: str, where: str = "the spec") -> list[object]:
    value = item.get(key)
    if not isinstance(value, list):
        raise CutSpecError(f"{where}.{key} must be a list, got {value!r}")
    return value


def _text(value: object, where: str) -> str:
    if not isinstance(value, str) or not value:
        raise CutSpecError(f"{where} must be a non-empty text, got {value!r}")
    return value


def _whole(value: object, where: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise CutSpecError(f"{where} must be a whole number from {low} to {high}, got {value!r}")
    return value


def _flag(value: object, where: str) -> bool:
    if not isinstance(value, bool):
        raise CutSpecError(f"{where} must be true or false, got {value!r}")
    return value


def _radius(value: object, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not value > 0:
        raise CutSpecError(f"{where} must be a number of pixels above 0, got {value!r}")
    return float(value)


def _point(value: object, where: str) -> Point:
    if (
        not isinstance(value, list)
        or len(value) != 2
        or not all(isinstance(v, int) and not isinstance(v, bool) for v in value)
    ):
        raise CutSpecError(f"{where} must be [x, y] in whole pixels, got {value!r}")
    return value[0], value[1]


def _box(value: object, where: str) -> tuple[int, int, int, int]:
    if (
        not isinstance(value, list)
        or len(value) != 4
        or not all(isinstance(v, int) and not isinstance(v, bool) for v in value)
    ):
        raise CutSpecError(f"{where} must be [x0, y0, x1, y1] in whole pixels, got {value!r}")
    return value[0], value[1], value[2], value[3]
