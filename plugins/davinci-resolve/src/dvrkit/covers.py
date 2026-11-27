"""Covers of a delivery folder: a 9:16 JPEG beside each platform file, and Instagram's grid band."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from dvrkit.cli_io import shown_path
from dvrkit.errors import ResolveError
from dvrkit.platform_specs import UPLOAD_PLATFORMS

__all__ = [
    "COVER_SIZE",
    "COVER_SUFFIX",
    "CoverError",
    "CoverMaker",
    "CoverTrim",
    "SubjectBox",
    "grid_line",
    "parse_covers",
    "parse_subject_boxes",
]

LOG = logging.getLogger(__name__)

COVER_SUFFIX = "_cover.jpg"
COVER_SIZE = (1080, 1920)
JPEG_QUALITY = 92
# The profile grid shows the central 3:4 of a 9:16 cover: 1080x1440 of 1080x1920.
GRID_TOP = 240 / COVER_SIZE[1]
GRID_BOTTOM = 1680 / COVER_SIZE[1]
# A box that touches the band's edge within float rounding is inside it.
EDGE_SLACK = 1e-6
# A cover this near 9:16 (share of the ratio) is trimmed to it instead of refused.
TRIM_LIMIT = 0.01


class CoverError(ResolveError):
    """A cover cannot be used or made; the message names the file and the reason."""


@dataclass(frozen=True)
class SubjectBox:
    """Where the subject sits in a cover, in whole pixels of the cover file from its top left
    corner: the `files[].cover.subject_box` of the generation ledger."""

    x: int
    y: int
    w: int
    h: int

    def __post_init__(self) -> None:
        for name in ("x", "y", "w", "h"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(f"subject box {name} must be a whole number, got {value!r}")
        if self.x < 0 or self.y < 0 or self.w <= 0 or self.h <= 0:
            raise ValueError(f"a subject box starts inside the cover and has a size, got {self}")

    @classmethod
    def parse(cls, text: str) -> SubjectBox:
        parts = text.split(",")
        try:
            numbers = [int(part) for part in parts]
        except ValueError:
            numbers = []
        if len(numbers) != len(parts) or len(numbers) != 4:
            raise ValueError(f"a subject box is X,Y,W,H in pixels of the cover, got {text!r}")
        return cls(*numbers)

    def inside_grid_band(self, size: tuple[int, int]) -> bool:
        """Whether the box lies in the grid band of a cover of this pixel size."""
        width, height = size
        if self.x + self.w > width or self.y + self.h > height:
            raise ValueError(
                f"the subject box {self} reaches outside the cover, which is {width}x{height}"
            )
        top, bottom = self.y / height, (self.y + self.h) / height
        return top >= GRID_TOP - EDGE_SLACK and bottom <= GRID_BOTTOM + EDGE_SLACK


def _split(token: str) -> tuple[str | None, str]:
    head, found, tail = token.partition("=")
    if found and head in UPLOAD_PLATFORMS:
        return head, tail
    return None, token


def _by_platform(tokens: Iterable[str], what: str) -> dict[str, str]:
    """`PLATFORM=VALUE` for one platform, a bare VALUE for every platform not named."""
    named: dict[str, str] = {}
    shared: list[str] = []
    for token in tokens:
        platform, value = _split(token)
        if platform is None:
            shared.append(value)
        elif platform in named:
            raise ValueError(f"{what} for {platform} is given twice")
        else:
            named[platform] = value
    if len(shared) > 1:
        raise ValueError(f"{what} without a platform is given {len(shared)} times: give one")
    if shared:
        return {**{name: shared[0] for name in UPLOAD_PLATFORMS}, **named}
    return named


def parse_covers(tokens: Iterable[str]) -> dict[str, Path]:
    """The cover file of each platform from `--cover` values."""
    return {name: Path(value) for name, value in _by_platform(tokens, "--cover").items()}


def parse_subject_boxes(tokens: Iterable[str]) -> dict[str, SubjectBox]:
    """The subject box of each platform's cover from `--subject-box` values."""
    return {
        name: SubjectBox.parse(value)
        for name, value in _by_platform(tokens, "--subject-box").items()
    }


