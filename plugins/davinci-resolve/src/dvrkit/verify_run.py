"""One verification run: the preset a platform is judged by, the gate, the claims, the staleness."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

from dvrkit.master_spec import MASTER_FILE, MasterSpec
from dvrkit.mix_levels import FfmpegLevels, LevelMeter
from dvrkit.platform_specs import DELIVERY, PlatformPreset, PlatformSpecs
from dvrkit.report import quoted
from dvrkit.spec_reading import PlatformSpecsError
from dvrkit.spec_rows import Row
from dvrkit.verify_checks import QualityGate
from dvrkit.verify_claims import ClaimChecker, Claims
from dvrkit.verify_model import CheckResult, Finding, Footage, Level, Measures, Verdict
from dvrkit.verify_readers import FileMeasures

if TYPE_CHECKING:
    from dvrkit.cut_frames import FrameSource

LOG = logging.getLogger(__name__)

PRESET_STALE = "preset_stale"

MeasuresFactory = Callable[[Path], Measures]


def ffmpeg_frames() -> FrameSource:
    # Imported here: numpy is needed only when a look reference is given.
    from dvrkit.master_frames import FfmpegFrames

    return FfmpegFrames()


@dataclass(frozen=True)
class Services:
    """What a run leans on from outside; a test replaces these, a real run keeps the defaults."""

    measures_for: MeasuresFactory = FileMeasures
    load_specs: Callable[[], PlatformSpecs] = PlatformSpecs.load
    today: Callable[[], date] = date.today
    look_frames: Callable[[], FrameSource] = ffmpeg_frames
    load_master: Callable[[], MasterSpec] = MasterSpec.load
    level_meter: Callable[[], LevelMeter] = FfmpegLevels


@dataclass(frozen=True)
class Asked:
    """What the caller holds the file to beyond the preset: a loudness target of its own, and a
    reference of the series whose look the file should have, and the manifest of the episode whose
    music levels it should keep."""

    loudness_target: float | None = None
    look_reference: Path | None = None
    manifest: Path | None = None


NOTHING_ASKED = Asked()


@dataclass(frozen=True)
class Judged:
    """The preset a file is judged by, when its rows were read and which of them are too old."""

    preset: PlatformPreset
    verified_on: date
    max_age_days: int
    stale_on: Callable[[date], tuple[Row, ...]]


def _judged_by(platform: str, services: Services) -> tuple[Judged, PlatformSpecs]:
    specs = services.load_specs()
    if platform == MASTER_FILE:
        master = services.load_master()
        judged = Judged(master.preset, master.verified_on, master.max_age_days, master.stale_rows)
        return judged, specs
    if platform == DELIVERY:
        preset = specs.delivery
    elif platform in specs.presets:
        preset = specs.judged_preset(platform)
    else:
        known = ", ".join([*specs.platform_names(), DELIVERY, MASTER_FILE])
        raise PlatformSpecsError(f"unknown platform {quoted(platform)}; known: {known}")

    def stale_on(today: date) -> tuple[Row, ...]:
        # A delivery folder platform also takes rows of the recipe, and they age like its own.
        judged = {row.id for row in preset.rows}
        return tuple(row for row in specs.stale_rows(today) if row.id in judged)

    return Judged(preset, specs.verified_on, specs.max_age_days, stale_on), specs


def _staleness(judged: Judged, platform: str, today: date) -> tuple[Finding, ...]:
    """The preset's rows fetched too long ago to trust; other platforms' rows do not matter here."""
    rows = judged.stale_on(today)
    if not rows:
        return ()
    age = (today - min(row.fetched_on for row in rows)).days
    message = (
        f"{len(rows)} row(s) of the {platform} preset were fetched up to {age} days ago, "
        f"more than {judged.max_age_days}: its thresholds may have changed"
    )
    sources = tuple(sorted({row.source_id for row in rows}))
    return (Finding(Level.WARN, PRESET_STALE, message, age, judged.max_age_days, sources),)


def _series_look(episode: Footage, reference: Footage, services: Services) -> CheckResult:
    from dvrkit.verify_series import SeriesLook

    return SeriesLook(services.look_frames()).check(episode, reference)


def _theme_level(episode: Path, manifest: Path, services: Services) -> CheckResult:
    from dvrkit.verify_theme import ThemeLevels

    return ThemeLevels(services.level_meter()).check(episode, manifest)


def verify_file(
    file: Path, platform: str, claims: Claims, services: Services, asked: Asked = NOTHING_ASKED
) -> Verdict:
    """Judges one file by a platform's preset and checks the statements made about it."""
    if not isinstance(file, Path):
        raise ValueError(f"file must be a Path, got {quoted(file)}")
    # Text only: an empty or unknown name is a refusal of the run, not a caller error.
    if not isinstance(platform, str):
        raise ValueError(f"platform must be a str, got {quoted(platform)}")
    if not isinstance(claims, Claims):
        raise ValueError(f"claims must be Claims, got {quoted(claims)}")
    if not isinstance(services, Services):
        raise ValueError(f"services must be Services, got {quoted(services)}")
    if not isinstance(asked, Asked):
        raise ValueError(f"asked must be Asked, got {quoted(asked)}")
    judged, specs = _judged_by(platform, services)
    # Opened first, so that a missing reference stops the run before anything is measured.
    looked = asked.look_reference
    reference = None if looked is None else Footage(looked, services.measures_for(looked))
    measures = services.measures_for(file)
    LOG.info("verifying %s against %s: %d claim(s)", file, platform, len(claims.items))
    gate = QualityGate(
        platform, judged.preset, specs.qa_gate(), measures, loudness_target=asked.loudness_target
    )
    checks = gate.run()
    if reference is not None:
        checks = (*checks, _series_look(Footage(file, measures), reference, services))
    if asked.manifest is not None:
        checks = (*checks, _theme_level(file, asked.manifest, services))
    results = ClaimChecker(measures).check_all(claims)
    warnings = _staleness(judged, platform, services.today())
    return Verdict(file, platform, judged.verified_on, checks, results, warnings)
