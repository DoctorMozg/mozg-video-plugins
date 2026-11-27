"""The mix a timeline should render, summed offline: each sound item's window of its file decoded,
put through the measured channel law of its track, its gain, its fades and its edge ramps."""

from __future__ import annotations

import logging
import math
import shlex
import subprocess
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Literal, Protocol, get_args

import numpy as np
import numpy.typing as npt

from dvrkit.audio_items import Fades
from dvrkit.audio_measure import CHANNELS, SILENCE_DB, Audio
from dvrkit.commands import BytesRunner, CommandError, run_captured
from dvrkit.conform_audio import track_sounds
from dvrkit.conform_model import ConformPlan
from dvrkit.errors import ResolveError
from dvrkit.master_sound import BLOCK_SECONDS, SOUND_SAMPLE
from dvrkit.report import quoted
from dvrkit.track_items import planned_items
from dvrkit.validate import require_number, require_positive, require_text, require_whole

LOG = logging.getLogger(__name__)

Layout = Literal["mono", "stereo"]
Raw = npt.NDArray[np.float32]
LAYOUTS: tuple[Layout, ...] = get_args(Layout)
# Measured: a mono track plays a clip 3 dB under it on each side (a null of -135.8 dB).
MONO_TRACK_SCALE = 10 ** (-3 / 20)
# Measured: Resolve ramps every audio item edge linearly over this many samples.
EDGE_RAMP_SAMPLES = 72
# Measured: GetTrackSubType("audio", 1) of a new timeline reads stereo; the conform adds the rest.
FIRST_TRACK_LAYOUT: Layout = "stereo"
# Policy, not a measurement: a window of a few minutes decodes in seconds.
DECODE_TIMEOUT_S = 120.0
EDGES_NOTE = f"edges ramp over {EDGE_RAMP_SAMPLES} samples and fades are linear, both measured"


class SumError(ResolveError):
    """The window of a sound item could not be decoded."""


@dataclass(frozen=True)
class SumItem:
    """One sound item as the render should play it, in samples at the mix rate from the start of
    the timeline; `channels` are the clip's, `layout` its track's."""

    label: str
    path: Path
    start: int
    source_start: int
    length: int
    channels: int
    layout: Layout
    gain_db: float = 0.0
    fade_in: int = 0
    fade_out: int = 0

    def __post_init__(self) -> None:
        require_text(self.label, "the item label")
        if not isinstance(self.path, Path):
            raise ValueError(f"{self.label}: the path must be a Path, got {quoted(self.path)}")
        require_whole(self.start, f"{self.label}: start")
        require_whole(self.source_start, f"{self.label}: source_start")
        require_whole(self.length, f"{self.label}: length", least=1)
        require_whole(self.channels, f"{self.label}: channels", least=1)
        if self.layout not in LAYOUTS:
            raise ValueError(f"{self.label}: layout must be mono or stereo, got {self.layout!r}")
        require_number(self.gain_db, f"{self.label}: gain_db")
        for name in ("fade_in", "fade_out"):
            if require_whole(getattr(self, name), f"{self.label}: {name}") > self.length:
                raise ValueError(f"{self.label}: {name} runs past its {self.length} samples")

    @property
    def end(self) -> int:
        return self.start + self.length


@dataclass(frozen=True)
class NotModelled:
    """A sound item the sum leaves out, and why."""

    label: str
    reason: str


@dataclass(frozen=True)
class WindowLevel:
    """How loud the summed mix is, as RMS over both sides, while one item plays."""

    label: str
    start: int
    end: int
    rms_db: float


def law_problem(channels: int, layout: str) -> str | None:
    """Why the render level of a clip on a track is not known, or None for a measured law."""
    if channels > CHANNELS:
        return f"a clip of {channels} channels plays its first only, at a level not measured"
    return None


def _as_heard(raw: Raw, item: SumItem) -> Audio:
    """The decoded window as the track plays it on two sides, before gain and fades."""
    if item.layout == "stereo" and item.channels == 1:
        # Measured: a stereo track plays a mono clip at its own level on both sides, no pan law.
        return np.repeat(raw[:, :1].astype(np.float64), CHANNELS, axis=1)
    if item.layout == "stereo":
        return raw[:, :CHANNELS].astype(np.float64)
    # A mono track takes the first channel of whatever clip it holds, 3 dB down on each side.
    side = raw[:, 0].astype(np.float64) * MONO_TRACK_SCALE
    return np.repeat(side[:, None], CHANNELS, axis=1)


