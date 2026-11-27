"""`animkit stage cards`: an alpha take turned into the frames of a stage card, scaled, cropped to
what the take ever draws, with the feet point the card stands on written beside them."""

from __future__ import annotations

import json
import logging
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image
from scipy import ndimage

from animkit.errors import AnimError
from animkit.mediarun import ToolError, run_tool

LOG = logging.getLogger(__name__)

PAPER_EDGE = (251, 247, 239)
# Kept clear of the drawing beyond the edge, so a dilated edge never meets the crop.
CROP_MARGIN_PX = 2
OPAQUE = 127
DECODE_TIMEOUT_S = 600.0

Frame = NDArray[np.uint8]


@dataclass(frozen=True, kw_only=True)
class CardOptions:
    """What `stage cards` makes of a take; `feet` is a point on the take's own page."""

    take: Path
    out: Path
    feet: tuple[float, float]
    scale: float = 0.25
    edge: int = 0
    centre_feet: bool = False
    mirror: bool = False

    def __post_init__(self) -> None:
        if not 0 < self.scale <= 1:
            raise AnimError(f"--scale must be above 0 and at most 1, got {self.scale}")
        if self.edge < 0:
            raise AnimError(f"--edge must be 0 or more pixels, got {self.edge}")
        if self.mirror and not self.centre_feet:
            raise AnimError("--mirror needs --centre-feet, so the feet stay at the card's centre")
        if not self.take.is_file():
            raise AnimError(f"the take is not there: {self.take}")
        if self.out.exists():
            raise AnimError(f"{self.out} already exists; give a new folder")


@dataclass(frozen=True)
class CardFrames:
    """The frames written and the card's size and feet point in its own pixels."""

    count: int
    width: int
    height: int
    feet: tuple[float, float]


class CardMaker:
    def make(self, options: CardOptions) -> CardFrames:
        frames = self._decode(options)
        drawn = np.any([frame[..., 3] > 0 for frame in frames], axis=0)
        if not drawn.any():
            raise AnimError(f"{options.take} draws nothing opaque in any frame")
        x0, y0, x1, y1 = self._crop(drawn, options)
        options.out.mkdir(parents=True)
        for index, frame in enumerate(frames, 1):
            card = _cropped(frame, (x0, y0, x1, y1))
            if options.mirror:
                card = card[:, ::-1]
            if options.edge:
                card = paper_edge(card, options.edge)
            Image.fromarray(card).save(options.out / f"f{index:03d}.png")
        feet_x = options.feet[0] * options.scale - x0
        if options.mirror:
            feet_x = (x1 - x0) - feet_x
        made = CardFrames(
            len(frames), x1 - x0, y1 - y0, (feet_x, options.feet[1] * options.scale - y0)
        )
        if not (0 <= made.feet[0] <= made.width and 0 <= made.feet[1] <= made.height):
            # A card stands on its bottom edge, so feet off the card float or sink the figure.
            LOG.warning(
                "the feet %s fall outside the %dx%d card", made.feet, made.width, made.height
            )
        meta = {"frames": made.count, "w": made.width, "h": made.height, "feet": list(made.feet)}
        (options.out / "meta.json").write_text(json.dumps(meta) + "\n", encoding="utf-8")
        LOG.info(
            "%s: %d frame(s), %dx%d, feet %s",
            options.out,
            made.count,
            made.width,
            made.height,
            made.feet,
        )
        return made

    def _decode(self, options: CardOptions) -> list[Frame]:
        with tempfile.TemporaryDirectory(prefix="animkit-cards-") as folder:
            pattern = str(Path(folder) / "f%05d.png")
            scaled = f"scale=iw*{options.scale}:-1:flags=lanczos"
            argv = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(options.take),
                    "-vf", scaled, "-pix_fmt", "rgba", pattern]  # fmt: skip
            try:
                run_tool(argv, DECODE_TIMEOUT_S)
            except ToolError as error:
                raise AnimError(f"the take {options.take} cannot be decoded: {error}") from error
            return [
                np.asarray(Image.open(path).convert("RGBA"))
                for path in sorted(Path(folder).glob("f*.png"))
            ]

    @staticmethod
    def _crop(drawn: NDArray[np.bool_], options: CardOptions) -> tuple[int, int, int, int]:
        """The drawing's extent with room for the edge; centred on the feet when asked, so the
        card's middle column is where it stands."""
        ys, xs = np.nonzero(drawn)
        margin = options.edge + CROP_MARGIN_PX
        x0, y0 = max(int(xs.min()) - margin, 0), max(int(ys.min()) - margin, 0)
        x1, y1 = int(xs.max()) + margin + 1, int(ys.max()) + margin + 1
        if options.centre_feet:
            feet_x = round(options.feet[0] * options.scale)
            half = max(feet_x - x0, x1 - feet_x)
            x0, x1 = feet_x - half, feet_x + half
        return x0, y0, x1, y1


def _cropped(frame: Frame, box: tuple[int, int, int, int]) -> Frame:
    # A crop centred on the feet can reach past the take's page; that part stays transparent.
    x0, y0, x1, y1 = box
    out = np.zeros((y1 - y0, x1 - x0, 4), np.uint8)
    sx0, sx1 = max(x0, 0), min(x1, frame.shape[1])
    source = frame[y0:y1, sx0:sx1]
    out[: source.shape[0], sx0 - x0 : sx0 - x0 + source.shape[1]] = source
    return out


def paper_edge(card: Frame, width: int) -> Frame:
    """A ring of paper `width` pixels wide around the figure, as a cut-out has."""
    if width < 1:
        raise ValueError(f"the edge must be at least 1 pixel, got {width}")
    figure = card[..., 3] > OPAQUE
    ring = ndimage.binary_dilation(figure, iterations=width) & ~figure
    out = card.copy()
    out[ring, :3] = PAPER_EDGE
    out[ring, 3] = 255
    return out
