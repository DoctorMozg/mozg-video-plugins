"""How far a speaker's sound is from their mouth: the lip offset, read against the broadcast
bands of data/lip_sync.json. No verdict is made from it: one outside every band offers a relip,
which only the person decides.
"""

from __future__ import annotations

import logging
import math
from bisect import bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from itertools import pairwise
from pathlib import Path

from falkit.audio_envelope import ENVELOPE_HZ, Envelope
from falkit.audio_follow import best_lag
from falkit.config import PLUGIN_ROOT
from falkit.data_reader import DataReader
from falkit.errors import FalError
from falkit.estimate_render import JsonObject
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.text import quoted
from falkit.validate import is_number, is_whole

LOG = logging.getLogger(__name__)

LIP_SYNC_PATH = PLUGIN_ROOT / "data" / "lip_sync.json"
SCHEMA_VERSION = 1
STEP_MS = 1000 // ENVELOPE_HZ
# Past the widest band (+90/-185 ms), so an offset outside it is still found, not cut off.
MAX_OFFSET_MS = 300
# Shorter mouths peak high by chance: unrelated syllables passed 0.5 in 13 of 200 synthetic
# 3 s pairs (2026-11-05). Every offset searched keeps this span less 0.3 s side by side.
MIN_SPAN_S = 3.0
_HALF_STEP_S = 0.5 / ENVELOPE_HZ
_PEAK_DIGITS = 3
CANNOT_TELL = "cannot_tell"
OUTSIDE = "outside"
NOT_FOLLOWING = "not_following"


class LipSyncError(FalError):
    """The lip sync data file breaks a rule of its own format."""


@dataclass(frozen=True)
class Band:
    """Offsets from `lag_ms` with the sound late to `lead_ms` with the sound first."""

    name: str
    lead_ms: int
    lag_ms: int

    def holds(self, ms: int) -> bool:
        return -self.lag_ms <= ms <= self.lead_ms


@dataclass(frozen=True)
class MouthTrack:
    """The mouth's opening at each frame it was found in, and how many frames were read."""

    openings: Sequence[tuple[float, float]]
    frames: int

    @property
    def seen(self) -> float:
        return len(self.openings) / self.frames if self.frames else 0.0


@dataclass(frozen=True)
class LipOffset:
    """The reading of `lip_offset` as the metrics file and the ledger keep it."""

    readable: bool
    ms: int | None = None
    peak: float | None = None
    person: str | None = None
    # False for a mouth read long and well enough that moves with the speech at no offset.
    follows: bool | None = None

    def as_document(self) -> JsonObject:
        found: JsonObject = {"readable": self.readable}
        if self.readable:
            found.update(ms=self.ms, peak=self.peak)
        if self.person is not None:
            found["person"] = self.person
        if self.follows is False:
            found.update(peak=self.peak, follows=False)
        return found


@dataclass(frozen=True)
class NotFollowing:
    """A peak under `peak_below`, the mouth seen in `seen_at_least` of the frames (UNTESTED)."""

    peak_below: float
    seen_at_least: float


@dataclass(frozen=True)
class LipSyncRules:
    """The peak floor (UNTESTED) and the bands, narrowest first, of data/lip_sync.json."""

    version: str
    decided_on: date
    peak_floor: float
    bands: tuple[Band, ...]
    not_following: NotFollowing

    @classmethod
    def parse(cls, document: object, origin: str = "lip sync data") -> LipSyncRules:
        return _Reader(origin).check(document)

    @classmethod
    def load(cls, path: Path = LIP_SYNC_PATH) -> LipSyncRules:
        try:
            document = read_json_file(path, "lip sync data")
        except (StrictJsonError, OSError) as error:
            raise LipSyncError(str(error)) from error
        return cls.parse(document, str(path))

    def reading(self, found: LipOffset) -> str:
        """The narrowest band that holds the offset; an unreadable one is never in a band."""
        if found.follows is False:
            return NOT_FOLLOWING
        if not found.readable or found.ms is None:
            return CANNOT_TELL
        for band in self.bands:
            if band.holds(found.ms):
                return band.name
        return OUTSIDE