def _envelope(item: SumItem, low: int, high: int) -> Audio:
    """Gain, fades and edge ramps over item samples low..high, as one factor per sample."""
    at = np.arange(low, high, dtype=np.float64)
    left = item.length - 1 - at
    factor = np.full(high - low, 10 ** (item.gain_db / 20))
    for length, distance in (
        (item.fade_in, at),
        (item.fade_out, left),
        (EDGE_RAMP_SAMPLES, at),
        (EDGE_RAMP_SAMPLES, left),
    ):
        if length:
            factor *= np.minimum(1.0, distance / length)
    return factor


@dataclass(frozen=True)
class _Decoded:
    item: SumItem
    raw: Raw

    def add_to(self, block: Audio, offset: int) -> None:
        heard = min(self.item.length, len(self.raw))
        low = max(offset, self.item.start)
        high = min(offset + len(block), self.item.start + heard)
        if low >= high:
            return
        first, last = low - self.item.start, high - self.item.start
        sound = _as_heard(self.raw[first:last], self.item)
        block[low - offset : high - offset] += sound * _envelope(self.item, first, last)[:, None]


class Decoder(Protocol):
    """Writes the window of an item's file as little-endian float32 at `rate` into `target`."""

    def decode(self, item: SumItem, rate: int, target: Path) -> None: ...


class FfmpegDecoder:
    """Decodes with ffmpeg; atrim counts samples after the resample, so the window is exact."""

    def __init__(
        self, run: BytesRunner = subprocess.run, timeout_s: float = DECODE_TIMEOUT_S
    ) -> None:
        if not callable(run):
            raise ValueError(f"run must be callable, got {quoted(run)}")
        self._run = run
        self._timeout = require_positive(timeout_s, "timeout_s")

    def decode(self, item: SumItem, rate: int, target: Path) -> None:
        command = decode_command(item, rate, target)
        LOG.debug("decoding %s: %s", item.label, shlex.join(command))
        try:
            run_captured(command, self._timeout, self._run)
        except CommandError as error:
            LOG.error("decoding %s failed: %s", item.label, error)
            raise SumError(f"cannot decode its window of {item.path.name}: {error}") from error


def decode_command(item: SumItem, rate: int, target: Path) -> list[str]:
    """The ffmpeg call that writes an item's window as raw float32 at the mix rate."""
    end = item.source_start + item.length
    chain = f"aresample={rate},atrim=start_sample={item.source_start}:end_sample={end}"
    source = ["-i", str(item.path), "-map", "0:a:0", "-af", chain]
    return ["ffmpeg", "-nostdin", "-v", "error", "-n", *source, "-f", "f32le", str(target)]


class Summed:
    """The expected mix of decoded items, read in blocks so a long timeline never sits whole in
    memory; `not_modelled` names the items it leaves out."""

    def __init__(
        self, rate: int, decoded: Sequence[_Decoded], not_modelled: Sequence[NotModelled]
    ) -> None:
        self.rate = rate
        self._decoded = tuple(decoded)
        self.not_modelled = tuple(not_modelled)

    @property
    def items(self) -> tuple[SumItem, ...]:
        return tuple(each.item for each in self._decoded)

    @property
    def length(self) -> int:
        return max((each.item.end for each in self._decoded), default=0)

    def block(self, offset: int, count: int) -> Audio:
        """The expected samples offset..offset+count, silence where no item plays."""
        require_whole(offset, "the block offset")
        found = np.zeros((require_whole(count, "the block length"), CHANNELS))
        for each in self._decoded:
            each.add_to(found, offset)
        return found

    def levels(self) -> tuple[WindowLevel, ...]:
        """The RMS of the summed mix over the span of each item, in the order of the items."""
        items, step = self.items, self.rate * BLOCK_SECONDS
        power = [0.0] * len(items)
        for offset in range(0, self.length, step):
            block = self.block(offset, min(step, self.length - offset))
            for index, item in enumerate(items):
                low, high = max(offset, item.start), min(offset + len(block), item.end)
                if low < high:
                    part = block[low - offset : high - offset]
                    power[index] += float(np.sum(part * part))
        return tuple(
            WindowLevel(item.label, item.start, item.end, _db(power[index], item.length))
            for index, item in enumerate(items)
        )


