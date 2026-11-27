"""The arithmetic of a clip plan: the fewest clips that hold some beats in some whole seconds."""

from __future__ import annotations

import heapq
import logging
from dataclasses import dataclass

from dramakit.tolerance import whole_above, whole_below
from dramakit.validate import require_positive, require_whole

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class SplitLimits:
    """What the generator allows: clip lengths in whole seconds and the least a beat costs."""

    shortest_s: int
    longest_s: int
    beat_price_s: float

    def __post_init__(self) -> None:
        shortest = require_whole(self.shortest_s, "the shortest clip", 1)
        longest = require_whole(self.longest_s, "the longest clip", shortest)
        price = require_positive(self.beat_price_s, "the beat price")
        if price > longest:
            raise ValueError(f"a beat costs {price:g} s, more than the longest clip of {longest} s")

    @property
    def beats_per_clip(self) -> int:
        """The most beats the longest clip holds: its length over the price, rounded down."""
        return whole_below(self.longest_s / self.beat_price_s)

    def fewest_clips(self, beats: int, seconds: int) -> int:
        """The fewest clips that hold `beats` and fill `seconds`; one at the least."""
        require_whole(beats, "beats", 0)
        require_whole(seconds, "seconds", 0)
        return max(
            1, whole_above(beats / self.beats_per_clip), whole_above(seconds / self.longest_s)
        )


@dataclass(frozen=True)
class SplitClip:
    length_s: int
    beats: int


@dataclass(frozen=True)
class Stretch:
    """The clips laid over `seconds`; `needed_s` is the least that their beats and lengths take."""

    clips: tuple[SplitClip, ...]
    needed_s: int
    seconds: int

    @property
    def length_s(self) -> int:
        return sum(clip.length_s for clip in self.clips)

    @property
    def short_s(self) -> int:
        """The seconds the stretch lacks to hold its beats; 0 when it has enough."""
        return max(0, self.needed_s - self.seconds)


def split_stretch(beats: int, seconds: int, limits: SplitLimits) -> Stretch:
    """The fewest clips that hold `beats` and fill `seconds`, as even as the beats allow."""
    count = limits.fewest_clips(beats, seconds)
    if beats == 0 and seconds == 0:
        return Stretch((), 0, 0)
    sizes = shares(beats, count)
    least = [max(limits.shortest_s, whole_above(size * limits.beat_price_s)) for size in sizes]
    needed = sum(least)
    lengths = _spread(least, seconds - needed)
    LOG.debug("%d beats in %d s: %d clips, %d s at the least", beats, seconds, count, needed)
    return Stretch(
        tuple(SplitClip(length, size) for length, size in zip(lengths, sizes, strict=True)),
        needed,
        seconds,
    )


def shares(total: int, count: int) -> list[int]:
    """`total` in `count` parts that differ by one at most, the larger parts first."""
    require_whole(total, "total", 0)
    require_whole(count, "count", 1)
    base, extra = divmod(total, count)
    return [base + 1] * extra + [base] * (count - extra)


def _spread(lengths: list[int], surplus: int) -> list[int]:
    """Gives `surplus` seconds one by one to the shortest clip, the earlier one when they tie."""
    queue = [(length, place) for place, length in enumerate(lengths)]
    heapq.heapify(queue)
    for _ in range(max(surplus, 0)):
        length, place = heapq.heappop(queue)
        heapq.heappush(queue, (length + 1, place))
    return [length for _, length in sorted((place, length) for length, place in queue)]
