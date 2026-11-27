"""The values of a platform delivery: what is asked, what is planned and what is found."""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

from dvrkit.deliver import ColourTags, Loudness, MediaFacts, Report
from dvrkit.deliver_platform import PlatformRecipe
from dvrkit.render_facts import OUTPUT_SPACE_TAGS
from dvrkit.sizes import GIB
from dvrkit.validate import require_non_negative, require_text
from dvrkit.verify_model import Finding, Level, Verdict, json_safe

DEFAULT_MIN_FREE_GIB = 2.0
RETAG_NOTE = "only the tags change, no tone mapping or colour conversion is applied"
# The Resolve output space a master's transfer tag was measured on, to say what a retag relabels.
_TRANSFER_SPACES = {transfer: space for space, (_, transfer, _) in OUTPUT_SPACE_TAGS.items()}


@dataclass(frozen=True)
class PlatformRequest:
    """What one platform delivery is asked to do."""

    master: Path
    out: Path
    cover: Path
    platform: str
    cover_at: float | None = None
    min_free_gib: float = DEFAULT_MIN_FREE_GIB

    def __post_init__(self) -> None:
        for name in ("master", "out", "cover"):
            value = getattr(self, name)
            if not isinstance(value, Path):
                raise ValueError(f"{name} must be a Path, got {value!r}")
        require_text(self.platform, "platform")
        if self.cover_at is not None:
            object.__setattr__(self, "cover_at", require_non_negative(self.cover_at, "cover time"))
        free = require_non_negative(self.min_free_gib, "the space to keep free in GiB")
        object.__setattr__(self, "min_free_gib", free)

    @property
    def reserve_bytes(self) -> int:
        return math.ceil(self.min_free_gib * GIB)


@dataclass(frozen=True)
class Plan:
    """What is known before anything is written: the recipe, the master, the room for the file."""

    recipe: PlatformRecipe
    master: MediaFacts
    estimate_bytes: int
    free_bytes: int
    reserve_bytes: int
    folder: Path
    warnings: tuple[Finding, ...] = ()

    @property
    def retags(self) -> bool:
        """True when the file is tagged otherwise than its master says."""
        return self.master.colour != self.recipe.spec.colour

    @property
    def retag_note(self) -> str:
        """What a retag does; a changed transfer is named by the output space it comes from."""
        before, after = self.master.colour.transfer, self.recipe.spec.colour.transfer
        space = _TRANSFER_SPACES.get(before)
        if before == after or space is None:
            return RETAG_NOTE
        return f"transfer {before} is how Resolve tags a {space} output; {RETAG_NOTE}"

    def as_dict(self) -> dict[str, object]:
        recipe, colour = self.recipe, self.recipe.spec.colour
        allowed = None if recipe.duration is None else asdict(recipe.duration)
        return {
            "duration_s": self.master.duration,
            "allowed_duration_s": allowed,
            "video_kbps": recipe.video_kbps,
            "audio_kbps": recipe.audio_kbps,
            "estimate_bytes": self.estimate_bytes,
            "byte_cap": recipe.byte_cap,
            "folder": str(self.folder),
            "free_bytes": self.free_bytes,
            "reserve_bytes": self.reserve_bytes,
            "colour": {
                "master": self.master.colour._asdict(),
                "file": colour._asdict(),
                "retagged": self.retags,
                "note": self.retag_note,
            },
            "recipe": [choice.as_dict() for choice in recipe.choices],
        }


def colour_changes(master: ColourTags, file: ColourTags) -> list[str]:
    """The tags that differ, like "transfer bt470m -> bt709"; an empty list when none does."""
    return [
        f"{name} {before or 'unset'} -> {after}"
        for name, before, after in zip(ColourTags._fields, master, file, strict=True)
        if before != after
    ]


def _loudness(reading: Loudness) -> dict[str, object]:
    return {
        "integrated_lufs": json_safe(reading.integrated),
        "true_peak_dbtp": json_safe(reading.true_peak),
    }


def _facts(facts: MediaFacts, reading: Loudness) -> dict[str, object]:
    return {
        "width": facts.width,
        "height": facts.height,
        "fps": facts.fps,
        "duration_s": facts.duration,
        "video_codec": facts.video_codec,
        "audio_codec": facts.audio_codec,
        "sample_rate": facts.sample_rate,
        "channels": facts.channels,
        "video_profile": facts.video_profile,
        "pix_fmt": facts.pix_fmt,
        "frames": facts.frames,
        "audio_samples": facts.audio_samples,
        "colour": facts.colour._asdict(),
        "loudness": _loudness(reading),
    }


@dataclass(frozen=True)
class PlatformReport:
    """Everything a platform delivery found: the plan, the delivery's own QC and the gate."""

    request: PlatformRequest
    plan: Plan
    delivery: Report
    verdict: Verdict

    @property
    def failed_checks(self) -> tuple[str, ...]:
        return tuple(check.id for check in self.verdict.checks if check.level is Level.FAIL)

    @property
    def warnings(self) -> tuple[Finding, ...]:
        return (*self.plan.warnings, *self.verdict.warnings)

    @property
    def ok(self) -> bool:
        """True when neither the delivery's QC nor a check of the gate found a failure."""
        return not self.delivery.problems and self.verdict.passes(strict=False)

    def as_dict(self) -> dict[str, object]:
        delivery, finish = self.delivery, self.delivery.finish
        return {
            "platform": self.request.platform,
            "preset_verified_on": self.verdict.verified_on.isoformat(),
            "ok": self.ok,
            "master_file": str(self.request.master),
            "file": str(self.request.out),
            "cover": str(delivery.cover),
            "plan": self.plan.as_dict(),
            "master": _facts(delivery.master, delivery.master_loudness),
            "finish": {
                "gain_db": finish.gain_db,
                "chain": finish.chain,
                "result": _loudness(finish.result),
            },
            "delivered": {
                **_facts(delivery.delivered, delivery.delivered_loudness),
                "size_bytes": delivery.size_bytes,
            },
            "problems": list(delivery.problems),
            "checks": [check.as_dict() for check in self.verdict.checks],
            "warnings": [warning.as_dict() for warning in self.warnings],
        }

    def as_json(self) -> str:
        # allow_nan=False: a bare NaN or Infinity would make the document invalid JSON.
        return json.dumps(self.as_dict(), indent=2, allow_nan=False) + "\n"
