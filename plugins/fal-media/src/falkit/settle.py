"""Estimated actual cost of a finished call: the price rules run on what the fetched files are."""

from __future__ import annotations

import logging
import math
import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction

from falkit.clock import Today
from falkit.config import STALE_AFTER_DAYS, WORST_CASE_MARGIN
from falkit.errors import FalError
from falkit.estimate import Estimator
from falkit.estimate_core import PRECISION, usd
from falkit.estimate_h3 import BY_IMAGES
from falkit.fetch_probe import Probe
from falkit.models import Model, Models, UnpricedError
from falkit.text import clipped, quoted
from falkit.validate import require_non_negative, require_text

LOG = logging.getLogger(__name__)

# These endpoints take inputs that change the price and leave no trace in the finished file.
HIDDEN_INPUT_ENDPOINTS = ("/reference-to-video",)
# A tier is matched to a file by pixel count, so the framing of the picture does not matter.
# Image tiers are named by the side of a square: 2K is 2048 x 2048 pixels and 0.5K is 512 x 512.
PIXELS_PER_K = 1024
# Video tiers are named by the short side of a 16:9 frame: 720p is 1280 x 720 pixels.
VIDEO_ASPECT = Fraction(16, 9)
# A reservation within this of the price of the files is the same sum, written with other rounding.
RESERVATION_SLACK_USD = 1e-6
# A sound file asked N seconds long runs N to N + 0.045 s: measured on 11 ElevenLabs sound-effects
# calls of 0.6 to 1.5 s in the fal-media ledger, 2026-11-15 and 2026-11-18 (MP3 frame padding).
ASKED_LENGTH_SLACK_S = (0.005, 0.06)

_VIDEO_TIER = re.compile(r"([1-9][0-9]*)p")
_IMAGE_TIER = re.compile(r"([0-9]+(?:\.[0-9]+)?)K")

Payload = Mapping[str, object]
Builder = Callable[[Model, str, Sequence[Probe]], list[Payload]]


class CannotSettle(FalError):
    """The files alone do not fix the price, so the worst case stays until a person settles."""


@dataclass(frozen=True)
class Settlement:
    """What a finished call is charged: the estimate from its files, or None for the worst case."""

    usd: float | None
    explanation: str


def _only(probes: Sequence[Probe], what: str) -> Probe:
    if len(probes) != 1:
        raise CannotSettle(f"expected one {what} file for this call, found {len(probes)}")
    return probes[0]


def _length(probe: Probe) -> float:
    if probe.duration_s is None or probe.duration_s <= 0:
        raise CannotSettle("the file shows no length")
    return probe.duration_s


def _whole_seconds(seconds: float) -> int:
    # Rounded half up and at least one, as the rules take whole seconds from 1.
    return max(1, math.floor(seconds + 0.5))


def _pixels(probe: Probe) -> tuple[int, int]:
    if not probe.has_video or not probe.width or not probe.height:
        raise CannotSettle("the file shows no picture size")
    return probe.width, probe.height


def _nearest(width: int, height: int, tiers: Mapping[str, Fraction]) -> str:
    """The tier closest by the ratio of pixel counts; halfway between two, the larger one."""
    area = Fraction(width * height)
    return min(tiers, key=lambda name: (max(area / tiers[name], tiers[name] / area), -tiers[name]))


def _video_tier_area(name: str) -> Fraction:
    found = _VIDEO_TIER.fullmatch(name)
    if found is None:
        raise CannotSettle(f"the price table has a video tier {quoted(name)} that is not like 720p")
    return int(found[1]) ** 2 * VIDEO_ASPECT


def _image_tier_area(name: str) -> Fraction:
    found = _IMAGE_TIER.fullmatch(name)
    side = Fraction(found[1]) * PIXELS_PER_K if found else Fraction(0)
    if side <= 0:
        raise CannotSettle(f"the price table has an image tier {quoted(name)} that is not like 2K")
    return side**2


def _seedance(model: Model, endpoint: str, probes: Sequence[Probe]) -> list[Payload]:
    if endpoint.endswith(HIDDEN_INPUT_ENDPOINTS):
        raise CannotSettle(
            "this endpoint can take reference videos, which change the price and do not show "
            "in the finished file"
        )
    clip = _only(probes, "video")
    width, height = _pixels(clip)
    tiers = {name: _video_tier_area(name) for name in model.facts_under("usd_per_second.")}
    return [
        {
            "duration": _whole_seconds(_length(clip)),
            "resolution": _nearest(width, height, tiers),
        }
    ]


def _image_tiers(model: Model, endpoint: str, probes: Sequence[Probe]) -> list[Payload]:
    tiers = {name: _image_tier_area(name) for name in model.fact("usd_per_image").numbers()}
    counts = Counter(_nearest(*_pixels(picture), tiers) for picture in probes)
    return [{"resolution": tier, "num_images": count} for tier, count in sorted(counts.items())]


