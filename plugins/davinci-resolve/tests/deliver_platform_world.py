"""A platform delivery in a folder, with ffmpeg, the disk and the measuring played by fakes."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from deliver_docs import MASTER_FACTS, MASTER_LOUDNESS, FakeFfmpeg, changed
from deliver_platform_docs import PLATFORM, delivery_row, row, specs_from
from dvrkit.deliver import DEFAULT_TIMEOUTS, Timeouts
from dvrkit.deliver_platform import PlatformRecipe, recipe_for
from dvrkit.deliver_platform_model import PlatformRequest
from dvrkit.deliver_platform_run import DeliveryTools, PlatformDeliverer
from dvrkit.platform_specs import PlatformSpecs
from dvrkit.sizes import GIB
from dvrkit.verify_run import Services
from verify_docs import FakeMeasures, measures

TODAY = date(2026, 10, 20)
MASTER_SECONDS = 10.0
# Two seconds between keyframes, a closed GOP, 3 to 900 s and 300 MB: the healthy fake file passes.
PLATFORM_ROWS = (
    row("keyframe_gap_s", 2),
    row("closed_gop", True),
    row("duration_s", {"min": 3, "max": 900}, "s"),
    row("file_size_max", 300, "MB"),
)
# Colour rows of the master recipe that tag bt709 all through, so a Resolve master gets retagged.
MASTER_COLOUR_ROWS = (
    delivery_row("color_range", "tv"),
    delivery_row("color_primaries", "bt709"),
    delivery_row("color_matrix", "bt709"),
    delivery_row("color_transfer", "bt709"),
)


@dataclass
class World:
    """Everything a delivery touches, in one place a test can read and change."""

    folder: Path
    specs: PlatformSpecs
    ffmpeg: FakeFfmpeg
    file: FakeMeasures = field(default_factory=measures)
    free_bytes: int | OSError = 100 * GIB
    timeouts: Timeouts = DEFAULT_TIMEOUTS
    today: date = TODAY
    measured: list[Path] = field(default_factory=list)
    asked_space_of: list[Path] = field(default_factory=list)

    @property
    def recipe(self) -> PlatformRecipe:
        return recipe_for(self.specs, PLATFORM)

    @property
    def out(self) -> Path:
        return self.folder / "out.mp4"

    @property
    def cover(self) -> Path:
        return self.folder / "out_cover.png"

    def master(self, **changes: object) -> Path:
        """Registers a master of the recipe's size and rate; `changes` override its facts."""
        facts = changed(MASTER_FACTS, **{"duration": MASTER_SECONDS, **changes})
        return self.ffmpeg.add_master(self.folder / "master.mov", facts, MASTER_LOUDNESS)

    def request(self, master: Path, **changes: object) -> PlatformRequest:
        fields: dict[str, Any] = {
            "master": master,
            "out": self.out,
            "cover": self.cover,
            "platform": PLATFORM,
        }
        return PlatformRequest(**{**fields, **changes})

    def _measures_for(self, path: Path) -> FakeMeasures:
        self.measured.append(path)
        return self.file

    def _free_bytes(self, folder: Path) -> int:
        self.asked_space_of.append(folder)
        if isinstance(self.free_bytes, OSError):
            raise self.free_bytes
        return self.free_bytes

    def deliverer(self) -> PlatformDeliverer:
        services = Services(
            measures_for=self._measures_for,
            load_specs=lambda: self.specs,
            today=lambda: self.today,
        )
        tools = DeliveryTools(
            run=self.ffmpeg,
            timeouts=self.timeouts,
            free_bytes=self._free_bytes,
            services=services,
        )
        return PlatformDeliverer(tools)


def build_world(
    folder: Path,
    platform_rows: Sequence[dict[str, Any]] = PLATFORM_ROWS,
    delivery_rows: Sequence[dict[str, Any]] = (),
    *,
    valid_recipe: bool = True,
) -> World:
    """A world whose fake ffmpeg delivers the colour tags the recipe of these rows asks for.
    The recipe is only read when `valid_recipe` says the rows make one."""
    specs = specs_from(platform_rows, delivery_rows)
    ffmpeg = FakeFfmpeg(folder)
    if valid_recipe:
        ffmpeg.delivered_changes = {"colour": recipe_for(specs, PLATFORM).spec.colour}
    return World(folder, specs, ffmpeg)