@dataclass(frozen=True)
class CoverTrim:
    """The part of a cover picture that becomes the 9:16 cover, in pixels of the picture."""

    left: int
    top: int
    width: int
    height: int
    source: tuple[int, int]

    @property
    def size(self) -> tuple[int, int]:
        return self.width, self.height

    def describe(self) -> str | None:
        """The line naming what was cut off, or None when the picture was 9:16 already."""
        src_w, src_h = self.source
        if self.size == self.source:
            return None
        right, bottom = src_w - self.left - self.width, src_h - self.top - self.height
        return (
            f"trimmed {src_w}x{src_h} to {self.width}x{self.height}: {self.left} columns off the "
            f"left, {right} off the right, {self.top} rows off the top, {bottom} off the bottom"
        )

    def map_box(self, box: SubjectBox) -> SubjectBox:
        """The box in the trimmed picture: shifted by the trim, clipped to what is left."""
        src_w, src_h = self.source
        if box.x + box.w > src_w or box.y + box.h > src_h:
            raise ValueError(
                f"the subject box {box} reaches outside the cover, which is {src_w}x{src_h}"
            )
        left, top = max(box.x - self.left, 0), max(box.y - self.top, 0)
        right = min(box.x + box.w - self.left, self.width)
        bottom = min(box.y + box.h - self.top, self.height)
        if right <= left or bottom <= top:
            raise CoverError(f"the subject box {box} lies wholly in the trimmed part of the cover")
        return SubjectBox(left, top, right - left, bottom - top)


class CoverMaker:
    """Checks a picture as a cover and writes it as the 1080x1920 JPEG of a platform file."""

    def fit(self, source: Path) -> CoverTrim:
        """What of a picture becomes the cover; refuses one too far from 9:16."""
        with self._opened(source) as picture:
            return self._trim(source, picture.size)

    def check(self, source: Path) -> None:
        """Refuses a picture that cannot be a 9:16 cover, before anything is delivered."""
        self.fit(source)

    def make(self, source: Path, out: Path) -> None:
        """Writes `out`, which must not exist, from the picture `source`."""
        if not isinstance(out, Path):
            raise ValueError(f"out must be a Path, got {out!r}")
        with self._opened(source) as picture:
            trim = self._trim(source, picture.size)
            box = (trim.left, trim.top, trim.left + trim.width, trim.top + trim.height)
            flat = picture.convert("RGB").crop(box).resize(COVER_SIZE, Image.Resampling.LANCZOS)
        try:
            with out.open("xb") as handle:
                flat.save(handle, format="JPEG", quality=JPEG_QUALITY)
        except FileExistsError:
            raise CoverError(f"refusing to overwrite existing file: {shown_path(out)}") from None
        except BaseException:
            out.unlink(missing_ok=True)
            raise
        LOG.info("cover %s made from %s", out, source)

    @staticmethod
    def _opened(source: Path) -> Image.Image:
        if not isinstance(source, Path):
            raise ValueError(f"source must be a Path, got {source!r}")
        try:
            picture = Image.open(source)
            picture.load()
        except FileNotFoundError:
            raise CoverError(f"cover not found: {shown_path(source)}") from None
        except (UnidentifiedImageError, OSError) as error:
            raise CoverError(f"cover {shown_path(source)} is not a picture: {error}") from error
        return picture

    @staticmethod
    def _trim(source: Path, size: tuple[int, int]) -> CoverTrim:
        width, height = size
        # One pixel of rounding on the width is the most a 9:16 picture may be off by.
        if abs(width * 16 - height * 9) <= 16:
            return CoverTrim(0, 0, width, height, size)
        # Models return sizes a little off 9:16: within 1% the excess is trimmed, evenly.
        if abs(width * 16 - height * 9) > TRIM_LIMIT * height * 9:
            raise CoverError(
                f"cover {shown_path(source)} is {width}x{height}, not 9:16: make it again at 9:16 "
                "or crop it yourself, nothing is cropped or stretched here"
            )
        if width * 16 > height * 9:
            keep = round(height * 9 / 16)
            left = (width - keep) // 2
            return CoverTrim(left, 0, keep, height, size)
        keep = round(width * 16 / 9)
        top = (height - keep) // 2
        return CoverTrim(0, top, width, keep, size)


def grid_line(
    platform: str, box: SubjectBox | None, size: tuple[int, int]
) -> tuple[str | None, bool]:
    """What the Instagram grid does to a cover and whether it passes; others say nothing."""
    if platform != "instagram_reels":
        return None, True
    band = "central 1080x1440"
    if box is None:
        return f"profile grid band ({band}) unchecked: no subject box", True
    if box.inside_grid_band(size):
        return f"profile grid band ({band}) holds the subject box", True
    return f"FAILED: the subject box reaches outside the profile grid band ({band})", False