def _image_table(model: Model, endpoint: str, probes: Sequence[Probe]) -> list[Payload]:
    counts = Counter(_pixels(picture) for picture in probes)
    return [
        {"image_size": {"width": width, "height": height}, "num_images": count}
        for (width, height), count in sorted(counts.items())
    ]


def _mesh(model: Model, endpoint: str, probes: Sequence[Probe]) -> list[Payload]:
    raise CannotSettle(
        "a 3D model is paid by the options asked (texture, PBR, views, rigging), which the "
        "finished file does not show, so only the dashboard figure settles it"
    )


def _units(model: Model, endpoint: str, probes: Sequence[Probe]) -> list[Payload]:
    raise CannotSettle(
        "the call is paid by units of its input (megapixels or objects), which the finished "
        "file does not show, so only the dashboard figure settles it"
    )


def _music(model: Model, endpoint: str, probes: Sequence[Probe]) -> list[Payload]:
    track = _only(probes, "sound")
    if not track.has_audio or track.has_video:
        raise CannotSettle("the file is not a sound file")
    return [{"music_length_ms": _whole_seconds(_length(track)) * 1000}]


def _h3(model: Model, endpoint: str, probes: Sequence[Probe]) -> list[Payload]:
    # Plain H3 is known by its free reference images, as the estimate tells the two apart.
    if model.optional_fact(BY_IMAGES) is not None:
        raise CannotSettle(
            "plain H3 does not state whether it bills the requested or the generated seconds, "
            "and its output length is not measured, so only the dashboard figure settles it"
        )
    raise CannotSettle(
        "H3 Max bills the requested duration, which the finished file does not show exactly "
        "(the output can run about 0.7 s longer), so only the dashboard figure settles it"
    )


def _recast(model: Model, endpoint: str, probes: Sequence[Probe]) -> list[Payload]:
    raise CannotSettle(
        "H3 Max Recast bills the seconds of output video at the resolution asked, which the "
        "finished file does not show for certain, so only the dashboard figure settles it"
    )


def _per_request(model: Model, endpoint: str, probes: Sequence[Probe]) -> list[Payload]:
    # The price is the same for every call, so the file adds nothing to know.
    return [{}]


def _voice_clone(model: Model, endpoint: str, probes: Sequence[Probe]) -> list[Payload]:
    raise CannotSettle(
        "a voice clone is paid by the minutes of its reference audio, which the speaker "
        "embedding it returns does not show"
    )


def _lipsync(model: Model, endpoint: str, probes: Sequence[Probe]) -> list[Payload]:
    raise CannotSettle(
        "lip-sync is paid by the minute with no rounding or billed length stated, which the "
        "finished file does not show, so only the dashboard figure settles it"
    )


def _h3_insert(model: Model, endpoint: str, probes: Sequence[Probe]) -> list[Payload]:
    raise CannotSettle(
        "H3 Max insert bills the generated scene only, which the finished file holds between "
        "the source footage, so only the dashboard figure settles it"
    )


def _h3_extend(model: Model, endpoint: str, probes: Sequence[Probe]) -> list[Payload]:
    raise CannotSettle(
        "H3 Max extend does not state whether the source in the output is billed, so only the "
        "dashboard figure settles it"
    )


def _motion_control(model: Model, endpoint: str, probes: Sequence[Probe]) -> list[Payload]:
    raise CannotSettle(
        "motion control states no output length rule, so the finished file does not show the "
        "seconds billed, and only the dashboard figure settles it"
    )


def _post(model: Model, endpoint: str, probes: Sequence[Probe]) -> list[Payload]:
    raise CannotSettle(
        "this post-production endpoint is billed by a length, tier or sample count its output "
        "file does not show for certain, so only the dashboard figure settles it"
    )


BUILDERS: Mapping[str, Builder] = {
    "seedance": _seedance,
    "h3": _h3,
    "recast": _recast,
    "image_tiers": _image_tiers,
    "image_table": _image_table,
    "image_area": _image_table,
    "hunyuan_3d": _mesh,
    "meshy_mesh": _mesh,
    "meshy_rigging": _mesh,
    "tripo_mesh": _mesh,
    "trellis_mesh": _mesh,
    "per_unit": _units,
    "per_minute": _music,
    "per_request": _per_request,
    "per_reference_minute": _voice_clone,
    "lipsync": _lipsync,
    "h3_insert": _h3_insert,
    "h3_extend": _h3_extend,
    "motion_control": _motion_control,
    "per_input_second": _post,
    "audio_blocks": _post,
    "video_upscaler": _post,
}
# Paid by what was sent, which the audio does not show: the reservation holds the sent characters
# priced, so these settle from it and not from the files.
COUNTED_PRICINGS = frozenset({"per_1000_chars"})
# Paid by the second of sound, where the vendor does not say whether the seconds asked or made
# count: these settle only when the file runs the length the reservation was priced at.
ASKED_LENGTH_PRICINGS = frozenset({"per_output_second"})
# A picture is reserved at the price of its size, so more than that in the reservation is extras.
EXTRAS_SHOW_IN_RESERVATION = frozenset({"image_tiers", "image_table", "image_area"})


