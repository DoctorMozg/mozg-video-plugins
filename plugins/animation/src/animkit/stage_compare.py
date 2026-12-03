"""A stage frame against its reference: a sheet a person reads (side by side, onion skin, edges)
and metrics that say where they part: structure per region, palette, edge density and tone."""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageDraw

from animkit.errors import AnimError
from animkit.graphics import GraphicsRenderer
from animkit.render import StageRenderer
from animkit.stage_model import Stage, StageReader

LOG = logging.getLogger(__name__)

Floats = NDArray[np.float64]

LONG_SIDE = 512
GRID = 3
REGION_NAMES = (
    ("top left", "top", "top right"),
    ("left", "centre", "right"),
    ("bottom left", "bottom", "bottom right"),
)
SSIM_WINDOW = 7
PALETTE_SIZE = 6
PALETTE_SAMPLES = 20000
KMEANS_STEPS = 20
# A step of this many grey levels between neighbours counts as an edge.
EDGE_STEP = 12.0
TONE_BINS = 32
SHEET_HEIGHT = 360
BACKDROP = (128, 128, 128)
LUMA = np.array([0.2126, 0.7152, 0.0722])


class StageCompareError(AnimError):
    """The two frames cannot be compared; the message says why."""


def flatten(picture: Image.Image) -> Image.Image:
    """RGB over a mid grey, so transparent stage frames compare by what they draw."""
    rgba = picture.convert("RGBA")
    backdrop = Image.new("RGBA", rgba.size, (*BACKDROP, 255))
    return Image.alpha_composite(backdrop, rgba).convert("RGB")