def _db(power: float, samples: int) -> float:
    if power <= 0.0:
        return SILENCE_DB
    return max(SILENCE_DB, 10 * math.log10(power / (samples * CHANNELS)))


@contextmanager
def summed(items: Sequence[SumItem], rate: int, decoder: Decoder) -> Iterator[Summed]:
    """Decodes every item into a temporary folder, which is removed when the block ends; an item
    that cannot be decoded, or whose channel law was not measured, is named and left out."""
    rate = require_whole(rate, "the mix rate", least=1)
    if not all(isinstance(item, SumItem) for item in items):
        raise ValueError(f"items must be SumItem values, got {quoted(items)}")
    with tempfile.TemporaryDirectory(prefix="dvr-mix-") as folder:
        decoded: list[_Decoded] = []
        left_out: list[NotModelled] = []
        for number, item in enumerate(items):
            try:
                decoded.append(_decode(item, rate, Path(folder) / f"{number}.f32", decoder))
            except SumError as error:
                LOG.warning("%s is not modelled: %s", item.label, error)
                left_out.append(NotModelled(item.label, str(error)))
        LOG.info("summed %d item(s) at %d Hz, %d left out", len(decoded), rate, len(left_out))
        yield Summed(rate, decoded, left_out)


def _decode(item: SumItem, rate: int, target: Path, decoder: Decoder) -> _Decoded:
    problem = law_problem(item.channels, item.layout)
    if problem is not None:
        raise SumError(problem)
    decoder.decode(item, rate, target)
    size = target.stat().st_size if target.exists() else 0
    if size == 0:
        raise SumError(f"{item.path.name} gave no sound over its window")
    if size % (SOUND_SAMPLE.itemsize * item.channels):
        raise SumError(f"the decoder wrote {size} bytes, no whole number of samples")
    # Mapped, not loaded: only the slices a block needs are ever read from disk.
    raw: Raw = np.memmap(target, dtype=np.float32, mode="r").reshape(-1, item.channels)
    if len(raw) < item.length:
        LOG.warning("%s: its file ends %d samples early", item.label, item.length - len(raw))
    return _Decoded(item, raw)


def _samples(frames: int, rate: int, fps: int) -> int:
    return round(Fraction(frames * rate, fps))


def plan_items(
    plan: ConformPlan, gains: Mapping[str, float], fades: Mapping[str, Fades]
) -> tuple[tuple[SumItem, ...], tuple[NotModelled, ...]]:
    """The sound items of a plan that play, with the gains and fades given by label; an item
    without a gain keeps its stem's planned gain, and a take 0 dB."""
    if not isinstance(plan, ConformPlan):
        raise ValueError(f"plan must be a ConformPlan, got {quoted(plan)}")
    rate, fps = plan.project.audio_rate, plan.project.timeline_fps
    if rate % fps:
        LOG.warning(
            "%d Hz holds no whole number of samples per frame at %d fps: rounded", rate, fps
        )
    media = {each.key: each for each in plan.media}
    layouts = {sound.track: _layout(sound.subtype) for sound in track_sounds(plan)}
    layouts[1] = FIRST_TRACK_LAYOUT
    planned = {stem.stem_id: stem.gain_db for stem in plan.stems}
    items: list[SumItem] = []
    left_out: list[NotModelled] = []
    for each in planned_items(plan):
        if each.key.kind != "audio" or each.muted:
            continue
        clip, layout = media[each.media_key], layouts.get(each.key.track)
        if clip.audio_channels is None or layout is None:
            reason = "the channel count of its file or the layout of its track is unknown"
            left_out.append(NotModelled(each.key.label, reason))
            continue
        default = (planned.get(each.key.owner) if each.role == "stem" else None) or 0.0
        frame_fades = fades.get(each.key.label, Fades())
        items.append(
            SumItem(
                label=each.key.label,
                path=Path(clip.path),
                start=_samples(each.key.start_frame, rate, fps),
                source_start=_samples(each.source_in, rate, fps),
                length=_samples(each.frames, rate, fps),
                channels=clip.audio_channels,
                layout=layout,
                gain_db=gains.get(each.key.label, default),
                fade_in=_samples(frame_fades.fade_in, rate, fps),
                fade_out=_samples(frame_fades.fade_out, rate, fps),
            )
        )
    return tuple(items), tuple(left_out)


def _layout(subtype: str | None) -> Layout | None:
    return next((each for each in LAYOUTS if each == subtype), None)