class _Reader(DataReader):
    def __init__(self, origin: str) -> None:
        super().__init__(origin, LipSyncError)

    def check(self, document: object) -> LipSyncRules:
        top = self.as_object(document, "the file")
        keys = ("schema_version", "version", "decided_on", "source", "what")
        self.require_keys(
            top, "the file", (*keys, "peak_floor", "not_following", "standard", "bands")
        )
        version = top["schema_version"]
        if not is_whole(version) or version != SCHEMA_VERSION:
            raise self.failure("schema_version", f"must be {SCHEMA_VERSION}, got {quoted(version)}")
        self.require_text(top, "source", "the file")
        self.require_text(top, "what", "the file")
        self._standard(self.as_object(top["standard"], "standard"))
        return LipSyncRules(
            version=self.require_text(top, "version", "the file"),
            decided_on=self.require_day(top, "decided_on", "the file"),
            peak_floor=self._floor(self.as_object(top["peak_floor"], "peak_floor")),
            bands=self._bands(top["bands"]),
            not_following=self._not_following(
                self.as_object(top["not_following"], "not_following")
            ),
        )

    def _not_following(self, body: Mapping[str, object]) -> NotFollowing:
        where = "not_following"
        texts = ("source", "population", "means")
        self.require_keys(body, where, (*texts, "peak_below", "seen_at_least", "read_on"))
        for key in texts:
            self.require_text(body, key, where)
        self.require_day(body, "read_on", where)
        found = []
        for key in ("peak_below", "seen_at_least"):
            value = body[key]
            if not is_number(value) or not 0 < value < 1:
                raise self.failure(
                    f"{where}/{key}", f"must be over 0 and under 1, got {quoted(value)}"
                )
            found.append(float(value))
        return NotFollowing(*found)

    def _standard(self, body: Mapping[str, object]) -> None:
        texts = ("name", "population", "sign")
        self.require_keys(body, "standard", (*texts, "url", "read_on"))
        for key in texts:
            self.require_text(body, key, "standard")
        self.require_url(body, "url", "standard")
        self.require_day(body, "read_on", "standard")

    def _floor(self, body: Mapping[str, object]) -> float:
        self.require_keys(body, "peak_floor", ("value", "unit", "means"))
        self.require_text(body, "unit", "peak_floor")
        self.require_text(body, "means", "peak_floor")
        value = body["value"]
        if not is_number(value) or not 0 < value < 1:
            raise self.failure(
                "peak_floor/value", f"must be over 0 and under 1, got {quoted(value)}"
            )
        return float(value)

    def _bands(self, value: object) -> tuple[Band, ...]:
        if not isinstance(value, list) or not value:
            raise self.failure("bands", f"must be a non-empty list, got {quoted(value)}")
        bands: list[Band] = []
        for place, item in enumerate(value):
            where = f"bands/{place}"
            body = self.as_object(item, where)
            self.require_keys(body, where, ("name", "lead_ms", "lag_ms", "quote", "means"))
            self.require_text(body, "quote", where)
            self.require_text(body, "means", where)
            name = self.require_text(body, "name", where)
            band = Band(name, self._end(body, "lead_ms", where), self._end(body, "lag_ms", where))
            if bands and (band.lead_ms <= bands[-1].lead_ms or band.lag_ms <= bands[-1].lag_ms):
                raise self.failure(where, "must hold the band before it, a wider one each time")
            if band.name in {CANNOT_TELL, OUTSIDE, *(each.name for each in bands)}:
                raise self.failure(f"{where}/name", f"is taken: {quoted(band.name)}")
            bands.append(band)
        return tuple(bands)

    def _end(self, body: Mapping[str, object], key: str, where: str) -> int:
        end = body[key]
        if not is_whole(end) or not 0 < end <= MAX_OFFSET_MS:
            raise self.failure(
                f"{where}/{key}",
                f"must be a whole number over 0 and {MAX_OFFSET_MS} or less, got {quoted(end)}",
            )
        return int(end)


@lru_cache(maxsize=1)
def shipped_lip_sync() -> LipSyncRules:
    return LipSyncRules.load()


def on_the_grid(openings: Sequence[tuple[float, float]]) -> tuple[int, list[float]]:
    """The first envelope step the openings span, and their value in the middle of each step.

    The openings are (seconds, opening) at frame times; a mouth lost for some frames is bridged.
    """
    if len(openings) < 2:
        raise ValueError(f"two openings or more are needed, got {len(openings)}")
    times = [seconds for seconds, _ in openings]
    for seconds, opening in openings:
        if not all(is_number(value) for value in (seconds, opening)) or seconds < 0 or opening < 0:
            raise ValueError(f"an opening is (seconds, opening), both 0 or more, got {seconds!r}")
    if any(after <= before for before, after in pairwise(times)):
        raise ValueError("the openings must run forward in time, one per frame")
    first = math.ceil((times[0] - _HALF_STEP_S) * ENVELOPE_HZ)
    last = math.floor((times[-1] - _HALF_STEP_S) * ENVELOPE_HZ)
    values = []
    for step in range(max(first, 0), last + 1):
        now = step / ENVELOPE_HZ + _HALF_STEP_S
        right = min(max(bisect_right(times, now), 1), len(times) - 1)
        (start, low), (end, high) = openings[right - 1], openings[right]
        values.append(low + (high - low) * (now - start) / (end - start))
    return max(first, 0), values


def lip_offset(speech: Envelope, track: MouthTrack, person: str, rules: LipSyncRules) -> LipOffset:
    """The offset of the speech from the mouth's opening, both timed from the file's start."""
    if not person.strip():
        raise ValueError("the mouth read is someone's: person must be a name")
    openings = track.openings
    first, mouth = on_the_grid(openings) if len(openings) > 1 else (0, [])
    sound = speech.values[first : first + len(mouth)]
    span, steps = min(len(sound), len(mouth)), MAX_OFFSET_MS // STEP_MS
    if span < MIN_SPAN_S * ENVELOPE_HZ:
        LOG.info("lip offset of %s cannot tell: %.2f s side by side", person, span / ENVELOPE_HZ)
        return LipOffset(False, person=person)
    found = best_lag(sound[:span], mouth[:span], steps, span - steps)
    rule = rules.not_following
    if found is not None and found.peak < rule.peak_below and track.seen >= rule.seen_at_least:
        LOG.info("%s's mouth does not follow the speech: %s, seen %.2f", person, found, track.seen)
        return LipOffset(False, peak=round(found.peak, _PEAK_DIGITS), person=person, follows=False)
    if found is None or found.peak < rules.peak_floor:
        LOG.info("lip offset of %s cannot tell: %s", person, "no lag" if found is None else found)
        return LipOffset(False, person=person)
    LOG.info("lip offset of %s: %+d ms at peak %.3f", person, found.lag * STEP_MS, found.peak)
    return LipOffset(True, found.lag * STEP_MS, round(found.peak, _PEAK_DIGITS), person)