def matched(reference: Image.Image, scene: Image.Image) -> tuple[Image.Image, Image.Image]:
    """Both at the scene's aspect and one size: the reference is centre-cropped, never stretched."""
    width, height = scene.size
    factor = min(1.0, LONG_SIDE / max(width, height))
    size = (max(GRID * 4, round(width * factor)), max(GRID * 4, round(height * factor)))
    ref_w, ref_h = reference.size
    aspect = width / height
    if ref_w / ref_h > aspect:
        crop_w = round(ref_h * aspect)
        box = ((ref_w - crop_w) // 2, 0, (ref_w - crop_w) // 2 + crop_w, ref_h)
    else:
        crop_h = round(ref_w / aspect)
        box = (0, (ref_h - crop_h) // 2, ref_w, (ref_h - crop_h) // 2 + crop_h)
    resample = Image.Resampling.LANCZOS
    return reference.crop(box).resize(size, resample), scene.resize(size, resample)


def grey(picture: Image.Image) -> Floats:
    values: Floats = np.asarray(picture, np.float64) @ LUMA
    return values


def box_mean(values: Floats, size: int) -> Floats:
    pad = size // 2
    padded = np.pad(values, pad, mode="reflect")
    total = np.pad(padded.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    window = (
        total[size:, size:] - total[:-size, size:] - total[size:, :-size] + total[:-size, :-size]
    )
    mean: Floats = window / (size * size)
    return mean


def ssim_map(a: Floats, b: Floats) -> Floats:
    """SSIM with a uniform window on grey levels 0..255."""
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    mean_a, mean_b = box_mean(a, SSIM_WINDOW), box_mean(b, SSIM_WINDOW)
    var_a = box_mean(a * a, SSIM_WINDOW) - mean_a**2
    var_b = box_mean(b * b, SSIM_WINDOW) - mean_b**2
    cov = box_mean(a * b, SSIM_WINDOW) - mean_a * mean_b
    return ((2 * mean_a * mean_b + c1) * (2 * cov + c2)) / (
        (mean_a**2 + mean_b**2 + c1) * (var_a + var_b + c2)
    )


def regions(values: Floats) -> list[list[float]]:
    rows = np.array_split(np.arange(values.shape[0]), GRID)
    cols = np.array_split(np.arange(values.shape[1]), GRID)
    return [[float(values[np.ix_(r, c)].mean()) for c in cols] for r in rows]


def edge_mask(values: Floats) -> NDArray[np.bool_]:
    across = np.zeros_like(values)
    down = np.zeros_like(values)
    across[:, 1:-1] = (values[:, 2:] - values[:, :-2]) / 2
    down[1:-1, :] = (values[2:, :] - values[:-2, :]) / 2
    return np.hypot(across, down) > EDGE_STEP


def srgb_to_lab(rgb: Floats) -> Floats:
    """CIE Lab (D65) of sRGB values 0..255, any leading shape."""
    c = rgb / 255.0
    linear = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    matrix = np.array(
        [
            [0.4124564, 0.3575761, 0.1804375],
            [0.2126729, 0.7151522, 0.0721750],
            [0.0193339, 0.1191920, 0.9503041],
        ]
    )
    xyz = linear @ matrix.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > (6 / 29) ** 3, np.cbrt(xyz), xyz / (3 * (6 / 29) ** 2) + 4 / 29)
    return np.stack(
        [116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1
    )


def ciede2000(lab1: Floats, lab2: Floats) -> Floats:
    """CIEDE2000 colour difference (Sharma, Wu and Dalal 2005), broadcasting over leading axes."""
    l1, a1, b1 = lab1[..., 0], lab1[..., 1], lab1[..., 2]
    l2, a2, b2 = lab2[..., 0], lab2[..., 1], lab2[..., 2]
    c_bar = (np.hypot(a1, b1) + np.hypot(a2, b2)) / 2
    g = 0.5 * (1 - np.sqrt(c_bar**7 / (c_bar**7 + 25.0**7)))
    a1p, a2p = (1 + g) * a1, (1 + g) * a2
    c1p, c2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
    h1p = np.degrees(np.arctan2(b1, a1p)) % 360
    h2p = np.degrees(np.arctan2(b2, a2p)) % 360
    neutral = c1p * c2p == 0
    dh = h2p - h1p
    dh = np.where(dh > 180, dh - 360, np.where(dh < -180, dh + 360, dh))
    dh = np.where(neutral, 0, dh)
    d_hue = 2 * np.sqrt(c1p * c2p) * np.sin(np.radians(dh / 2))
    l_bar, cp_bar = (l1 + l2) / 2, (c1p + c2p) / 2
    total = h1p + h2p
    h_bar = np.where(
        neutral,
        total,
        np.where(
            np.abs(h1p - h2p) <= 180,
            total / 2,
            np.where(total < 360, (total + 360) / 2, (total - 360) / 2),
        ),
    )
    t = (
        1
        - 0.17 * np.cos(np.radians(h_bar - 30))
        + 0.24 * np.cos(np.radians(2 * h_bar))
        + 0.32 * np.cos(np.radians(3 * h_bar + 6))
        - 0.20 * np.cos(np.radians(4 * h_bar - 63))
    )
    rotation = 30 * np.exp(-(((h_bar - 275) / 25) ** 2))
    r_c = 2 * np.sqrt(cp_bar**7 / (cp_bar**7 + 25.0**7))
    s_l = 1 + 0.015 * (l_bar - 50) ** 2 / np.sqrt(20 + (l_bar - 50) ** 2)
    s_c = 1 + 0.045 * cp_bar
    s_h = 1 + 0.015 * cp_bar * t
    r_t = -np.sin(np.radians(2 * rotation)) * r_c
    dl, dc, dhh = (l2 - l1) / s_l, (c2p - c1p) / s_c, d_hue / s_h
    result: Floats = np.sqrt(dl**2 + dc**2 + dhh**2 + r_t * dc * dhh)
    return result


def palette(picture: Image.Image) -> tuple[Floats, Floats]:
    """The main colours in Lab and their shares: k-means with a fixed seed."""
    lab = srgb_to_lab(np.asarray(picture, np.float64).reshape(-1, 3))
    rng = np.random.default_rng(0)
    if len(lab) > PALETTE_SAMPLES:
        lab = lab[rng.choice(len(lab), PALETTE_SAMPLES, replace=False)]
    centres = [lab[rng.integers(len(lab))]]
    while len(centres) < PALETTE_SIZE:
        nearest = np.min([np.sum((lab - c) ** 2, 1) for c in centres], axis=0)
        if nearest.sum() == 0:
            break
        centres.append(lab[rng.choice(len(lab), p=nearest / nearest.sum())])
    means = np.array(centres)
    for _ in range(KMEANS_STEPS):
        label = np.argmin(((lab[:, None, :] - means[None]) ** 2).sum(-1), 1)
        means = np.array(
            [lab[label == k].mean(0) if (label == k).any() else means[k] for k in range(len(means))]
        )
    label = np.argmin(((lab[:, None, :] - means[None]) ** 2).sum(-1), 1)
    shares = np.bincount(label, minlength=len(means)) / len(label)
    keep = shares > 0
    return means[keep], shares[keep]


def transport_cost(supply: Floats, demand: Floats, cost: Floats) -> float:
    """Earth mover's distance between two weighted sets of equal total: min-cost flow by
    successive shortest paths, exact for the few colours of a palette."""
    n, m = len(supply), len(demand)
    size = n + m + 2
    sink = size - 1
    capacity = np.zeros((size, size))
    price = np.zeros((size, size))
    capacity[0, 1 : n + 1] = supply
    capacity[n + 1 : n + m + 1, sink] = demand
    for i in range(n):
        for j in range(m):
            capacity[1 + i, n + 1 + j] = np.inf
            price[1 + i, n + 1 + j] = cost[i, j]
            price[n + 1 + j, 1 + i] = -cost[i, j]
    left, total = float(min(supply.sum(), demand.sum())), 0.0
    while left > 1e-9:
        distance = np.full(size, np.inf)
        distance[0] = 0.0
        previous = np.full(size, -1)
        for _ in range(size - 1):
            changed = False
            for u in range(size):
                if np.isinf(distance[u]):
                    continue
                for v in np.nonzero(capacity[u] > 1e-12)[0]:
                    if distance[u] + price[u, v] < distance[v] - 1e-12:
                        distance[v] = distance[u] + price[u, v]
                        previous[v] = u
                        changed = True
            if not changed:
                break
        if np.isinf(distance[sink]):
            break
        path, node = [], sink
        while node != 0:
            path.append((previous[node], node))
            node = previous[node]
        push = min(left, *(capacity[u, v] for u, v in path))
        for u, v in path:
            capacity[u, v] -= push
            capacity[v, u] += push
        total += push * distance[sink]
        left -= push
    return total


def tone_distance(a: Floats, b: Floats) -> float:
    """1-D earth mover's distance between grey histograms, 0 the same and 1 black against white."""
    bins = np.linspace(0, 255, TONE_BINS + 1)
    ha = np.histogram(a, bins)[0] / a.size
    hb = np.histogram(b, bins)[0] / b.size
    return float(np.abs(np.cumsum(ha) - np.cumsum(hb)).sum() / TONE_BINS)


def hex_colour(lab: Floats) -> str:
    """The sRGB hex nearest a Lab colour, for reading a palette."""
    fy = (lab[0] + 16) / 116
    f = np.array([fy + lab[1] / 500, fy, fy - lab[2] / 200])
    xyz = np.where(f > 6 / 29, f**3, 3 * (6 / 29) ** 2 * (f - 4 / 29)) * np.array(
        [0.95047, 1.0, 1.08883]
    )
    inverse = np.array(
        [
            [3.2404542, -1.5371385, -0.4985314],
            [-0.9692660, 1.8760108, 0.0415560],
            [0.0556434, -0.2040259, 1.0572252],
        ]
    )
    linear = np.clip(inverse @ xyz, 0, 1)
    srgb = np.where(linear <= 0.0031308, 12.92 * linear, 1.055 * linear ** (1 / 2.4) - 0.055)
    return "#" + "".join(f"{round(v * 255):02x}" for v in srgb)


@dataclass(frozen=True)
class Comparison:
    ssim: list[list[float]]
    palette_distance: float
    palettes: tuple[list[tuple[str, float]], list[tuple[str, float]]]
    edges: tuple[float, float]
    edge_regions: list[list[float]]
    tone_distance: float
    mean_grey: tuple[float, float]

    @property
    def ssim_mean(self) -> float:
        return float(np.mean(self.ssim))

    def worst_region(self) -> tuple[str, float]:
        values = np.array(self.ssim)
        row, col = np.unravel_index(int(values.argmin()), values.shape)
        return REGION_NAMES[row][col], float(values[row, col])

    def as_json(self) -> dict[str, Any]:
        return {
            "ssim": {
                "mean": round(self.ssim_mean, 4),
                "regions": [[round(v, 4) for v in r] for r in self.ssim],
            },
            "palette": {
                "distance_de2000": round(self.palette_distance, 3),
                "reference": [[c, round(s, 3)] for c, s in self.palettes[0]],
                "scene": [[c, round(s, 3)] for c, s in self.palettes[1]],
            },
            "edges": {
                "reference": round(self.edges[0], 4),
                "scene": round(self.edges[1], 4),
                "regions_scene_minus_reference": [
                    [round(v, 4) for v in r] for r in self.edge_regions
                ],
            },
            "tone": {
                "distance": round(self.tone_distance, 4),
                "mean_grey": [round(v, 1) for v in self.mean_grey],
            },
        }

    def summary(self) -> str:
        region, worst = self.worst_region()
        return (
            f"ssim {self.ssim_mean:.3f} (worst {region} {worst:.3f}); "
            f"palette {self.palette_distance:.1f} dE2000; "
            f"edges {self.edges[1]:.3f} vs reference {self.edges[0]:.3f}; "
            f"tone {self.tone_distance:.3f}, "
            f"mean grey {self.mean_grey[1]:.0f} vs {self.mean_grey[0]:.0f}"
        )


def compare(reference: Image.Image, scene: Image.Image) -> Comparison:
    ref, shot = matched(flatten(reference), flatten(scene))
    ga, gb = grey(ref), grey(shot)
    ref_colours, ref_shares = palette(ref)
    shot_colours, shot_shares = palette(shot)
    cost = ciede2000(ref_colours[:, None, :], shot_colours[None, :, :])
    edges_a, edges_b = edge_mask(ga), edge_mask(gb)
    density_a, density_b = regions(edges_a.astype(np.float64)), regions(edges_b.astype(np.float64))
    return Comparison(
        ssim=regions(ssim_map(ga, gb)),
        palette_distance=transport_cost(ref_shares, shot_shares, cost),
        palettes=(
            [(hex_colour(c), float(s)) for c, s in zip(ref_colours, ref_shares, strict=True)],
            [(hex_colour(c), float(s)) for c, s in zip(shot_colours, shot_shares, strict=True)],
        ),
        edges=(float(edges_a.mean()), float(edges_b.mean())),
        edge_regions=[
            [b - a for a, b in zip(ra, rb, strict=True)]
            for ra, rb in zip(density_a, density_b, strict=True)
        ],
        tone_distance=tone_distance(ga, gb),
        mean_grey=(float(ga.mean()), float(gb.mean())),
    )


def sheet(reference: Image.Image, scene: Image.Image, caption: str) -> Image.Image:
    """Reference, scene, a 50 % onion skin and both edge sets (reference red, scene cyan)."""
    ref, shot = matched(flatten(reference), flatten(scene))
    edges_a, edges_b = edge_mask(grey(ref)), edge_mask(grey(shot))
    overlay = np.full((*edges_a.shape, 3), 40, np.uint8)
    overlay[edges_a] = (235, 70, 60)
    overlay[edges_b] = (60, 210, 230)
    overlay[edges_a & edges_b] = (250, 250, 250)
    panels = [ref, shot, Image.blend(ref, shot, 0.5), Image.fromarray(overlay)]
    labels = [
        "reference",
        "scene",
        "onion skin 50 %",
        "edges: reference red, scene cyan, both white",
    ]
    height = SHEET_HEIGHT
    width = round(ref.width * height / ref.height)
    page = Image.new("RGB", (width * 4 + 50, height + 60), (24, 24, 24))
    draw = ImageDraw.Draw(page)
    for i, (panel, label) in enumerate(zip(panels, labels, strict=True)):
        x = 10 + i * (width + 10)
        page.paste(panel.resize((width, height), Image.Resampling.LANCZOS), (x, 10))
        draw.text((x, height + 16), label, fill=(230, 230, 230))
    draw.text((10, height + 36), caption, fill=(200, 200, 200))
    return page


class StageComparer:
    def __init__(self, graphics: GraphicsRenderer | None = None) -> None:
        self._graphics = graphics

    def scene_frame(self, scene: Path, at: float) -> Image.Image:
        """A stage file drawn at `at` seconds, or a picture read as it is."""
        if scene.suffix.lower() == ".json":
            return self.draw_stage(StageReader().read(scene), at)
        return read_picture(scene)

    def draw_stage(self, stage: Stage, at: float) -> Image.Image:
        if not 0 <= at <= stage.duration_s:
            raise StageCompareError(
                f"--at {at:g} is outside the stage's 0 to {stage.duration_s:g} s"
            )
        graphics = self._graphics or GraphicsRenderer()
        png = graphics.sample(StageRenderer(graphics).job(stage), [at])[0].png
        assert png is not None
        return Image.open(io.BytesIO(png))

    def run(self, reference: Path, scene: Path, at: float, out: Path) -> Comparison:
        if out.exists():
            raise StageCompareError(
                f"{out} exists; compare writes a new sheet and never overwrites one"
            )
        if out.suffix.lower() != ".png":
            raise StageCompareError(f"the sheet is a .png, got {out.name}")
        ref, shot = read_picture(reference), self.scene_frame(scene, at)
        result = compare(ref, shot)
        sheet(
            ref, shot, f"{reference.name} against {scene.name} at {at:g} s: {result.summary()}"
        ).save(out)
        LOG.info("compare sheet %s: %s", out, result.summary())
        return result


def read_picture(path: Path) -> Image.Image:
    try:
        with Image.open(path) as picture:
            picture.load()
            copy: Image.Image = picture.copy()
            return copy
    except OSError as error:
        raise StageCompareError(f"{path} cannot be read as a picture: {error}") from error