class Settler:
    """Prices a finished call from its files with the same rules that reserved its worst case."""

    def __init__(self, models: Models, today: Today | None = None) -> None:
        self._models = models
        self._estimator = Estimator(models, today)

    def settle(self, endpoint: str, probes: Sequence[Probe], reserved_usd: float) -> Settlement:
        """The estimated actual charge, or None with the reason the worst case stays."""
        require_text(endpoint, "endpoint")
        if not probes or not all(isinstance(probe, Probe) for probe in probes):
            raise ValueError(f"probes must be a non-empty list of Probe, got {quoted(probes)}")
        require_non_negative(reserved_usd, "reserved_usd")
        try:
            return self._price(endpoint, probes, reserved_usd)
        except (CannotSettle, UnpricedError) as error:
            LOG.info("%s stays at its reservation: %s", endpoint, error)
            return Settlement(None, clipped(f"the worst case stays: {error}"))

    def _price(self, endpoint: str, probes: Sequence[Probe], reserved_usd: float) -> Settlement:
        model = self._models.model_for(endpoint)
        if model.pricing in COUNTED_PRICINGS:
            return self._from_reservation(endpoint, reserved_usd)
        if model.pricing in ASKED_LENGTH_PRICINGS:
            return self._from_asked_length(model, endpoint, probes, reserved_usd)
        payloads = BUILDERS[model.pricing](model, endpoint, probes)
        estimates = [self._estimator.estimate(endpoint, payload) for payload in payloads]
        expected = round(sum(estimate.expected_usd for estimate in estimates), PRECISION)
        worst_case = round(sum(estimate.worst_case_usd for estimate in estimates), PRECISION)
        if (
            model.pricing in EXTRAS_SHOW_IN_RESERVATION
            and reserved_usd > worst_case + RESERVATION_SLACK_USD
        ):
            raise CannotSettle(
                f"the reservation of {usd(reserved_usd)} is more than the {usd(worst_case)} the "
                "pictures alone can cost, so inputs or options that do not show in the files "
                "may have been paid for"
            )
        if expected > reserved_usd:
            LOG.warning(
                "%s: the files price at %s, above the reservation of %s",
                endpoint,
                usd(expected),
                usd(reserved_usd),
            )
        LOG.info("%s settles at %s", endpoint, usd(expected))
        lines = [line for estimate in estimates for line in estimate.lines]
        stale = any(estimate.stale for estimate in estimates)
        note = f" (price rows older than {STALE_AFTER_DAYS} days)" if stale else ""
        return Settlement(expected, clipped(f"estimated from the files: {'; '.join(lines)}{note}"))

    @staticmethod
    def _from_asked_length(
        model: Model, endpoint: str, probes: Sequence[Probe], reserved_usd: float
    ) -> Settlement:
        """The reservation is the asked seconds x the rate x the margin; when the one file runs that
        long, the asked and the made seconds are the same, so either reading of the price agrees."""
        if model.optional_fact("samples_field") is not None:
            raise CannotSettle(
                "a call that can return several samples is billed for each, and the files alone "
                "do not show how the reservation splits between them"
            )
        track = _only(probes, "sound")
        if not track.has_audio or track.has_video:
            raise CannotSettle("the file is not a sound file")
        length = _length(track)
        rate = model.fact("usd_per_second").number()
        asked = round(reserved_usd / (rate * WORST_CASE_MARGIN), 3)
        below, above = ASKED_LENGTH_SLACK_S
        if not asked - below <= length <= asked + above:
            raise CannotSettle(
                f"the file runs {length:g} s where the reservation was priced at {asked:g} s, and "
                "the vendor does not say whether the seconds asked or made are billed"
            )
        cost = round(asked * rate, PRECISION)
        LOG.info("%s settles at %s from the asked %g s", endpoint, usd(cost), asked)
        return Settlement(
            cost,
            f"estimated from the asked length: the file runs {length:g} s, the {asked:g} s the "
            f"reservation was priced at, x {usd(rate)} per second = {usd(cost)}",
        )

    @staticmethod
    def _from_reservation(endpoint: str, reserved_usd: float) -> Settlement:
        """The reservation is the request priced by its characters, times the worst-case margin."""
        if reserved_usd <= 0:
            raise CannotSettle(
                f"the reservation of {usd(reserved_usd)} holds no figure to count back from"
            )
        counted = round(reserved_usd / WORST_CASE_MARGIN, PRECISION)
        LOG.info("%s settles at %s", endpoint, usd(counted))
        return Settlement(
            counted,
            f"counted from the request, not read off the dashboard: the reservation of "
            f"{usd(reserved_usd)} is the characters sent x the rate then recorded x "
            f"{WORST_CASE_MARGIN:g}, so {usd(counted)}",
        )
